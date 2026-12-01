import { tradeFacts, tradeForClient, tradeFromDossier, tradeSmsLines } from '../utils/tradeVehicle';
import { newQuoteSms } from '../utils/quoteSms';

const trade = tradeFromDossier('Client Essai', { year: '2020', make: 'Ram', model: '1500', vin: '1C6SRFLT0LN000000', color: 'Gris', km: 85000 });

describe('échange de la soumission', () => {
  it('décrit marque, modèle, série et couleur', () => {
    expect(tradeFacts(trade).map((f) => f.value)).toEqual(['2020 Ram 1500', '1C6SRFLT0LN000000', 'Gris', expect.stringMatching(/85.000 km/)]);
  });
  it("ne part jamais au nom d'un autre client", () => {
    expect(tradeForClient(trade, ' client essai ')).toBe(trade);
    expect(tradeForClient(trade, 'Autre Client')).toBe(null);
  });
  it('rien sans valeur ni solde', () => {
    expect(tradeSmsLines(trade, 0, 0)).toEqual([]);
    expect(tradeFromDossier('Client Essai', {})).toBe(null);
  });
  it('paraît dans le texto', () => {
    const sms = newQuoteSms({ vehicle: 'Ram 1500 2027', price: 74685, frequency: 'monthly', trade: tradeSmsLines(trade, 28500, 0) });
    expect(sms).toContain('2020 Ram 1500');
    expect(sms).toMatch(/Valeur accordée : 28.500 \$/);
    expect(sms).not.toContain('\n\n\n');
  });
});
