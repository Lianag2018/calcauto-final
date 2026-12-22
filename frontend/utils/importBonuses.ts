// Résumé des bonis lus dans le PDF du mois, montré avant « Approuver et Sauvegarder ».
// Tout vient de l'extraction : rien n'est ajouté ni deviné ici.

export type ImportLang = 'fr' | 'en';

export interface BonusLine {
  code: string;
  name: string;
  kind: string;          // loyalty, conquest, other…
  tax: string;           // before / after
  amount: number;
  condition: string;
  eligible: string;
  vehicles: string[];
}

export const IMPORT_TEXT = {
  fr: {
    autoTitle: 'Lues automatiquement à chaque import',
    autoHint: 'Bonis, fidélité et règles : pas besoin de les cocher.',
    bonusTitle: 'Bonis et conditions trouvés dans le PDF',
    noBonus: 'Aucun boni trouvé dans ce PDF. Vérifiez avant de sauvegarder.',
    vehicles: (n: number) => `${n} véhicule${n > 1 ? 's' : ''}`,
    before: 'avant taxes', after: 'après taxes',
    loyalty: 'Fidélité (à cocher si le client a un véhicule de la marque)',
    conquest: 'Conquête (à cocher)', other: 'Pour tous',
    eligible: 'Clients admissibles', loyaltyLine: 'Fidélité :', bonusLine: 'Boni :',
    langButton: 'EN',
  },
  en: {
    autoTitle: 'Read automatically on every import',
    autoHint: 'Bonuses, loyalty and rules: no need to tick them.',
    bonusTitle: 'Bonuses and conditions found in the PDF',
    noBonus: 'No bonus found in this PDF. Check before saving.',
    vehicles: (n: number) => `${n} vehicle${n > 1 ? 's' : ''}`,
    before: 'before taxes', after: 'after taxes',
    loyalty: 'Loyalty (tick if the customer owns the brand)',
    conquest: 'Conquest (tick)', other: 'For everyone',
    eligible: 'Eligible customers', loyaltyLine: 'Loyalty:', bonusLine: 'Bonus:',
    langButton: 'FR',
  },
};

const label = (p: any) => [p?.brand, p?.model, p?.trim, p?.year].filter(Boolean).join(' ');

export function bonusSummary(programs: any[]): BonusLine[] {
  const lines = new Map<string, BonusLine>();
  const add = (o: any, program: any) => {
    const amount = Number(o?.amount) || 0;
    if (!amount) return;
    const code = String(o?.code || '');
    const tax = String(o?.tax || 'after');
    const key = `${code}|${amount}|${tax}`;
    const line = lines.get(key) || {
      code, name: String(o?.name || ''), kind: String(o?.kind || 'other'), tax, amount,
      condition: String(o?.condition || ''), eligible: String(o?.eligible_customers || ''), vehicles: [],
    };
    const name = label(program);
    if (name && !line.vehicles.includes(name)) line.vehicles.push(name);
    lines.set(key, line);
  };
  for (const p of programs || []) {
    const offers: any[] = Array.isArray(p?.special_offers) ? p.special_offers : [];
    offers.forEach(o => add(o, p));
    const codes = new Set(offers.map(o => String(o?.code || '')));
    // Prime du tableau absente des pages de bonis : on la montre quand même.
    if (p?.bonus_cash && !codes.has(String(p?.bonus_cash_program?.code || '-'))) {
      add({ ...p.bonus_cash_program, amount: p.bonus_cash, tax: 'after', kind: 'other' }, p);
    }
    if (p?.loyalty_bonus_cash && !codes.has(String(p?.loyalty_bonus_cash_program?.code || '-'))) {
      add({ ...p.loyalty_bonus_cash_program, amount: p.loyalty_bonus_cash, tax: 'after', kind: 'loyalty' }, p);
    }
  }
  return [...lines.values()].sort((a, b) => b.vehicles.length - a.vehicles.length || a.code.localeCompare(b.code));
}

export function kindText(kind: string, lang: ImportLang): string {
  const t = IMPORT_TEXT[lang];
  return kind === 'loyalty' ? t.loyalty : kind === 'conquest' ? t.conquest : t.other;
}

export function money(n: number, lang: ImportLang): string {
  const v = Math.round(Number(n) || 0).toLocaleString(lang === 'fr' ? 'fr-CA' : 'en-CA');
  return lang === 'fr' ? `${v.replace(/\u202f|\u00a0/g, ' ')} $` : `$${v}`;
}
