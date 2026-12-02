import { byRecentActivity } from '../utils/clientOrder';

const client = (name: string, date: string | null, quotes: number, evaluation?: string) =>
  ({ name, submissions: Array(quotes).fill({}), last_submission_date: date, dossier: evaluation === undefined ? null : { createdAt: evaluation } });

describe('liste unique des clients du CRM', () => {
  it('soumissions et évaluations ensemble, la plus récente en haut, puis les simples contacts', () => {
    const list = byRecentActivity([
      client('Alice Contact', '2026-12-02T20:00:00', 0),
      client('Zoé Ancienne', '2026-11-01T10:00:00', 1),
      client('Steve Évalué', '2026-11-25T09:00:00', 0, '2026-11-25T15:00:00'),
      client('Karine Nouvelle', '2026-12-02T14:37:00', 2),
      client('Bob Contact', null, 0),
    ]);
    expect(list.map((c) => c.name)).toEqual(['Karine Nouvelle', 'Steve Évalué', 'Zoé Ancienne', 'Alice Contact', 'Bob Contact']);
  });

  it('évaluation et soumission pour le même client : la plus récente des deux compte', () => {
    const list = byRecentActivity([
      client('Vieille éval, calcul neuf', '2026-12-02T10:00:00', 1, '2026-10-01T10:00:00'),
      client('Éval de novembre', null, 0, '2026-11-20T10:00:00'),
    ]);
    expect(list.map((c) => c.name)).toEqual(['Vieille éval, calcul neuf', 'Éval de novembre']);
  });

  it('une date illisible ou un nom vide ne fait rien planter', () => {
    const list = byRecentActivity([client('', 'pas une date', 1), client('Marc', '2026-12-01T00:00:00', 1), client('Sans date', null, 0, ''), client('', null, 0)]);
    expect(list.map((c) => c.name)).toEqual(['Marc', '', 'Sans date', '']);
  });

  it('ne modifie pas la liste reçue', () => {
    const given = [client('B', null, 0), client('A', null, 0)];
    byRecentActivity(given);
    expect(given.map((c) => c.name)).toEqual(['B', 'A']);
  });
});
