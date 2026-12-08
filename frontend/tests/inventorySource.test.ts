import { sourceNotice } from '../utils/inventorySource';

describe('bandeau de l\'inventaire du site', () => {
  it('rien pour Kennebec ni pour un compte sans concession', () => {
    expect(sourceNotice(null)).toBeNull();
    expect(sourceNotice({ source: 'calcauto', available: true })).toBeNull();
  });

  it('un inventaire qui date reste affiché avec un avertissement', () => {
    const n = sourceNotice({ source: 'etradevalue', available: true, stellantis: true, stale: true, updated_at: '2026-12-01T03:00:00Z' });
    expect(n!.warn).toBe(true);
    expect(n!.text).toContain('pas à jour');
  });

  it('une marque hors Stellantis : usagés seulement', () => {
    const n = sourceNotice({ source: 'etradevalue', available: true, stellantis: false, stale: false, updated_at: '2026-12-07T03:00:00Z' });
    expect(n!.warn).toBe(false);
    expect(n!.text).toContain('Usagés seulement');
  });

  it('jamais lu ou injoignable : dit clairement', () => {
    expect(sourceNotice({ source: 'etradevalue', available: true, stellantis: true })!.text).toContain('pas encore chargé');
    expect(sourceNotice({ source: 'etradevalue', available: false })!.text).toContain('non joignable');
  });
});
