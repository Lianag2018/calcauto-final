/** Rabais que la concession affiche elle-même sur son site pour un véhicule neuf (21 déc. 2026,
 * règle de Daniel : il compte dans la location). Texte pour la case « Rabais concess. », vide sinon.
 * Les rabais du fabricant n'y sont pas : le programme les donne déjà. */
export function siteDealerRebate(vehicle: any): string {
  if (!vehicle || vehicle.type === 'occasion') return '';
  const amount = Number(vehicle.rabais_concession) || 0;
  return amount > 0 ? String(Math.round(amount * 100) / 100) : '';
}

/** Rabais de la concession selon le taux de location : jamais avec le taux réduit
 * (règle de Daniel, 21 déc. 2026). Le client choisit l'un ou l'autre. */
export function rebateForRate(option: 'standard' | 'alternative', rebate: string): number {
  return option === 'alternative' ? 0 : parseFloat(rebate) || 0;
}
