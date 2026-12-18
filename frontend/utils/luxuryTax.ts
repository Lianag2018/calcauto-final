/**
 * Taxe de luxe fédérale (Loi sur la taxe sur certains biens de luxe), véhicules neufs.
 *
 * Au-delà de 100 000 $, la taxe est le moins élevé de :
 *   - 10 % du prix total du véhicule ;
 *   - 20 % de la partie du prix qui dépasse 100 000 $.
 *
 * Les camions lourds en sont exemptés (Ram 2500, 3500, 4500, 5500 et les châssis-cabines),
 * règle de Daniel du 18 déc. 2026. Les Ram 1500, Grand Wagoneer, Wrangler 392, etc. la paient.
 * Vérifié contre TAQ (Location SCI) le 18 déc. 2026 : même taxe et même paiement.
 */

export const LUXURY_TAX_THRESHOLD = 100000;

/** Vrai si le modèle est un camion lourd exempté (2500 à 5500, châssis-cabine). */
export function isLuxuryTaxExempt(...models: Array<string | null | undefined>): boolean {
  return models.some(m => /\b(2500|3500|4500|5500)\b/.test(m || '') || /chassis/i.test(m || ''));
}

/** Taxe de luxe sur un prix total avant TPS/TVQ, arrondie au cent. */
export function computeLuxuryTax(totalPrice: number): number {
  if (!(totalPrice > LUXURY_TAX_THRESHOLD)) return 0;
  const tax = Math.min(totalPrice * 0.1, (totalPrice - LUXURY_TAX_THRESHOLD) * 0.2);
  return Math.round(tax * 100) / 100;
}
