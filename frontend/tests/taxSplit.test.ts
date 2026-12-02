import { beforeTaxPayment } from '../utils/taxSplit';

describe('versement de financement avant taxes', () => {
  it('retire la part des taxes financées (soumission Fiat 500e du 2 déc. 2026)', () => {
    // 101,78 $ par semaine sur 31 756,28 $ financés, dont 5 308,33 $ de taxes
    expect(beforeTaxPayment(101.78, 31756.28, 5308.33)).toBeCloseTo(84.77, 2);
  });
  it('rend le même versement sans taxes ni capital', () => {
    expect(beforeTaxPayment(250, 20000, 0)).toBe(250);
    expect(beforeTaxPayment(0, 0, 100)).toBe(0);
  });
  it('ne descend jamais sous zéro', () => {
    expect(beforeTaxPayment(50, 1000, 5000)).toBe(0);
  });
});
