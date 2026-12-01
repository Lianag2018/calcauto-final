// Véhicule échangé, tel que l'évaluation eTradeValue le décrit. Fichier sans dépendance.

export type TradeInfo = {
  client: string;
  year?: string;
  make?: string;
  model?: string;
  trim?: string;
  vin?: string;
  color?: string;
  km?: number | null;
};

const same = (a: string, b: string) =>
  (a || '').trim().toLocaleLowerCase('fr') === (b || '').trim().toLocaleLowerCase('fr');

export const tradeFromDossier = (client: string, trade: any): TradeInfo | null => {
  if (!trade || !(trade.make || trade.model || trade.vin)) return null;
  const { year, make, model, trim, vin, color, km } = trade;
  return { client, year, make, model, trim, vin, color, km };
};

/** L'échange d'un client ne part jamais dans la soumission d'un autre. */
export const tradeForClient = (trade: TradeInfo | null, clientName: string): TradeInfo | null =>
  trade && same(trade.client, clientName) ? trade : null;

export const tradeName = (trade: TradeInfo | null): string =>
  trade ? [trade.year, trade.make, trade.model, trade.trim].filter(Boolean).join(' ') : '';

/** Détails à afficher, dans l'ordre : véhicule, numéro de série, couleur, kilométrage. */
export const tradeFacts = (trade: TradeInfo | null, lang = 'fr'): { label: string; value: string }[] => {
  if (!trade) return [];
  const fr = lang !== 'en';
  const km = Number(trade.km) > 0 ? `${Math.round(Number(trade.km)).toLocaleString('fr-CA')} km` : '';
  return [
    { label: fr ? 'Véhicule échangé' : 'Trade-in vehicle', value: tradeName(trade) },
    { label: fr ? 'Numéro de série' : 'Serial number', value: trade.vin || '' },
    { label: fr ? 'Couleur' : 'Colour', value: trade.color || '' },
    { label: fr ? 'Kilométrage' : 'Mileage', value: km },
  ].filter((f) => f.value);
};

/** Lignes du texto. Rien sans valeur d'échange ni solde dû. */
export const tradeSmsLines = (trade: TradeInfo | null, value: number, owed: number, lang = 'fr'): string[] => {
  if (!(value > 0) && !(owed > 0)) return [];
  const fr = lang !== 'en';
  const cad = (n: number) => `${Math.round(n).toLocaleString('fr-CA')} $`;
  const details = [trade?.color, Number(trade?.km) > 0 ? `${Math.round(Number(trade!.km)).toLocaleString('fr-CA')} km` : '']
    .filter(Boolean).join(', ');
  return [
    fr ? 'Votre échange' : 'Your trade-in',
    tradeName(trade),
    details,
    trade?.vin ? `${fr ? 'Série' : 'Serial'} : ${trade.vin}` : '',
    value > 0 ? `${fr ? 'Valeur accordée' : 'Value'} : ${cad(value)}` : '',
    owed > 0 ? `${fr ? 'Solde dû' : 'Balance owing'} : ${cad(owed)}` : '',
  ].filter(Boolean);
};
