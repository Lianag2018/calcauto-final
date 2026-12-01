import { dealProfit, startingProfit } from '../utils/profit';

const deal = { price: '50000', netCost: 40000, discount: '1500', accessories: 1200, accessoryCost: '700', tradeGiven: '30000', tradeValue: '28500' };

test("exemple fictif", () => {
  const r = dealProfit(deal)!;
  expect([r.sale, r.profit]).toEqual([49700, 7500]);
  expect(r.percent.toFixed(1)).toBe('15.1');
});
test('accessoires ou échange sans coûtant : aucun effet', () => {
  expect(dealProfit({ ...deal, accessoryCost: '', tradeValue: '' })!.profit).toBe(8500);
  expect(dealProfit({ ...deal, tradeGiven: '' })!.tradeOver).toBe(0);
});
test('une perte reste une perte', () => expect(dealProfit({ price: 50000, netCost: 52000 })!.profit).toBe(-2000));
test('sans coûtant : rien, jamais le prix entier', () => {
  expect(dealProfit({ price: 50000, netCost: 0 })).toBeNull();
  expect(startingProfit({ type: 'neuf', msrp: 50000, net_cost: 0 })).toBeNull();
  expect(startingProfit({ type: 'neuf', msrp: 50000 })).toBeNull();
});
test('neuf : PDSF du site, pas le prix réduit par Stellantis', () =>
  expect(startingProfit({ type: 'neuf', msrp: 50000, asking_price: 45000, net_cost: 40000 })).toBe(10000));
test('occasion : prix affiché', () =>
  expect(startingProfit({ type: 'occasion', msrp: 30000, asking_price: 25000, net_cost: 20000 })).toBe(5000));
