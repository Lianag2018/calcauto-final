import React, { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import axios from 'axios';
import { Platform } from 'react-native';
import { API_URL } from '../utils/api';
import { rememberEvalId } from '../utils/etvDossier';
import { RESTORE_KEY, hasFullState, restoreStateFor } from '../utils/openSubmission';

interface User {
  id: string;
  email: string;
  name: string;
  is_admin?: boolean;
  can_import?: boolean;
  // Compte ouvert à partir d'eTradeValue : concession et identité du conseiller
  dealer_slug?: string;
  etv_username?: string;
  etv_role?: string;
  etv_name?: string;
  etv_phone?: string;
}

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  isAdmin: boolean;
  login: (email: string, password: string) => Promise<{ success: boolean; error?: string }>;
  register: (name: string, email: string, password: string) => Promise<{ success: boolean; error?: string }>;
  /** Relie l'entrée eTradeValue au compte CalcAuto existant (mot de passe tapé par la personne). */
  linkEtvAccount: (email: string, password: string) => Promise<{ success: boolean; error?: string }>;
  logout: () => Promise<void>;
  getToken: () => Promise<string | null>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

// Storage helper for web compatibility
const storage = {
  async getItem(key: string): Promise<string | null> {
    if (Platform.OS === 'web') {
      return localStorage.getItem(key);
    }
    return AsyncStorage.getItem(key);
  },
  async setItem(key: string, value: string): Promise<void> {
    if (Platform.OS === 'web') {
      localStorage.setItem(key, value);
      return;
    }
    return AsyncStorage.setItem(key, value);
  },
  async removeItem(key: string): Promise<void> {
    if (Platform.OS === 'web') {
      localStorage.removeItem(key);
      return;
    }
    return AsyncStorage.removeItem(key);
  }
};

// Clé propre à cet onglet du navigateur, jointe au billet d'eTradeValue.
const etvBrowserKey = (): string => {
  try {
    const existing = window.sessionStorage.getItem('calcauto_etv_client');
    if (existing) return existing;
    const bytes = new Uint8Array(24);
    window.crypto.getRandomValues(bytes);
    const key = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
    window.sessionStorage.setItem('calcauto_etv_client', key);
    return key;
  } catch {
    return '';
  }
};

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    checkAuth();
  }, []);

  // Lien « Calcul » d'une carte Relance (7 déc. 2026) : on charge ce calcul et on le
  // dépose pour que le calculateur l'ouvre prérempli. Un calcul refusé (autre conseiller
  // sans droit, autre concession) laisse simplement le calculateur vide.
  const prepareSubmission = async (submissionId: string, token: string) => {
    try {
      const headers = { Authorization: `Bearer ${token}` };
      const { data: sub } = await axios.get(`${API_URL}/api/submissions/${encodeURIComponent(submissionId)}/open`, { headers, timeout: 30000 });
      let programs: any[] = [];
      if (!hasFullState(sub)) {
        try { programs = (await axios.get(`${API_URL}/api/programs`, { headers, timeout: 30000 })).data || []; } catch {}
      }
      await AsyncStorage.setItem(RESTORE_KEY, JSON.stringify(restoreStateFor(sub, programs)));
    } catch {
      console.log('Calcul du lien introuvable');
    }
  };

  // Arrivée à partir d'eTradeValue : l'adresse porte, après le « # », un billet
  // signé (et parfois le numéro de l'évaluation). On l'échange contre une
  // session au nom du conseiller, puis on efface le billet de l'adresse.
  const loginWithEtvTicket = async (): Promise<boolean> => {
    if (Platform.OS !== 'web' || typeof window === 'undefined' || !window.location?.hash) return false;
    const fragment = new URLSearchParams(window.location.hash.replace(/^#/, ''));
    const ticket = fragment.get('etv');
    if (!ticket) return false;
    const evalId = fragment.get('eval');
    const submissionId = fragment.get('soumission');
    // Le billet ne sert qu'une fois : on l'efface de l'adresse, maintenant et après
    // que la navigation de l'application a fini de s'installer (elle peut la réécrire).
    const clearFragment = () => {
      try {
        if (window.location.hash.includes('etv=')) {
          window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
        }
      } catch {}
    };
    // Tant que le serveur n'a pas répondu, le billet reste dans l'adresse : si la
    // page est rechargée pendant son réveil, le même navigateur le représente
    // (avec sa clé) et retrouve la même session au lieu de retomber sur l'ancienne.
    const clearSoon = () => {
      clearFragment();
      setTimeout(clearFragment, 1500);
      setTimeout(clearFragment, 5000);
    };
    try {
      const response = await axios.post(`${API_URL}/api/auth/etv-login`, { ticket, client: etvBrowserKey() }, { timeout: 110000 });
      clearSoon();
      if (!response.data?.success) return false;
      await storage.setItem('auth_token', response.data.token);
      await storage.setItem('user_data', JSON.stringify(response.data.user));
      if (submissionId) await prepareSubmission(submissionId, response.data.token);
      setUser(response.data.user);
      if (evalId) await rememberEvalId(evalId);
      return true;
    } catch (err) {
      clearSoon();
      console.log('Connexion par eTradeValue refusée');
      return false;
    }
  };

  const checkAuth = async () => {
    try {
      if (await loginWithEtvTicket()) return;
      const token = await storage.getItem('auth_token');
      const userData = await storage.getItem('user_data');

      if (token && userData) {
        // Verify token is still valid by making a test request
        try {
          await axios.get(`${API_URL}/api/contacts`, {
            headers: { Authorization: `Bearer ${token}` }
          });
          // Token is valid
          setUser(JSON.parse(userData));
        } catch (err: any) {
          // 27 nov. 2026 : plus d'entrée démo automatique. Une session refusée (401 ou 403)
          // ramène à l'écran de connexion ; une panne de réseau garde la session.
          const status = err?.response?.status;
          if (status === 401 || status === 403) {
            await storage.removeItem('auth_token');
            await storage.removeItem('user_data');
          } else {
            setUser(JSON.parse(userData));
          }
        }
      }
    } catch (error) {
      console.error('Error checking auth:', error);
    } finally {
      setIsLoading(false);
    }
  };

  const login = async (email: string, password: string): Promise<{ success: boolean; error?: string }> => {
    try {
      const response = await axios.post(`${API_URL}/api/auth/login`, {
        email: email.toLowerCase().trim(),
        password,
      });

      if (response.data.success) {
        await storage.setItem('auth_token', response.data.token);
        await storage.setItem('user_data', JSON.stringify(response.data.user));
        setUser(response.data.user);
        return { success: true };
      } else {
        return { success: false, error: response.data.error || 'Erreur de connexion' };
      }
    } catch (error: any) {
      console.error('Login error:', error);
      if (error.code === 'ERR_NETWORK' || !error.response) {
        return { success: false, error: 'Impossible de joindre le serveur. Vérifiez votre connexion.' };
      }
      const message = error.response?.data?.detail || error.response?.data?.error || 'Email ou mot de passe incorrect';
      return { success: false, error: message };
    }
  };

  const register = async (name: string, email: string, password: string): Promise<{ success: boolean; error?: string }> => {
    try {
      const response = await axios.post(`${API_URL}/api/auth/register`, {
        name: name.trim(),
        email: email.toLowerCase().trim(),
        password,
      });

      if (response.data.success) {
        await storage.setItem('auth_token', response.data.token);
        await storage.setItem('user_data', JSON.stringify(response.data.user));
        setUser(response.data.user);
        return { success: true };
      } else {
        return { success: false, error: response.data.error || 'Erreur d\'inscription' };
      }
    } catch (error: any) {
      console.error('Register error:', error);
      const message = error.response?.data?.detail || error.response?.data?.error || 'Erreur d\'inscription';
      return { success: false, error: message };
    }
  };

  const logout = async () => {
    try {
      await storage.removeItem('auth_token');
      await storage.removeItem('user_data');
      setUser(null);
    } catch (error) {
      console.error('Logout error:', error);
    }
  };

  const getToken = async (): Promise<string | null> => {
    return await storage.getItem('auth_token');
  };

  const linkEtvAccount = async (email: string, password: string): Promise<{ success: boolean; error?: string }> => {
    try {
      const token = await storage.getItem('auth_token');
      const response = await axios.post(`${API_URL}/api/etv/link-account`,
        { email: email.toLowerCase().trim(), password },
        { headers: { Authorization: `Bearer ${token}` } });
      if (!response.data?.success) return { success: false, error: 'Le lien a échoué.' };
      await storage.setItem('auth_token', response.data.token);
      await storage.setItem('user_data', JSON.stringify(response.data.user));
      setUser(response.data.user);
      return { success: true };
    } catch (error: any) {
      if (error.code === 'ERR_NETWORK' || !error.response) {
        return { success: false, error: 'Impossible de joindre le serveur. Réessayez.' };
      }
      return { success: false, error: error.response?.data?.detail || 'Courriel ou mot de passe incorrect' };
    }
  };

  return (
    <AuthContext.Provider value={{
      user,
      isLoading,
      isAuthenticated: !!user,
      isAdmin: user?.is_admin || false,
      login,
      register,
      linkEtvAccount,
      logout,
      getToken,
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
