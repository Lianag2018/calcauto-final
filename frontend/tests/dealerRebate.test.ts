import { siteDealerRebate, rebateForRate } from '../utils/dealerRebate';

test('le rabais de la concession affiché sur le site remplit la case', () => {
  expect(siteDealerRebate({ type: 'neuf', rabais_concession: 4552.99 })).toBe('4552.99');
});

test('sans rabais, ou véhicule usagé : la case reste vide', () => {
  expect(siteDealerRebate({ type: 'neuf', rabais_concession: 0 })).toBe('');
  expect(siteDealerRebate({ type: 'neuf' })).toBe('');
  expect(siteDealerRebate({ type: 'occasion', rabais_concession: 900 })).toBe('');
  expect(siteDealerRebate(null)).toBe('');
});

test('le rabais de la concession ne va jamais avec le taux réduit', () => {
  expect(rebateForRate('standard', '4552.99')).toBe(4552.99);
  expect(rebateForRate('alternative', '4552.99')).toBe(0);
  expect(rebateForRate('standard', '')).toBe(0);
});
