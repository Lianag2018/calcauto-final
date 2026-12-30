/** La boîte « Meilleur choix location » donne le même versement que la carte du taux (30 déc. 2026). */
import { computeLeaseForGrid, computeLeasePayment } from '../utils/leaseCalculator';

// Durango R/T 392 Premium, stock 47027 : 60 mois, 12 000 km, taux alternatif 5,49 %.
const inputs: any = {
  price: 99960, pdsf: 99960, term: 60, residualPct: 37, kmPerYear: 12000, fraisDossier: 260,
  totalAccessoires: 0, rabaisConcess: 0, soldeReporte: 0, tradeValue: 0, tradeOwed: 0, comptant: 0,
  bonusCash: 0, luxuryTaxApplies: true, rate: 5.49, leaseCash: 0,
};

test('même terme : la grille et la carte donnent le même versement, à chaque fréquence', () => {
  const card = computeLeasePayment(inputs);
  const grid = computeLeaseForGrid(inputs);
  expect(grid.weeklyBeforeTax).toBeCloseTo(card.weeklyBeforeTax, 6);
  expect(grid.weekly).toBeCloseTo(card.weekly, 6);
  expect(grid.biweeklyBeforeTax).toBeCloseTo(card.biweeklyBeforeTax, 6);
  expect(grid.biweekly).toBeCloseTo(card.biweekly, 6);
  expect(grid.monthlyBeforeTax).toBeCloseTo(card.monthlyBeforeTax, 6);
});

test('les chiffres de la capture : 317,15 $ la semaine, et non 316,46 $', () => {
  const grid = computeLeaseForGrid(inputs);
  expect(grid.weeklyBeforeTax).toBeCloseTo(317.15, 1);
  expect(grid.monthlyBeforeTax * 12 / 52).toBeCloseTo(316.46, 1);
});

test("l'écran ne divise plus le mensuel pour la location", () => {
  const src = require('fs').readFileSync(require('path').join(__dirname, '..', 'app', '(tabs)', 'index.tsx'), 'utf8');
  expect(src).not.toMatch(/bestLeaseOption\.monthly(BeforeTax)? \* 12/);
  expect(src).not.toMatch(/(std|alt)Row\.monthlyBeforeTax \* 12/);
});
