import { noProgramsText } from '../utils/programBrands';

describe('liste de programmes vide selon la marque', () => {
  it('message habituel quand des programmes sont chargés ou que la marque est inconnue', () => {
    expect(noProgramsText(40, ['kia'], 'fr', 'Aucun programme')).toBe('Aucun programme');
    expect(noProgramsText(0, undefined, 'fr', 'Aucun programme')).toBe('Aucun programme');
    expect(noProgramsText(0, [], 'fr', 'Aucun programme')).toBe('Aucun programme');
  });

  it('nomme la marque dont les programmes manquent', () => {
    expect(noProgramsText(0, ['kia'], 'fr', 'x')).toContain('Les programmes Kia ne sont pas encore dans CalcAuto');
    expect(noProgramsText(0, ['bmw', 'mini'], 'en', 'x')).toContain('BMW, Mini programs are not in CalcAuto yet');
    expect(noProgramsText(0, ['land rover'], 'fr', 'x')).toContain('Land Rover');
  });
});
