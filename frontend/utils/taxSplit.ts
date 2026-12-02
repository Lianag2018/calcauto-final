// Versement de financement sans les taxes (2 déc. 2026, demande de Daniel : le montant
// annoncé en gros est toujours celui avant taxes, l'autre est inscrit dessous).
// Le versement est proportionnel au capital financé (taux et terme fixes, report de
// 90 jours compris) : sans taxes = versement × (capital − taxes) ÷ capital.
export const beforeTaxPayment = (payment: number, principal: number, taxes: number): number => {
  const pay = Number(payment) || 0;
  const cap = Number(principal) || 0;
  const tax = Math.max(0, Number(taxes) || 0);
  if (pay <= 0 || cap <= 0) return pay;
  return pay * Math.max(0, cap - tax) / cap;
};
