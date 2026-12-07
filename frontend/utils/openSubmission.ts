// Rouvrir un calcul sauvegardé dans le calculateur (7 déc. 2026).
// Sert à la fiche client (bouton « Ouvrir ») et au lien des Relances d'eTradeValue.
export const RESTORE_KEY = 'calcauto_restore_state';

export type SavedSubmission = {
  client_name?: string; client_email?: string; client_phone?: string;
  vehicle_brand?: string; vehicle_model?: string; vehicle_year?: number;
  vehicle_price?: number; term?: number; selected_option?: string; rate?: number;
  calculator_state?: Record<string, any> | null;
};

export const clientOf = (sub: SavedSubmission) => ({
  clientName: sub.client_name || '',
  clientEmail: sub.client_email || '',
  clientPhone: sub.client_phone || '',
});

export const hasFullState = (sub: SavedSubmission) =>
  !!sub.calculator_state && typeof sub.calculator_state === 'object';

// L'état complet s'il a été sauvegardé ; sinon un état partiel tiré des champs du calcul
// (anciens calculs), avec le programme du même véhicule s'il est fourni.
export function restoreStateFor(sub: SavedSubmission, programs: any[] = []): Record<string, any> {
  if (hasFullState(sub)) return { ...(sub.calculator_state as Record<string, any>), ...clientOf(sub) };
  const matched = (programs || []).find((p: any) =>
    p.brand === sub.vehicle_brand && p.model === sub.vehicle_model && p.year === sub.vehicle_year);
  const r = sub.rate || 0;
  return {
    vehiclePrice: String(sub.vehicle_price || ''),
    selectedTerm: sub.term || 72,
    selectedOption: sub.selected_option || '1',
    paymentFrequency: 'monthly',
    selectedBrand: sub.vehicle_brand || '',
    selectedModel: sub.vehicle_model || '',
    selectedYear: sub.vehicle_year || 2025,
    selectedProgram: matched || {
      brand: sub.vehicle_brand, model: sub.vehicle_model, year: sub.vehicle_year,
      consumer_cash: 0, bonus_cash: 0,
      option1_rates: { rate_36: r, rate_48: r, rate_60: r, rate_72: r, rate_84: r, rate_96: r },
    },
    ...clientOf(sub),
  };
}
