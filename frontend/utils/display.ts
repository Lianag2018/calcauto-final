// Petites règles d'affichage partagées (CRM et Admin).

/** Montant en dollars : jamais une seule décimale (« 728,60 $ », pas « 728,6 $ »). */
export function formatMoney(amount: number): string {
  const n = Number(amount) || 0;
  const cents = Math.round(n * 100) % 100 !== 0;
  return new Intl.NumberFormat('fr-CA', {
    style: 'currency', currency: 'CAD',
    minimumFractionDigits: cents ? 2 : 0, maximumFractionDigits: cents ? 2 : 0,
  }).format(n);
}

/** Nom du modèle sans la note du programme : « Cherokee (excluding Base (KMJL74)) » → « Cherokee ». */
export function cleanModelLabel(model: string | null | undefined): string {
  return String(model || '').replace(/\s*\((?:excluding|excl\.?|except|sauf)\b.*$/i, '').trim();
}

/** Le serveur envoie l'heure universelle sans fuseau : on l'indique, pour afficher l'heure d'ici. */
export function parseServerDate(value: string): Date {
  const s = String(value).trim();
  const hasTime = /\d{2}:\d{2}/.test(s);
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(s);
  return new Date(hasTime && !hasZone ? s.replace(' ', 'T') + 'Z' : s);
}

/** Années offertes : celles des programmes chargés, la plus récente d'abord. */
export function programYears(programs: { year: number }[], fallback: number[] = [2026, 2025]): number[] {
  const years = [...new Set(programs.map(p => Number(p.year)).filter(Boolean))].sort((a, b) => b - a);
  return years.length ? years : fallback;
}
