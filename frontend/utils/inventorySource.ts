// Bandeau de l'inventaire du site d'une autre concession (7 déc. 2026).

export interface InventorySource {
  source: string;
  available: boolean;
  stellantis?: boolean;
  updated_at?: string;
  stale?: boolean;
  count?: number;
}

// Bandeau au-dessus de la liste (7 déc.) : l'inventaire du site d'une autre concession reste
// affiché même s'il date, avec un avertissement ; une marque hors Stellantis n'a que ses usagés.
export function sourceNotice(src: InventorySource | null): { text: string; warn: boolean } | null {
  if (!src || src.source !== 'etradevalue') return null;
  if (!src.available) return { text: "⚠️ Inventaire du site non joignable pour l'instant : réessayez dans un moment.", warn: true };
  const when = src.updated_at ? new Date(src.updated_at).toLocaleString('fr-CA', { dateStyle: 'medium', timeStyle: 'short' }) : '';
  const used = src.stellantis ? '' : ' Usagés seulement : les programmes neufs de cette marque ne sont pas dans CalcAuto.';
  if (!when) return { text: `⚠️ Inventaire du site pas encore chargé.${used}`, warn: true };
  if (src.stale) return { text: `⚠️ Inventaire du site pas à jour : dernière lecture le ${when}.${used}`, warn: true };
  return { text: `Inventaire du site de la concession, lu le ${when}.${used}`, warn: false };
}
