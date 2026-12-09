// Entrée avec le compte eTradeValue (8 déc. 2026).
// Ouvert directement (calcauto.etradevalue.ca), l'écran de connexion offre d'abord le
// compte eTradeValue : le même que le Bureau web et l'application. On envoie la personne
// au lien direct du calculateur d'eTradeValue ; elle s'y connecte au besoin, et eTradeValue
// rouvre CalcAuto avec un billet signé. CalcAuto ne voit jamais ce mot de passe.

const DEFAULT_ETV_APP_URL = 'https://app.etradevalue.ca';

export function etvEntryUrl(base?: string): string {
  const root = String(base || DEFAULT_ETV_APP_URL).trim().replace(/[/?#]+$/, '') || DEFAULT_ETV_APP_URL;
  return `${root}/?tab=calculateur&ouvrir=1`;
}

// Seulement dans un navigateur, en pleine page : dans le cadre d'eTradeValue ou dans
// l'application, la personne arrive déjà par eTradeValue (y retourner ouvrirait un cadre
// dans un cadre).
export function showEtvEntry(win: any): boolean {
  if (!win || !win.location) return false;
  if (win.ReactNativeWebView) return false;
  try {
    return win.self === win.top;
  } catch {
    return false;
  }
}
