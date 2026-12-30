/**
 * Moteur de calcul Location SCI Québec
 * Méthode: Annuité en avance (paiement début de période)
 * Validé le 2 mars 2026 — match parfait avec formules SCI
 * Échange, solde reporté, comptant et boni alignés sur TAQ Auto le 17 novembre 2026.
 * Paiements aux deux semaines et à la semaine, et kilométrage de plus de 24 000 km, alignés sur TAQ Auto le même jour.
 * Taxe de luxe fédérale (sauf camions lourds) alignée sur TAQ Auto le 18 décembre 2026.
 */

import { computeLuxuryTax } from './luxuryTax';

// Constantes fiscales Québec
const TPS = 0.05;
const TVQ = 0.09975;
const TAUX_TAXE = TPS + TVQ; // 14.975%

// Kilométrage : la base est 24 000 km par année. Au-delà, le pourcentage ne change pas :
// le résiduel baisse de 0,12 $ par kilomètre de plus, sur toute la durée.
export const STANDARD_KM = 24000;
export const EXTRA_KM_RATE = 0.12;
/** Kilométrages offerts au-dessus de la base (ceux de TAQ Auto). */
export const HIGH_KM_OPTIONS = [25000, 26000, 27000, 28000, 29000, 30000, 36000];

/** Baisse du résiduel, en dollars, pour un kilométrage de plus de 24 000 km par année. */
export function extraKmReduction(kmPerYear: number | undefined, term: number): number {
  const extra = (kmPerYear || STANDARD_KM) - STANDARD_KM;
  return extra > 0 ? extra * (term / 12) * EXTRA_KM_RATE : 0;
}

/** Nombre de paiements : 12, 26 ou 52 par année ; une fraction de période compte pour un paiement. */
export function paymentCount(term: number, periodsPerYear: number = 12): number {
  return periodsPerYear === 12 ? term : Math.ceil(term * periodsPerYear / 12 - 1e-9);
}

// === Types ===

export interface LeaseInputs {
  price: number;            // Prix de vente
  pdsf: number;             // PDSF (MSRP) pour calcul résiduel
  leaseCash: number;        // Lease cash (rabais location)
  rate: number;             // Taux annuel en %
  term: number;             // Terme en mois
  residualPct: number;      // % résiduel ajusté (incluant km adjustment)
  fraisDossier: number;     // Frais de dossier
  totalAccessoires: number; // Total accessoires
  rabaisConcess: number;    // Rabais concessionnaire
  soldeReporte: number;     // Solde reporté (dette, entrée en positif ou en négatif)
  tradeValue: number;       // Valeur échange
  tradeOwed: number;        // Montant dû sur échange
  comptant: number;         // Comptant taxes incluses (sa part avant taxes réduit le montant financé)
  bonusCash: number;        // Bonus cash (après taxes) : réduit le montant financé de sa pleine valeur
  kmPerYear?: number;       // Kilométrage par année ; au-delà de 24 000, le résiduel baisse de 0,12 $ par km
  luxuryTaxApplies?: boolean; // Taxe de luxe fédérale : vrai sauf pour les camions lourds (voir luxuryTax.ts)
}

export interface LeaseResult {
  monthly: number;
  biweekly: number;
  weekly: number;
  monthlyBeforeTax: number;
  weeklyBeforeTax: number;
  biweeklyBeforeTax: number;
  total: number;
  rate: number;
  netCapCost: number;
  residualValue: number;
  leaseCash: number;
  capCost: number;
  tpsOnPayment: number;
  tvqOnPayment: number;
  creditTaxeParMois: number;
  creditPerdu: number;
  pdsf: number;
  rabaisConcess: number;
  coutEmprunt: number;
  fraisDossierOnly: number;
  luxuryTax: number;
}

// === Fonctions de calcul ===

/**
 * Taxe de luxe capitalisée dans la location : calculée sur le prix vendu
 * (prix + accessoires - rabais concess. + frais de dossier - lease cash), comme TAQ.
 */
export function leaseLuxuryTax(inputs: LeaseInputs): number {
  if (!inputs.luxuryTaxApplies) return 0;
  const sellingPrice = inputs.price + inputs.totalAccessoires - inputs.rabaisConcess;
  return computeLuxuryTax(sellingPrice + inputs.fraisDossier - inputs.leaseCash);
}

/** 1. Coût capitalisé = prix vente + accessoires - rabais concess. + frais dossier - lease cash + taxe de luxe */
export function computeCapCost(inputs: LeaseInputs): number {
  const sellingPrice = inputs.price + inputs.totalAccessoires - inputs.rabaisConcess;
  return sellingPrice + inputs.fraisDossier - inputs.leaseCash + leaseLuxuryTax(inputs);
}

/** 2. Solde reporté net : une dette s'ajoute telle quelle, qu'elle soit entrée en positif ou en négatif. */
export function computeSoldeNet(soldeReporte: number): number {
  return Math.abs(soldeReporte);
}

/** Part avant taxes du comptant : le client remet un montant taxes incluses, les taxes ne réduisent pas le montant financé. */
export function comptantBeforeTax(comptant: number): number {
  return comptant / (1 + TAUX_TAXE);
}

/** 3. Net cap cost = cap + solde + dû échange - valeur échange - comptant (avant taxes) - bonus */
export function computeNetCapCost(inputs: LeaseInputs): number {
  const capCost = computeCapCost(inputs);
  const soldeNet = computeSoldeNet(inputs.soldeReporte);
  return capCost + soldeNet + inputs.tradeOwed - inputs.tradeValue - comptantBeforeTax(inputs.comptant) - inputs.bonusCash;
}

/**
 * Rabais de location (tous avant taxes) selon le taux choisi :
 * taux standard = Lease Cash + Lease Cash du taux standard ; taux alternatif = Alternative Lease Cash.
 */
export function leaseCashFor(rateEntry: any, option: 'standard' | 'alternative', withStandardRateCash = true): number {
  if (!rateEntry) return 0;
  if (option === 'alternative') return rateEntry.alt_lease_cash || rateEntry.alternative_lease_cash || 0;
  // Le Lease Cash du taux standard (261QLB) ne s'ajoute que si le vendeur l'a coché.
  return (rateEntry.lease_cash || 0) + (withStandardRateCash ? (rateEntry.standard_rate_lease_cash || 0) : 0);
}

/** « Lease Cash — 262QLB » : nom et numéro du programme lus dans le PDF du mois ; sans numéro, le nom seul. */
function programName(program: any, fallback: string): string {
  const code = String(program?.code || '').trim();
  return code ? `${String(program?.name || '').trim() || fallback} — ${code}` : fallback;
}

/** Nom du Lease Cash du taux standard, offert en case à cocher. Le numéro vient du PDF, jamais du code. */
export function standardRateCashLabel(rateEntry: any): string {
  return programName(rateEntry?.standard_rate_lease_cash_program, 'SCI Standard Rate Lease Cash');
}

/**
 * Nom du rabais de location compté par `leaseCashFor`, avec le numéro de chaque programme
 * (Daniel, 22 déc. 2026 : « les bons noms et numéros de programme, pas des noms universels »).
 */
export function leaseCashLabel(rateEntry: any, option: 'standard' | 'alternative', withStandardRateCash = true): string {
  if (!rateEntry) return 'Lease Cash';
  if (option === 'alternative') return programName(rateEntry.alt_lease_cash_program, 'Lease Cash');
  const names: string[] = [];
  if (rateEntry.lease_cash) names.push(programName(rateEntry.lease_cash_program, 'Lease Cash'));
  if (withStandardRateCash && rateEntry.standard_rate_lease_cash) names.push(standardRateCashLabel(rateEntry));
  return names.join(' + ') || 'Lease Cash';
}

/** 4. Valeur résiduelle = PDSF × (% résiduel ajusté / 100), moins le redressement de kilométrage élevé */
export function computeResidual(pdsf: number, adjustedResidualPct: number, kmPerYear?: number, term: number = 0): number {
  return pdsf * (adjustedResidualPct / 100) - extraKmReduction(kmPerYear, term);
}

/**
 * 5. PMT en avance (formule SCI exacte).
 * periodsPerYear : 12 (mensuel), 26 (aux deux semaines) ou 52 (à la semaine). L'intérêt est
 * recalculé sur ce nombre de périodes ; `monthlyBeforeTax` est alors le paiement de la période.
 */
export function computePMTAdvance(netCapCost: number, residualValue: number, rate: number, term: number, periodsPerYear: number = 12): { monthlyBeforeTax: number; financeCharge: number } {
  const periodRate = rate / 100 / periodsPerYear;
  const count = paymentCount(term, periodsPerYear);

  if (periodRate === 0) {
    return {
      monthlyBeforeTax: (netCapCost - residualValue) / count,
      financeCharge: 0,
    };
  }

  const factor = Math.pow(1 + periodRate, count);
  const pmtArrears = (netCapCost * periodRate * factor - residualValue * periodRate) / (factor - 1);
  const monthlyBeforeTax = pmtArrears / (1 + periodRate);
  const financeCharge = monthlyBeforeTax - (netCapCost - residualValue) / count;

  return { monthlyBeforeTax, financeCharge };
}

/** 6. Taxes QC sur le paiement mensuel */
export function computeTaxesQC(monthlyBeforeTax: number): { tps: number; tvq: number; total: number } {
  const tps = monthlyBeforeTax * TPS;
  const tvq = monthlyBeforeTax * TVQ;
  return { tps, tvq, total: tps + tvq };
}

/**
 * 7. Taxes du paiement. L'échange a déjà baissé le paiement, donc ses taxes : aucun autre crédit.
 * La part du paiement qui rembourse le montant dû sur l'échange n'est pas taxée.
 */
export function computePaymentTaxes(inputs: LeaseInputs, netCapCost: number, residualValue: number, monthlyBeforeTax: number, periodsPerYear: number = 12): { tps: number; tvq: number; total: number } {
  if (!(inputs.tradeOwed > 0)) return computeTaxesQC(Math.max(0, monthlyBeforeTax));
  const taxable = computePMTAdvance(netCapCost - inputs.tradeOwed, residualValue, inputs.rate, inputs.term, periodsPerYear).monthlyBeforeTax;
  return computeTaxesQC(Math.max(0, taxable));
}

/** Calcul complet d'une location SCI (version détaillée) */
export function computeLeasePayment(inputs: LeaseInputs): LeaseResult {
  const capCost = computeCapCost(inputs);
  const netCapCost = computeNetCapCost(inputs);
  const residualValue = computeResidual(inputs.pdsf, inputs.residualPct, inputs.kmPerYear, inputs.term);
  const { monthlyBeforeTax, financeCharge } = computePMTAdvance(netCapCost, residualValue, inputs.rate, inputs.term);
  const taxes = computePaymentTaxes(inputs, netCapCost, residualValue, monthlyBeforeTax);

  const monthlyAfterTax = monthlyBeforeTax + taxes.total;

  // Aux deux semaines et à la semaine : même calcul refait sur 26 ou 52 périodes par année.
  const perPeriod = (periodsPerYear: number) => {
    const beforeTax = computePMTAdvance(netCapCost, residualValue, inputs.rate, inputs.term, periodsPerYear).monthlyBeforeTax;
    const tax = computePaymentTaxes(inputs, netCapCost, residualValue, beforeTax, periodsPerYear).total;
    return { beforeTax: Math.max(0, beforeTax), afterTax: Math.max(0, beforeTax + tax) };
  };
  const biweekly = perPeriod(26);
  const weekly = perPeriod(52);

  return {
    monthly: Math.max(0, monthlyAfterTax),
    biweekly: biweekly.afterTax,
    weekly: weekly.afterTax,
    monthlyBeforeTax: Math.max(0, monthlyBeforeTax),
    weeklyBeforeTax: weekly.beforeTax,
    biweeklyBeforeTax: biweekly.beforeTax,
    total: Math.max(0, monthlyAfterTax * inputs.term),
    rate: inputs.rate,
    netCapCost: Math.max(0, netCapCost),
    residualValue,
    leaseCash: inputs.leaseCash,
    capCost,
    tpsOnPayment: Math.round(taxes.tps * 100) / 100,
    tvqOnPayment: Math.round(taxes.tvq * 100) / 100,
    creditTaxeParMois: 0,
    creditPerdu: 0,
    pdsf: inputs.pdsf,
    rabaisConcess: inputs.rabaisConcess,
    coutEmprunt: Math.round(financeCharge * inputs.term * 100) / 100,
    fraisDossierOnly: inputs.fraisDossier,
    luxuryTax: leaseLuxuryTax(inputs),
  };
}

/** Mots d'une version, en minuscules, « R/T » gardé en un seul mot. */
function versionWords(text: string): string[] {
  return (text || '').toLowerCase().replace(/r\/t/g, 'rt').split(/[^a-z0-9]+/).filter(Boolean);
}

function sameWord(a: string, b: string): boolean {
  return a === b || (Math.min(a.length, b.length) >= 4 && (a.startsWith(b) || b.startsWith(a)));
}

/**
 * Lignes du guide résiduel qu'un programme peut couvrir.
 *
 * Un programme nomme souvent plusieurs versions (« Big Horn, Sport, Rebel »),
 * en exclut (« (Excluding Sport) », « (non Rubicon models) ») ou ne précise
 * que la carrosserie (« 4-Door »). Le résiduel change d'une version à l'autre :
 * on renvoie toutes les lignes possibles, pour que la version exacte soit choisie
 * plutôt que supposée.
 */
export function residualCandidates(vehicles: any[], brand: string, model: string, trim: string): any[] {
  const plain = (t: string) => (t || '').toLowerCase().replace(/[^a-z0-9/]+/g, ' ').trim();
  const brandLower = (brand || '').toLowerCase();
  const text = (trim || '').toLowerCase();
  const models = plain(model).split('/').map(m => m.trim()).filter(Boolean);
  const ofBrand = (vehicles || []).filter((v: any) => (v.brand || '').toLowerCase() === brandLower);

  // Modèle : « Grand Cherokee » couvre aussi « Grand Cherokee L » seulement si la
  // version le nomme ; nommé avec une version à la suite, il ne reste que lui.
  let ofModel: any[] = [];
  let longName = '';
  for (const m of models) {
    const exact = ofBrand.filter((v: any) => plain(v.model_name) === m);
    const longer = ofBrand.filter((v: any) => plain(v.model_name).startsWith(m + ' '));
    const named = longer.filter((v: any) => {
      const first = plain(v.model_name).split(' ').slice(0, m.split(' ').length + 1).join(' ');
      if (!plain(text).startsWith(first)) return false;
      longName = first;
      return true;
    });
    if (named.length) {
      const alone = plain(text.replace(/\([^)]*\)/g, ' ')) === longName;
      ofModel = ofModel.concat(alone ? exact.concat(named) : named);
    } else {
      ofModel = ofModel.concat(exact.length ? exact : longer);
    }
  }
  if (ofModel.length === 0) return [];

  const filler = new Set(['models', 'model', 'all', 'and', 'with', 'the', 'door', 'engine', 'package', 'w', 'v']);
  const names = (t: string) => versionWords(t)
    .filter(w => (/^[a-z]+$/.test(w) || /^\d{3}$/.test(w) || w === '85th') && !filler.has(w));

  // Versions exclues : « excluding … », « excludes … », « excl … », « non … ».
  // « Rubicon w/ 2.0L » n'exclut qu'un moteur : la version reste possible.
  const at = text.search(/\b(?:excluding|excludes|excl\.?|non)\s/);
  const excluded = at < 0 ? [] : text.slice(at).replace(/^\S+\s/, '').split(',')
    .filter(part => !part.includes('w/')).flatMap(part => names(part.replace(/\([^)]*\)?/g, ' ')));
  const included = (at < 0 ? text : text.slice(0, at)).replace(longName, ' ');
  let kept = ofModel.filter((v: any) => !names(v.trim).some(w => excluded.includes(w)));

  // Carrosserie : « 2-Door » ou « 4-Door » (les deux nommés = pas de filtre)
  const doors = Array.from(new Set((included.match(/\b([24])-door\b/g) || []).map(d => d[0])));
  if (doors.length === 1) {
    const byDoors = kept.filter((v: any) => (v.body_style || '').toLowerCase().startsWith(doors[0] + 'd'));
    if (byDoors.length) kept = byDoors;
  }

  // Versions nommées, séparées par des virgules, des barres obliques ou « & »
  const variants = included.replace(/r\/t/g, 'rt').replace(/\([^)]*\)?/g, ' ').replace(/\b[24]-door\b/g, ' ')
    .split(/[,/&]/).map(names).filter(words => words.length > 0);
  const matched = new Set<any>();
  for (const words of variants) {
    const has = (v: any, w: string) => names(v.trim).some(x => sameWord(w, x));
    const tiers = [
      (v: any) => names(v.trim).length === words.length && words.every(w => has(v, w)),
      (v: any) => words.every(w => has(v, w)),
      (v: any) => words.some(w => has(v, w)),
    ];
    for (const tier of tiers) {
      const found = kept.filter(tier);
      if (found.length) { found.forEach(v => matched.add(v)); break; }
    }
  }
  return matched.size ? kept.filter(v => matched.has(v)) : kept;
}

/** Calcul simplifié pour la grille meilleur choix (même formule, retour réduit) */
export function computeLeaseForGrid(inputs: LeaseInputs): {
  monthly: number;
  monthlyBeforeTax: number;
  rate: number;
  term: number;
  residualPct: number;
  residualValue: number;
  coutEmprunt: number;
  leaseCash: number;
  kmPerYear: number;
  weekly: number;
  weeklyBeforeTax: number;
  biweekly: number;
  biweeklyBeforeTax: number;
} & { kmPerYear: number } {
  const netCapCost = computeNetCapCost(inputs);
  const residualValue = computeResidual(inputs.pdsf, inputs.residualPct, inputs.kmPerYear, inputs.term);
  const { monthlyBeforeTax, financeCharge } = computePMTAdvance(netCapCost, residualValue, inputs.rate, inputs.term);
  const taxes = computePaymentTaxes(inputs, netCapCost, residualValue, monthlyBeforeTax);
  const monthly = monthlyBeforeTax + taxes.total;
  // Même calcul que la carte du taux choisi : l'intérêt est refait sur 26 ou 52 périodes.
  // Avant le 30 déc. 2026 la boîte « Meilleur choix » divisait le mensuel (× 12 / 52) et
  // montrait 316,46 $ là où la carte montrait 317,15 $ pour le même terme.
  const perPeriod = (periodsPerYear: number) => {
    const beforeTax = computePMTAdvance(netCapCost, residualValue, inputs.rate, inputs.term, periodsPerYear).monthlyBeforeTax;
    const tax = computePaymentTaxes(inputs, netCapCost, residualValue, beforeTax, periodsPerYear).total;
    return { beforeTax: Math.max(0, beforeTax), afterTax: Math.max(0, beforeTax + tax) };
  };
  const biweekly = perPeriod(26);
  const weekly = perPeriod(52);

  return {
    monthly: Math.max(0, monthly),
    monthlyBeforeTax: Math.max(0, monthlyBeforeTax),
    weekly: weekly.afterTax,
    weeklyBeforeTax: weekly.beforeTax,
    biweekly: biweekly.afterTax,
    biweeklyBeforeTax: biweekly.beforeTax,
    rate: inputs.rate,
    term: inputs.term,
    residualPct: inputs.residualPct,
    residualValue,
    coutEmprunt: financeCharge * inputs.term,
    leaseCash: inputs.leaseCash,
    kmPerYear: 0, // sera set par l'appelant
  };
}

// === Matching vehicule ===

export function findResidualVehicle(
  vehicles: any[],
  brand: string,
  model: string,
  trim: string,
  bodyStyle?: string
): any | null {
  const brandLower = brand.toLowerCase();
  const modelLower = model.toLowerCase();
  const trimLower = (trim || '').toLowerCase();
  const bodyStyleLower = (bodyStyle || '').toLowerCase();

  // If trim starts with model name + extra word(s), use extended model for better matching
  // e.g., model="Grand Cherokee", trim="Grand Cherokee L Altitude..." → effectiveModel="grand cherokee l"
  let effectiveModel = modelLower;
  if (trimLower.startsWith(modelLower + ' ')) {
    const extra = trimLower.slice(modelLower.length).trim().split(/[\s(]/)[0];
    if (extra && extra.length >= 1 && extra.length <= 5) {
      effectiveModel = modelLower + ' ' + extra;
    }
  }

  // Extract trim keywords for fuzzy matching
  const combined = (trimLower + ' ' + modelLower).replace(/[()]/g, ' ');
  const skipWords = new Set(['cpos', 'grand', 'cherokee', 'ram', 'dodge', 'jeep', 'chrysler', 'fiat', 'all', 'new', 'model', 'models', 'excl', 'excludes', 'excluding', 'with', 'plus']);
  const trimKeywords = combined.split(/[\s,/]+/).filter(w => w.length > 3 && !skipWords.has(w));

  const matchesBrand = (v: any) => v.brand.toLowerCase() === brandLower;

  // Model matching: use effectiveModel first, then fallback to modelLower
  const matchesModelExact = (v: any) => {
    const vm = (v.model_name || '').toLowerCase().trim();
    return vm === effectiveModel;
  };
  const matchesModelLoose = (v: any) => {
    const vm = (v.model_name || '').toLowerCase().trim();
    return vm.startsWith(effectiveModel) || effectiveModel.startsWith(vm);
  };
  // Fallback: original model name (less specific)
  const matchesModelBase = (v: any) => {
    const vm = (v.model_name || '').toLowerCase().trim();
    return vm === modelLower || vm.startsWith(modelLower) || modelLower.startsWith(vm);
  };

  const matchesTrimExact = (v: any) => {
    const vt = (v.trim || '').toLowerCase();
    if (!trimLower) return true;
    return vt.includes(trimLower) || trimLower.includes(vt);
  };

  // When trim contains commas (e.g., "Sport, Rebel"), split into variants
  // and match the FIRST variant with highest priority
  const trimVariants = trimLower.split(/[,\/]/).map((t: string) => t.trim()).filter((t: string) => t.length > 0);
  const primaryTrim = trimVariants[0] || trimLower;

  const matchesTrimPrimary = (v: any) => {
    const vt = (v.trim || '').toLowerCase();
    if (!primaryTrim) return true;
    return vt === primaryTrim || vt.includes(primaryTrim) || primaryTrim.includes(vt);
  };

  const matchesTrimKeyword = (v: any) => {
    const vt = (v.trim || '').toLowerCase();
    const vm = (v.model_name || '').toLowerCase();
    const target = vt + ' ' + vm;
    return trimKeywords.some(kw => target.includes(kw));
  };

  // P0: exact model + body_style + PRIMARY trim (first variant before comma)
  if (bodyStyleLower && trimVariants.length > 1) {
    const match = vehicles.find((v: any) =>
      matchesBrand(v) && matchesModelExact(v) && matchesTrimPrimary(v) &&
      (v.body_style || '').toLowerCase() === bodyStyleLower
    );
    if (match) return match;
  }

  // P1: exact model + body_style + trim
  if (bodyStyleLower) {
    const match = vehicles.find((v: any) =>
      matchesBrand(v) && matchesModelExact(v) && matchesTrimExact(v) &&
      (v.body_style || '').toLowerCase() === bodyStyleLower
    );
    if (match) return match;
  }

  // P1.5: exact model + PRIMARY trim (no body_style)
  if (trimVariants.length > 1) {
    const match = vehicles.find((v: any) =>
      matchesBrand(v) && matchesModelExact(v) && matchesTrimPrimary(v)
    );
    if (match) return match;
  }

  // P2: exact model + exact trim
  const exactBoth = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelExact(v) && matchesTrimExact(v)
  );
  if (exactBoth) return exactBoth;

  // P3: loose model + exact trim
  const looseTrim = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelLoose(v) && matchesTrimExact(v)
  );
  if (looseTrim) return looseTrim;

  // P4: exact model + keyword trim
  const exactKw = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelExact(v) && matchesTrimKeyword(v)
  );
  if (exactKw) return exactKw;

  // P5: loose model + keyword trim
  const looseKw = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelLoose(v) && matchesTrimKeyword(v)
  );
  if (looseKw) return looseKw;

  // P6: exact model only (no trim)
  const exactOnly = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelExact(v)
  );
  if (exactOnly) return exactOnly;

  // P7: loose model only (fallback)
  const looseOnly = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelLoose(v)
  );
  if (looseOnly) return looseOnly;

  // P8: base model (original, less specific) + trim
  const baseTrim = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelBase(v) && matchesTrimExact(v)
  );
  if (baseTrim) return baseTrim;

  // P9: base model + keyword
  const baseKw = vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelBase(v) && matchesTrimKeyword(v)
  );
  if (baseKw) return baseKw;

  // P10: base model only
  return vehicles.find((v: any) =>
    matchesBrand(v) && matchesModelBase(v)
  ) || null;
}

// === Association programme d'achat -> ligne de location ===

const RATE_STOPWORDS = new Set(['models', 'model', 'all', 'and', 'with', 'w', 'the', 'engine', 'cpos', 'jl', 'new']);

function rateTokens(text: string): string[] {
  return text.toLowerCase().replace(/[()\/,&]/g, ' ').split(/\s+/)
    .filter(t => t && !RATE_STOPWORDS.has(t));
}

/** Sépare ce qu'une ligne couvre de ce qu'elle exclut : « (excludes X, Y) », « (excl …) », « (non …) ». */
function rateConditions(text: string): { positive: Set<string>; excluded: string[][]; positiveText: string } {
  let positive = '';
  const excluded: string[][] = [];
  let i = 0;
  while (i < text.length) {
    if (text[i] === '(') {
      let depth = 1;
      let j = i + 1;
      while (j < text.length && depth > 0) {
        if (text[j] === '(') depth++;
        else if (text[j] === ')') depth--;
        j++;
      }
      const inner = text.slice(i + 1, depth === 0 ? j - 1 : j);
      const keyword = inner.match(/^\s*(excludes|excluding|excl\.?|non)\s+/i);
      if (keyword) {
        // Éléments séparés par une virgule ou « and », hors parenthèses imbriquées
        const items: string[] = [];
        let level = 0;
        let current = '';
        const body = inner.slice(keyword[0].length);
        for (let k = 0; k < body.length; k++) {
          const ch = body[k];
          if (ch === '(') level++;
          if (ch === ')') level--;
          const isAnd = level === 0 && body.slice(k, k + 5).toLowerCase() === ' and ';
          if (level === 0 && (ch === ',' || isAnd)) {
            items.push(current);
            current = '';
            if (isAnd) k += 4;
          } else {
            current += ch;
          }
        }
        items.push(current);
        items.map(rateTokens).filter(tokens => tokens.length > 0).forEach(tokens => excluded.push(tokens));
      } else {
        positive += '(' + inner + ')';
      }
      i = j;
    } else {
      positive += text[i];
      i++;
    }
  }
  return { positive: new Set(rateTokens(positive)), excluded, positiveText: positive.replace(/\s+/g, ' ').trim() };
}

const rateKey = (text: string) => text.toLowerCase().replace(/[^a-z0-9*]/g, '');

/**
 * Ligne de location d'un programme d'achat, en respectant les exclusions écrites
 * dans les deux noms. null si rien de sûr : l'appelant retombe sur l'ancienne règle.
 */
export function matchRateEntry(vehicleList: any[], brand: string, model: string, trim: string): any | null {
  const brandLower = brand.toLowerCase();
  const stripBrand = (name: string) => name.toLowerCase().startsWith(brandLower + ' ') ? name.slice(brandLower.length + 1) : name;
  const rows = (vehicleList || []).filter((v: any) => (v.brand || '').toLowerCase() === brandLower);
  const wanted = `${stripBrand(model)} ${trim || ''}`;

  // 1. Même nom, à la ponctuation près
  const exact = rows.find((v: any) => rateKey(stripBrand(v.model || '')) === rateKey(wanted));
  if (exact) return exact;

  // 2. Meilleur recoupement de mots, sans jamais prendre une ligne exclue
  const program = rateConditions(wanted);
  const modelTokens = rateTokens(stripBrand(model));
  const covers = (item: string[], positive: Set<string>) => item.every(token => positive.has(token));
  let best: any = null;
  let bestScore = 0;
  for (const row of rows) {
    const candidate = rateConditions(stripBrand(row.model || ''));
    if (!modelTokens.every(token => candidate.positive.has(token))) continue;
    if (program.excluded.some(item => covers(item, candidate.positive))) continue;
    if (candidate.excluded.some(item => covers(item, program.positive))) continue;
    let shared = 0;
    program.positive.forEach(token => { if (candidate.positive.has(token)) shared++; });
    const score = shared - candidate.positive.size * 0.01;
    if (score > bestScore) {
      best = row;
      bestScore = score;
    }
  }
  return best;
}

export function findRateEntry(
  vehicleList: any[],
  brand: string,
  model: string,
  trim: string
): any | null {
  const matched = matchRateEntry(vehicleList, brand, model, trim);
  if (matched) return matched;

  const brandLower = brand.toLowerCase();
  const modelLower = model.toLowerCase();
  const trimLower = (trim || '').toLowerCase();

  // Priorité: match modèle + trim
  let entry = vehicleList?.find((v: any) => {
    const vModel = rateConditions(v.model || '').positiveText.toLowerCase();  // sans les exclusions
    const vBrand = v.brand.toLowerCase();
    if (vBrand !== brandLower) return false;
    const hasModel = vModel.includes(modelLower) || modelLower.includes(v.model.toLowerCase());
    if (!hasModel) return false;
    if (!trimLower) return true;
    return vModel.includes(trimLower) || trimLower.split(',').some((t: string) => vModel.includes(t.trim()));
  });

  // Fallback: match modèle seul
  if (!entry) {
    entry = vehicleList?.find((v: any) => {
      const vModel = rateConditions(v.model || '').positiveText.toLowerCase();  // sans les exclusions
      const vBrand = v.brand.toLowerCase();
      if (vBrand !== brandLower) return false;
      return vModel.includes(modelLower) || modelLower.includes(v.model.toLowerCase());
    });
  }

  return entry || null;
}

/** Calcule l'ajustement km pour un terme donné */
export function getKmAdjustment(
  kmAdjustments: any,
  kmPerYear: number,
  term: number
): number {
  if (kmPerYear === 24000 || !kmAdjustments) return 0;
  return kmAdjustments[String(kmPerYear)]?.[String(term)] || 0;
}
