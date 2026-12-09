import { etvEntryUrl, showEtvEntry } from '../utils/etvEntry';

describe('entrée avec le compte eTradeValue', () => {
  it('mène au lien direct du calculateur d\'eTradeValue', () => {
    expect(etvEntryUrl()).toBe('https://app.etradevalue.ca/?tab=calculateur&ouvrir=1');
    expect(etvEntryUrl('https://exemple.test/')).toBe('https://exemple.test/?tab=calculateur&ouvrir=1');
    expect(etvEntryUrl('   ')).toBe('https://app.etradevalue.ca/?tab=calculateur&ouvrir=1');
  });

  it('ne s\'offre qu\'en pleine page dans un navigateur', () => {
    const top: any = { location: {} };
    top.self = top; top.top = top;
    expect(showEtvEntry(top)).toBe(true);
    // Dans le cadre d'eTradeValue : pas de bouton.
    expect(showEtvEntry({ location: {}, self: {}, top: {} })).toBe(false);
    // Dans l'application : pas de bouton.
    expect(showEtvEntry({ ...top, ReactNativeWebView: {} })).toBe(false);
    expect(showEtvEntry(undefined)).toBe(false);
  });
});
