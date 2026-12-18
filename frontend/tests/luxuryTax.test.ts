/**
 * Taxe de luxe fédérale : vérifiée contre TAQ (Location SCI) le 18 décembre 2026.
 */
import { computeLuxuryTax, isLuxuryTaxExempt } from '../utils/luxuryTax';
import { computeLeasePayment, LeaseInputs } from '../utils/leaseCalculator';

const lease = (price: number, leaseCash: number, applies: boolean): LeaseInputs => ({
  price, pdsf: price, leaseCash, rate: 8.99, term: 60, residualPct: 40,
  fraisDossier: 259.95 + 77.65, totalAccessoires: 0, rabaisConcess: 0, soldeReporte: 0,
  tradeValue: 0, tradeOwed: 0, comptant: 0, bonusCash: 0, luxuryTaxApplies: applies,
});

describe('Taxe de luxe', () => {
  test('aucune taxe à 100 000 $ ou moins', () => {
    expect(computeLuxuryTax(100000)).toBe(0);
    expect(computeLuxuryTax(85000)).toBe(0);
  });

  test('20 % de l\'excédent, puis 10 % du prix au-delà de 200 000 $', () => {
    expect(computeLuxuryTax(110000)).toBe(2000);
    expect(computeLuxuryTax(250000)).toBe(25000);
  });

  test('mêmes montants que TAQ : Ram 1500 Limited et RHO', () => {
    // Prix + frais de dossier + frais TAQ - lease cash de 11 500 $
    expect(computeLuxuryTax(113605 + 259.95 + 77.65 - 11500)).toBe(488.52);
    expect(computeLuxuryTax(135895 + 259.95 + 77.65 - 11500)).toBe(4946.52);
  });

  test('Ram 2500 à 5500 et châssis-cabines exemptés ; 1500 et Grand Wagoneer taxés', () => {
    expect(isLuxuryTaxExempt('2500')).toBe(true);
    expect(isLuxuryTaxExempt('Ram 3500 Heavy Duty')).toBe(true);
    expect(isLuxuryTaxExempt('', '5500 Chassis Cab')).toBe(true);
    expect(isLuxuryTaxExempt('Chassis Cab')).toBe(true);
    expect(isLuxuryTaxExempt('1500')).toBe(false);
    expect(isLuxuryTaxExempt('Grand Wagoneer', undefined)).toBe(false);
    expect(isLuxuryTaxExempt('Wrangler')).toBe(false);
  });

  test('la location capitalise la taxe de luxe et l\'affiche', () => {
    const avec = computeLeasePayment(lease(135895, 11500, true));
    const sans = computeLeasePayment(lease(135895, 11500, false));
    expect(avec.luxuryTax).toBe(4946.52);
    expect(sans.luxuryTax).toBe(0);
    expect(Math.round((avec.capCost - sans.capCost) * 100) / 100).toBe(4946.52);
    expect(avec.weeklyBeforeTax).toBeGreaterThan(sans.weeklyBeforeTax);
  });

  test('aucun effet sous 100 000 $', () => {
    const r = computeLeasePayment(lease(60000, 0, true));
    expect(r.luxuryTax).toBe(0);
  });
});
