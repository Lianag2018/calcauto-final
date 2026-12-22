import { bonusSummary, kindText, money, IMPORT_TEXT } from '../utils/importBonuses';

const ram = {
  brand: 'Ram', model: '1500', trim: 'Big Horn', year: 2026, bonus_cash: 0, loyalty_bonus_cash: 1500,
  loyalty_bonus_cash_program: { code: '2646N1', name: 'Ram & Jeep Loyalty Bonus Cash' },
  special_offers: [{ code: '2646N1', name: 'Ram & Jeep Loyalty Bonus Cash', kind: 'loyalty', tax: 'after',
    amount: 1500, condition: 'Ram 1500 (DT)', eligible_customers: 'Customers that own a Chrysler' }],
};
const jeep = { brand: 'Jeep', model: 'Wrangler', trim: '4-Door', year: 2026, bonus_cash: 2000,
  bonus_cash_program: { code: '2618H1', name: 'Holiday Bonus Cash' }, special_offers: [] };

test('chaque boni du PDF est listé une fois, avec ses véhicules', () => {
  const lines = bonusSummary([ram, { ...ram, trim: 'Sport' }, jeep]);
  expect(lines.map(l => [l.code, l.amount, l.kind, l.vehicles.length])).toEqual([
    ['2646N1', 1500, 'loyalty', 2], ['2618H1', 2000, 'other', 1]]);
  expect(lines[0].eligible).toBe('Customers that own a Chrysler');
});

test('rien inventé : sans montant, pas de ligne', () => {
  expect(bonusSummary([{ brand: 'Jeep', special_offers: [{ code: 'X', amount: 0 }] }])).toEqual([]);
  expect(bonusSummary(null as any)).toEqual([]);
});

test('textes en français et en anglais', () => {
  expect(kindText('loyalty', 'fr')).toContain('Fidélité');
  expect(kindText('loyalty', 'en')).toContain('Loyalty');
  expect(money(2000, 'fr')).toBe('2 000 $');
  expect(money(2000, 'en')).toBe('$2,000');
  expect(Object.keys(IMPORT_TEXT.fr).sort()).toEqual(Object.keys(IMPORT_TEXT.en).sort());
});
