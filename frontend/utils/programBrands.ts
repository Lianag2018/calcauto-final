// Lot 4 (7 déc. 2026) : chaque concession ne voit que les programmes de ses marques.
// Quand la liste est vide parce que ceux de sa marque ne sont pas encore dans CalcAuto,
// on le dit clairement au lieu du message habituel.

function brandLabel(brand: string): string {
  // Sigles écrits en majuscules ; les autres marques prennent une majuscule par mot.
  return ['bmw', 'gmc'].includes(brand) ? brand.toUpperCase() : brand.replace(/(^|[\s-])([a-z])/g, (_m, sep, c) => sep + c.toUpperCase());
}

export function noProgramsText(loaded: number, brands: string[] | undefined, lang: string, fallback: string): string {
  const mine = Array.isArray(brands) ? brands.filter(b => typeof b === 'string' && b) : [];
  // Des programmes sont chargés (la recherche n'en garde aucun) ou marques inconnues : message habituel.
  if (loaded > 0 || mine.length === 0) return fallback;
  const names = mine.slice(0, 3).map(brandLabel).join(', ');
  return lang === 'fr'
    ? `Les programmes ${names} ne sont pas encore dans CalcAuto. Les véhicules d'occasion se calculent quand même.`
    : `${names} programs are not in CalcAuto yet. Used vehicles can still be calculated.`;
}
