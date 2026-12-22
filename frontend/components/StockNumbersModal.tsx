// Liste des véhicules DealerConnect sans numéro de stock : l'administrateur ou le directeur
// tape le numéro une fois, la fiche le prend partout (22 déc. 2026).
import React, { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, Modal, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import axios from 'axios';
import { API_URL } from '../utils/api';
import { cleanStock, Lang, rowDetails, rowTitle, StockNumberRow, stockText } from '../utils/stockNumbers';

interface Props {
  visible: boolean;
  lang: Lang;
  getToken: () => Promise<string | null>;
  onClose: (changed: boolean) => void;
}

export default function StockNumbersModal({ visible, lang, getToken, onClose }: Props) {
  const t = stockText(lang);
  const [rows, setRows] = useState<StockNumberRow[]>([]);
  const [toFill, setToFill] = useState(0);
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [changed, setChanged] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const token = await getToken();
      const { data } = await axios.get(`${API_URL}/api/inventory/shared/stock-numbers`, { headers: { Authorization: `Bearer ${token}` } });
      setRows(data.vehicles || []);
      setToFill(data.to_fill || 0);
      setTyped(Object.fromEntries((data.vehicles || []).map((r: StockNumberRow) => [r.vin, r.stock_no || ''])));
    } catch (e: any) {
      setError(e?.response?.data?.detail || t.error);
    } finally {
      setLoading(false);
    }
  }, [getToken, t.error]);

  useEffect(() => { if (visible) { setStatus({}); setChanged(false); load(); } }, [visible, load]);

  const save = async (row: StockNumberRow, value: string) => {
    const stock = value.trim() ? cleanStock(value) : '';
    if (stock === null) { setStatus((s) => ({ ...s, [row.vin]: t.invalid })); return; }
    setStatus((s) => ({ ...s, [row.vin]: '…' }));
    try {
      const token = await getToken();
      await axios.put(`${API_URL}/api/inventory/shared/stock-numbers`, { vin: row.vin, stock_no: stock }, { headers: { Authorization: `Bearer ${token}` } });
      setStatus((s) => ({ ...s, [row.vin]: t.saved }));
      setChanged(true);
      await load();
    } catch (e: any) {
      setStatus((s) => ({ ...s, [row.vin]: e?.response?.data?.detail || t.error }));
    }
  };

  return (
    <Modal visible={visible} animationType="slide" transparent onRequestClose={() => onClose(changed)}>
      <View style={styles.overlay}>
        <View style={styles.content}>
          <View style={styles.header}>
            <Text style={styles.title}>{t.title}</Text>
            <TouchableOpacity onPress={() => onClose(changed)} testID="stock-numbers-close">
              <Ionicons name="close" size={26} color="#f4f1ea" />
            </TouchableOpacity>
          </View>
          <ScrollView style={{ padding: 16 }}>
            <Text style={styles.intro}>{t.intro}</Text>
            {!loading && rows.length > 0 && <Text style={styles.count}>{t.toFill(toFill)}</Text>}
            {loading && <ActivityIndicator color="#e6c65a" style={{ marginVertical: 20 }} />}
            {!!error && <Text style={styles.error}>{error}</Text>}
            {!loading && !error && rows.length === 0 && <Text style={styles.intro}>{t.empty}</Text>}
            {rows.map((row) => (
              <View key={row.vin} style={[styles.row, row.assigned && styles.rowDone]} testID={`stock-row-${row.vin}`}>
                <Text style={styles.rowTitle}>{rowTitle(row)}</Text>
                <Text style={styles.rowDetails}>{rowDetails(row, lang)}</Text>
                {!!row.ordered_for && <Text style={styles.ordered}>{t.orderedFor} {row.ordered_for}</Text>}
                <View style={styles.inputLine}>
                  <TextInput
                    style={styles.input}
                    value={typed[row.vin] ?? ''}
                    onChangeText={(v) => setTyped((s) => ({ ...s, [row.vin]: v }))}
                    placeholder={t.placeholder}
                    placeholderTextColor="#8a93a1"
                    autoCapitalize="characters"
                    onSubmitEditing={() => save(row, typed[row.vin] || '')}
                  />
                  <TouchableOpacity style={styles.saveBtn} onPress={() => save(row, typed[row.vin] || '')}>
                    <Text style={styles.saveText}>{t.save}</Text>
                  </TouchableOpacity>
                  {row.assigned && (
                    <TouchableOpacity style={styles.clearBtn} onPress={() => save(row, '')}>
                      <Text style={styles.clearText}>{t.clear}</Text>
                    </TouchableOpacity>
                  )}
                </View>
                {!!status[row.vin] && <Text style={status[row.vin] === t.saved ? styles.ok : styles.error}>{status[row.vin]}</Text>}
              </View>
            ))}
            <View style={{ height: 40 }} />
          </ScrollView>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  overlay: { flex: 1, backgroundColor: 'rgba(0,0,0,0.8)', justifyContent: 'flex-end' },
  content: { backgroundColor: '#07090e', borderTopLeftRadius: 20, borderTopRightRadius: 20, maxHeight: '90%' },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 16, borderBottomWidth: 1, borderBottomColor: '#303744' },
  title: { fontSize: 20, fontWeight: 'bold', color: '#f4f1ea' },
  intro: { color: '#9aa3b1', fontSize: 13, marginBottom: 10 },
  count: { color: '#e6c65a', fontSize: 14, fontWeight: '600', marginBottom: 10 },
  row: { backgroundColor: '#111722', borderRadius: 10, padding: 12, marginBottom: 10 },
  rowDone: { borderLeftWidth: 3, borderLeftColor: '#4CAF50' },
  rowTitle: { color: '#f4f1ea', fontSize: 15, fontWeight: '600' },
  rowDetails: { color: '#9aa3b1', fontSize: 12, marginTop: 2 },
  ordered: { color: '#FFB347', fontSize: 12, marginTop: 2 },
  inputLine: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 8 },
  input: { flex: 1, backgroundColor: '#07090e', borderRadius: 8, paddingHorizontal: 10, height: 40, color: '#f4f1ea', fontSize: 15 },
  saveBtn: { backgroundColor: '#e6c65a', borderRadius: 8, paddingHorizontal: 12, height: 40, justifyContent: 'center' },
  saveText: { color: '#07090e', fontWeight: '700' },
  clearBtn: { borderColor: '#9aa3b1', borderWidth: 1, borderRadius: 8, paddingHorizontal: 10, height: 40, justifyContent: 'center' },
  clearText: { color: '#9aa3b1' },
  ok: { color: '#4CAF50', fontSize: 12, marginTop: 4 },
  error: { color: '#FF6B6B', fontSize: 12, marginTop: 4 },
});
