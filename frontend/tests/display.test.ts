import { cleanModelLabel, formatMoney, parseServerDate, programYears } from '../utils/display';

const plain = (s: string) => s.replace(/\s/g, ' ');

describe('affichage du CRM et de l’Admin', () => {
  it('un montant n’a jamais une seule décimale', () => {
    expect(plain(formatMoney(728.6))).toBe('728,60 $');
    expect(plain(formatMoney(21.4))).toBe('21,40 $');
    expect(plain(formatMoney(1540.8))).toBe('1 540,80 $');
    expect(plain(formatMoney(450))).toBe('450 $');
    expect(plain(formatMoney(1360.54))).toBe('1 360,54 $');
  });

  it('le nom du modèle perd la note du programme', () => {
    expect(cleanModelLabel('Cherokee (excluding Base (KMJL74))')).toBe('Cherokee');
    expect(cleanModelLabel('Grand Cherokee L')).toBe('Grand Cherokee L');
    expect(cleanModelLabel('Ram 1500 (DT)')).toBe('Ram 1500 (DT)');
    expect(cleanModelLabel(null)).toBe('');
  });

  it('une heure sans fuseau venue du serveur est lue en heure universelle', () => {
    expect(parseServerDate('2026-12-01T01:55:00').toISOString()).toBe('2026-12-01T01:55:00.000Z');
    expect(parseServerDate('2026-12-01 01:55:00.123456').toISOString()).toBe('2026-12-01T01:55:00.123Z');
    expect(parseServerDate('2026-12-01T01:55:00+00:00').toISOString()).toBe('2026-12-01T01:55:00.000Z');
    expect(parseServerDate('2026-11-30T20:55:00-05:00').toISOString()).toBe('2026-12-01T01:55:00.000Z');
    expect(parseServerDate('2026-12-01T01:55:00Z').toISOString()).toBe('2026-12-01T01:55:00.000Z');
  });

  it('les années offertes suivent les programmes chargés', () => {
    expect(programYears([{ year: 2026 }, { year: 2027 }, { year: 2026 }])).toEqual([2027, 2026]);
    expect(programYears([])).toEqual([2026, 2025]);
  });
});
