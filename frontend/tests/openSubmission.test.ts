import { restoreStateFor, hasFullState } from '../utils/openSubmission';

describe('rouvrir un calcul sauvegardé', () => {
  it("garde l'état complet et y ajoute le client", () => {
    const s = restoreStateFor({ client_name: 'A', client_phone: '418', calculator_state: { vehiclePrice: '45000', selectedTerm: 84 } });
    expect(s).toMatchObject({ vehiclePrice: '45000', selectedTerm: 84, clientName: 'A', clientPhone: '418', clientEmail: '' });
  });

  it('ancien calcul : reprend le programme du même véhicule', () => {
    const prog = { brand: 'Ram', model: '1500', year: 2026, id: 'p' };
    const s = restoreStateFor({ vehicle_brand: 'Ram', vehicle_model: '1500', vehicle_year: 2026, vehicle_price: 60000, term: 96 }, [prog]);
    expect(s.selectedProgram).toBe(prog);
    expect(s).toMatchObject({ vehiclePrice: '60000', selectedTerm: 96, selectedOption: '1' });
  });

  it('ancien calcul sans programme : programme minimal avec le taux du calcul', () => {
    const s = restoreStateFor({ vehicle_brand: 'Jeep', rate: 4.99 }, []);
    expect(s.selectedProgram.option1_rates.rate_72).toBe(4.99);
    expect(hasFullState({ calculator_state: null })).toBe(false);
  });
});
