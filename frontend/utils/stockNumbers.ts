// Numéros de stock à donner aux véhicules que DealerConnect liste sans numéro (22 déc. 2026).
// Textes FR/EN et nettoyage du numéro tapé, sans React, pour les tests.

export type Lang = 'fr' | 'en';

export interface StockNumberRow {
  vin: string;
  stock_no: string;
  assigned: boolean;
  year?: number;
  brand?: string;
  model?: string;
  trim?: string;
  model_code?: string;
  color?: string;
  paint_name?: string;
  stage?: string;
  ordered_for?: string;
}

const TEXT = {
  fr: {
    button: 'Numéros à donner',
    title: 'Numéros de stock à donner',
    intro: "Véhicules de DealerConnect que le site n'affiche pas encore. Tapez le numéro de stock une fois : la fiche le prend partout (inventaire, calculateur, Loans) jusqu'à ce que le site l'affiche.",
    empty: 'Aucun véhicule sans numéro de stock.',
    save: 'Enregistrer',
    saved: 'Enregistré',
    clear: 'Retirer',
    placeholder: 'N° de stock',
    orderedFor: 'Commandé pour :',
    toFill: (n: number) => (n === 1 ? '1 véhicule en stock à numéroter' : `${n} véhicules en stock à numéroter`),
    stages: { en_stock: 'En stock', en_route: 'En route', en_construction: 'En construction', commande: 'Commandé' } as Record<string, string>,
    error: "Le numéro n'a pas pu être enregistré",
    invalid: 'Lettres et chiffres seulement, 3 à 12 caractères',
  },
  en: {
    button: 'Numbers to assign',
    title: 'Stock numbers to assign',
    intro: 'DealerConnect vehicles the website does not show yet. Type the stock number once: the vehicle uses it everywhere (inventory, calculator, Loans) until the website shows it.',
    empty: 'No vehicle without a stock number.',
    save: 'Save',
    saved: 'Saved',
    clear: 'Remove',
    placeholder: 'Stock #',
    orderedFor: 'Ordered for:',
    toFill: (n: number) => (n === 1 ? '1 in-stock vehicle to number' : `${n} in-stock vehicles to number`),
    stages: { en_stock: 'In stock', en_route: 'In transit', en_construction: 'In production', commande: 'Ordered' } as Record<string, string>,
    error: 'The number could not be saved',
    invalid: 'Letters and digits only, 3 to 12 characters',
  },
};

export function stockText(lang: Lang = 'fr') {
  return TEXT[lang] || TEXT.fr;
}

/** Même règle que le serveur : majuscules, sans « # » ni espaces, 3 à 12 caractères, jamais « DC-… ». */
export function cleanStock(value: string): string | null {
  const text = String(value || '').trim().toUpperCase().replace(/^#+/, '').replace(/\s+/g, '');
  if (!/^[A-Z0-9][A-Z0-9-]{1,10}[A-Z0-9]$/.test(text) || text.startsWith('DC-')) return null;
  return text;
}

export function rowTitle(row: StockNumberRow): string {
  return [row.year, row.brand, row.model, row.trim].filter(Boolean).join(' ');
}

export function rowDetails(row: StockNumberRow, lang: Lang = 'fr'): string {
  const stage = stockText(lang).stages[row.stage || ''] || '';
  return [`NIV …${String(row.vin).slice(-8)}`, row.model_code, row.paint_name || row.color, stage].filter(Boolean).join(' · ');
}
