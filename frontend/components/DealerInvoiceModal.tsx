import React, { useEffect, useState } from 'react';
import { ActivityIndicator, Modal, Platform, ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import axios from 'axios';
import { API_URL } from '../utils/api';

const money = (n: number) =>
  new Intl.NumberFormat('fr-CA', { style: 'currency', currency: 'CAD', minimumFractionDigits: 0 }).format(n || 0);

// Facture DealerConnect d'un véhicule : coûtant et détail. Le serveur la refuse à un conseiller.
export default function DealerInvoiceModal({ vin, stock, getToken, onClose }:
  { vin: string; stock: string; getToken: () => Promise<string | null>; onClose: () => void }) {
  const [invoice, setInvoice] = useState<any>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const token = await getToken();
        const res = await axios.get(`${API_URL}/api/dealer-invoices/${vin}`, { headers: { Authorization: `Bearer ${token}` } });
        if (alive) setInvoice(res.data);
      } catch (e: any) {
        if (alive) setError(e.response?.data?.detail || 'Facture indisponible');
      }
    })();
    return () => { alive = false; };
  }, [vin]);

  const downloadPdf = async () => {
    try {
      const token = await getToken();
      const res = await axios.get(`${API_URL}/api/dealer-invoices/${vin}/pdf`, {
        headers: { Authorization: `Bearer ${token}` }, responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = `facture-${stock}.pdf`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch {
      setError('Le PDF ne s\'ouvre pas');
    }
  };

  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose}>
      <View style={s.overlay}>
        <View style={s.box}>
          <Text style={s.title}>Facture · #{stock}</Text>
          {!invoice && !error && <ActivityIndicator color="#e6c65a" />}
          {!!error && <Text style={s.error}>{error}</Text>}
          {invoice && (
            <ScrollView style={s.scroll}>
              <Text style={s.text}>{invoice.year} {invoice.vehicle}</Text>
              <Text style={s.muted}>NIV {invoice.vin} · Code {invoice.model_code} {invoice.package}</Text>
              <Text style={s.muted}>{invoice.paint} {invoice.paint_name} · {invoice.interior} {invoice.interior_name}</Text>
              <View style={s.row}>
                <Text style={[s.desc, s.muted]}>Description</Text>
                <Text style={[s.amount, s.muted]}>PDSF</Text>
                <Text style={[s.amount, s.muted]}>Coûtant</Text>
              </View>
              {(invoice.lines || []).map((l: any, i: number) => (
                <View key={i} style={s.row}>
                  <Text style={[s.desc, s.text]}>{l.code} {l.description || (l.section === 'transport' ? 'Transport' : '')}</Text>
                  <Text style={[s.amount, s.text]}>{money(l.msrp)}</Text>
                  <Text style={[s.amount, s.text]}>{money(l.cost)}</Text>
                </View>
              ))}
              <View style={s.row}>
                <Text style={[s.desc, s.total]}>Total</Text>
                <Text style={[s.amount, s.total]}>{money(invoice.msrp)}</Text>
                <Text style={[s.amount, s.total]}>{money(invoice.cost)}</Text>
              </View>
              <Text style={s.muted}>
                Confirmation de commande imprimée le {invoice.printed_at}. Prix provisoires selon DealerConnect : la facture finale fait foi.
              </Text>
            </ScrollView>
          )}
          <View style={s.buttons}>
            {invoice && Platform.OS === 'web' && (
              <TouchableOpacity style={s.button} onPress={downloadPdf} testID="invoice-pdf">
                <Text style={s.buttonText}>PDF</Text>
              </TouchableOpacity>
            )}
            <TouchableOpacity style={s.button} onPress={onClose} testID="invoice-close">
              <Text style={s.buttonText}>Fermer</Text>
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  overlay: { flex: 1, backgroundColor: 'rgba(0,0,0,0.75)', justifyContent: 'center', padding: 16 },
  box: { backgroundColor: '#12161e', borderRadius: 14, padding: 16, maxHeight: '90%' as any, width: '100%', maxWidth: 640, alignSelf: 'center' },
  scroll: { flexGrow: 0, flexShrink: 1 },
  title: { color: '#e6c65a', fontSize: 18, fontWeight: '700', marginBottom: 8 },
  text: { color: '#f4f1ea', fontSize: 13 },
  muted: { color: '#9aa3b1', fontSize: 12, marginVertical: 2 },
  total: { color: '#e6c65a', fontSize: 14, fontWeight: '700' },
  error: { color: '#FF6B6B', marginVertical: 8 },
  row: { flexDirection: 'row', borderBottomWidth: 1, borderBottomColor: '#303744', paddingVertical: 5 },
  desc: { flex: 1, paddingRight: 8 },
  amount: { width: 84, textAlign: 'right' },
  buttons: { flexDirection: 'row', justifyContent: 'flex-end', gap: 10, marginTop: 12 },
  button: { backgroundColor: '#e6c65a', borderRadius: 8, paddingHorizontal: 16, paddingVertical: 10 },
  buttonText: { color: '#07090e', fontWeight: '700' },
});
