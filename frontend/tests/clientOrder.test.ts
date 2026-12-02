import { byRecentSubmission } from '../utils/clientOrder';

const client = (name: string, date: string | null, quotes: number) =>
  ({ name, submissions: Array(quotes).fill({}), last_submission_date: date });

describe('ordre de la liste des clients du CRM', () => {
  it('la soumission la plus récente sort en haut, avant les simples contacts', () => {
    const list = byRecentSubmission([
      client('Alice Contact', '2026-12-02T20:00:00', 0),
      client('Zoé Ancienne', '2026-11-01T10:00:00', 1),
      client('Karine Nouvelle', '2026-12-02T14:37:00', 2),
      client('Bob Contact', null, 0),
    ]);
    expect(list.map((c) => c.name)).toEqual(['Karine Nouvelle', 'Zoé Ancienne', 'Alice Contact', 'Bob Contact']);
  });

  it('une date illisible ou un nom vide ne fait rien planter', () => {
    const list = byRecentSubmission([client('', 'pas une date', 1), client('Marc', '2026-12-01T00:00:00', 1), client('', null, 0)]);
    expect(list.map((c) => c.name)).toEqual(['Marc', '', '']);
  });

  it('ne modifie pas la liste reçue', () => {
    const given = [client('B', null, 0), client('A', null, 0)];
    byRecentSubmission(given);
    expect(given.map((c) => c.name)).toEqual(['B', 'A']);
  });
});
