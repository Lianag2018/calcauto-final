import { cleanStock, rowDetails, rowTitle, stockText } from '../utils/stockNumbers';

describe('numéros de stock à donner', () => {
  it('nettoie ou refuse le numéro tapé, comme le serveur', () => {
    expect(cleanStock(' #47038 ')).toBe('47038');
    expect(cleanStock('ab-12')).toBe('AB-12');
    expect(cleanStock('47 040')).toBe('47040');
    expect(cleanStock('12')).toBeNull();
    expect(cleanStock('DC-VG417099')).toBeNull();
    expect(cleanStock('4703<8')).toBeNull();
  });

  it('décrit le véhicule en français et en anglais', () => {
    const row = { vin: '3C6UR5EL0VG417099', stock_no: '', assigned: false, year: 2027, brand: 'Ram', model: '2500', trim: 'Rebel', model_code: 'DJ7X91', paint_name: 'Rouge', stage: 'en_stock' };
    expect(rowTitle(row)).toBe('2027 Ram 2500 Rebel');
    expect(rowDetails(row, 'fr')).toBe('NIV …VG417099 · DJ7X91 · Rouge · En stock');
    expect(rowDetails(row, 'en')).toBe('NIV …VG417099 · DJ7X91 · Rouge · In stock');
    expect(stockText('en').toFill(2)).toBe('2 in-stock vehicles to number');
  });
});
