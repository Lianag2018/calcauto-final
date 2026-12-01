import React, { useState } from 'react';
import { Text, TextInput, TouchableOpacity, View } from 'react-native';
import { dealProfit } from '../../utils/profit';

interface Props {
  price: string; netCost: number; discount: string; accessories: number; tradeGiven: string;
  lang: string; formatCurrency: (v: number) => string;
}

const text = { color: '#e5e7eb', fontSize: 14 } as const;
const row = { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 4 } as const;

/** Marge du deal, interne. Fermée par défaut : le client voit souvent l'écran. */
export const DealProfit: React.FC<Props> = ({ price, netCost, discount, accessories, tradeGiven, lang, formatCurrency }) => {
  const [open, setOpen] = useState(false);
  const [accessoryCost, setAccessoryCost] = useState('');
  const [tradeValue, setTradeValue] = useState('');
  const fr = lang === 'fr';
  const r = dealProfit({ price, netCost, discount, accessories, accessoryCost, tradeGiven, tradeValue });
  if (!r) return null;
  const line = (label: string, value: string) => (
    <View style={row}><Text style={text}>{label}</Text><Text style={text}>{value}</Text></View>
  );
  const input = (label: string, value: string, set: (v: string) => void, id: string) => (
    <View style={row}>
      <Text style={[text, { flex: 1 }]}>{label}</Text>
      <TextInput value={value} onChangeText={set} keyboardType="numeric" placeholder="-" placeholderTextColor="#8a93a1"
        accessibilityLabel={label} data-testid={id}
        style={{ color: '#f4f1ea', borderWidth: 1, borderColor: '#303744', borderRadius: 6, padding: 6, width: 110, textAlign: 'right' }} />
    </View>
  );
  return (
    <View style={{ marginTop: 12, padding: 12, borderWidth: 1, borderColor: open ? '#e6c65a' : '#303744', borderRadius: 10 }} data-testid="deal-profit">
      <TouchableOpacity style={row} onPress={() => setOpen(!open)} data-testid="deal-profit-toggle">
        <Text style={[text, { fontWeight: '700' }]}>{fr ? 'Marge de profit' : 'Deal profit'}</Text>
        <Text style={{ color: '#e6c65a' }}>{open ? (fr ? 'Cacher' : 'Hide') : (fr ? 'Afficher' : 'Show')}</Text>
      </TouchableOpacity>
      {open && (
        <View>
          {line(fr ? 'Prix du véhicule' : 'Vehicle price', formatCurrency(r.sale - accessories + r.discount))}
          {r.discount > 0 && line(fr ? 'Rabais concessionnaire' : 'Dealer discount', `- ${formatCurrency(r.discount)}`)}
          {line(fr ? 'Coût net (facture)' : 'Net cost (invoice)', `- ${formatCurrency(r.cost)}`)}
          {accessories > 0 && line(fr ? 'Accessoires vendus' : 'Accessories sold', formatCurrency(accessories))}
          {accessories > 0 && input(fr ? 'Coûtant des accessoires' : 'Accessory cost', accessoryCost, setAccessoryCost, 'deal-accessory-cost')}
          {(parseFloat(tradeGiven) || 0) > 0 && line(fr ? 'Échange accordé' : 'Trade allowance', formatCurrency(parseFloat(tradeGiven)))}
          {(parseFloat(tradeGiven) || 0) > 0 && input(fr ? "Valeur réelle de l'échange" : 'Actual trade value', tradeValue, setTradeValue, 'deal-trade-value')}
          <View style={[row, { borderTopWidth: 1, borderTopColor: '#303744', marginTop: 4 }]}>
            <Text style={[text, { fontWeight: '700' }]}>{fr ? 'Marge avant taxes' : 'Profit before tax'}</Text>
            <Text data-testid="deal-profit-value" style={{ color: r.profit < 0 ? '#FF6B6B' : '#6fd39b', fontSize: 22, fontWeight: '700' }}>
              {formatCurrency(r.profit)} ({r.percent.toFixed(1)} %)
            </Text>
          </View>
          <Text style={{ color: '#9aa3b1', fontSize: 12 }}>
            {fr ? 'Interne. Facture provisoire. Rabais Stellantis et frais de dossier exclus.' : 'Internal. Provisional invoice. Stellantis rebates and admin fees excluded.'}
          </Text>
        </View>
      )}
    </View>
  );
};
