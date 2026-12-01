// Profit d'un véhicule, document interne : jamais imprimé, ni envoyé par texto ou courriel.
// Règles de Daniel (30 nov. 2026) : le neuf part du PDSF du site, moins le coûtant de la
// facture. Les rabais Stellantis et les frais de dossier n'y entrent pas.
const n = (v: any): number => { const x = parseFloat(String(v ?? '').replace(',', '.')); return Number.isFinite(x) ? x : 0; };

/** Profit de départ, ou null sans coûtant : jamais un chiffre inventé. */
export function startingProfit(vehicle: any): number | null {
  const cost = n(vehicle?.net_cost);
  if (cost <= 0) return null;
  const price = vehicle?.type === 'occasion'
    ? n(vehicle?.asking_price)
    : n(vehicle?.calc_price) || Math.max(n(vehicle?.msrp), n(vehicle?.asking_price));
  return price > 0 ? price - cost : null;
}

export interface DealProfit { sale: number; cost: number; discount: number; accessories: number; tradeOver: number; profit: number; percent: number }

/** `accessoryCost` et `tradeValue` vides : les accessoires et l'échange ne changent rien. */
export function dealProfit(d: { price: any; netCost: any; discount?: any; accessories?: any; accessoryCost?: any; tradeGiven?: any; tradeValue?: any }): DealProfit | null {
  const price = n(d.price), cost = n(d.netCost), discount = Math.max(0, n(d.discount));
  if (price <= 0 || cost <= 0) return null;
  const filled = (v: any) => String(v ?? '').trim() !== '';
  const sold = n(d.accessories);
  const accessories = filled(d.accessoryCost) ? sold - n(d.accessoryCost) : 0;
  const tradeOver = filled(d.tradeValue) && n(d.tradeGiven) > 0 ? n(d.tradeGiven) - n(d.tradeValue) : 0;
  const sale = price - discount + sold;
  const profit = price - discount - cost + accessories - tradeOver;
  return { sale, cost, discount, accessories, tradeOver, profit, percent: sale > 0 ? (profit / sale) * 100 : 0 };
}
