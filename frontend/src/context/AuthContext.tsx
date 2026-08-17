import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { apiService, TOKEN_STORAGE_KEY } from '../services/api';
import type { UserProfile, UserPreferences, OAuthLoginPayload } from '../services/api';

export type { UserProfile, UserPreferences };

interface AuthContextType {
  user: UserProfile | null;
  isAdmin: boolean;
  isJuriste: boolean;
  isAuthenticated: boolean;
  isLoading: boolean;
  loginUser: (email: string, password: string) => Promise<boolean>;
  registerUser: (name: string, email: string, password: string) => Promise<boolean>;
  loginWithOAuth: (provider: 'google' | 'microsoft', payload: OAuthLoginPayload) => Promise<boolean>;
  loginAdmin: (password: string, email?: string) => Promise<boolean>;
  logout: () => void;
  updateProfile: (updated: { name?: string; avatar_url?: string; preferences?: Partial<UserPreferences> }) => Promise<boolean>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  // Synchronisation initiale avec le Backend SQLite via /api/auth/me
  const refreshUser = useCallback(async () => {
    const token = localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!token) {
      setUser(null);
      setIsLoading(false);
      return;
    }

    try {
      const me = await apiService.getMe();
      setUser(me);
    } catch (err) {
      console.warn('Session invalide ou expirée, déconnexion:', err);
      localStorage.removeItem(TOKEN_STORAGE_KEY);
      setUser(null);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  // Connexion utilisateur standard (Sign In)
  const loginUser = async (email: string, password: string): Promise<boolean> => {
    try {
      const res = await apiService.login({ email, password });
      setUser(res.user);
      return true;
    } catch (err) {
      console.error('Erreur login:', err);
      throw err;
    }
  };

  // Inscription utilisateur standard (Sign Up)
  const registerUser = async (name: string, email: string, password: string): Promise<boolean> => {
    try {
      const res = await apiService.register({ name, email, password });
      setUser(res.user);
      return true;
    } catch (err) {
      console.error('Erreur register:', err);
      throw err;
    }
  };

  // Connexion via OAuth 2.0 (Google ou Microsoft)
  const loginWithOAuth = async (provider: 'google' | 'microsoft', payload: OAuthLoginPayload): Promise<boolean> => {
    try {
      const res = await apiService.loginOAuth(provider, payload);
      setUser(res.user);
      return true;
    } catch (err) {
      console.error(`Erreur login OAuth ${provider}:`, err);
      throw err;
    }
  };

  // Connexion administrateur
  const loginAdmin = async (password: string, email?: string): Promise<boolean> => {
    try {
      const adminEmail = email?.trim() || 'admin@vermeg.com';
      const res = await apiService.login({ email: adminEmail, password });
      if (res.user.role !== 'admin') {
        throw new Error("Ce compte ne dispose pas des privilèges d'administrateur.");
      }
      setUser(res.user);
      return true;
    } catch (err) {
      console.error('Erreur login admin:', err);
      throw err;
    }
  };

  // Déconnexion
  const logout = () => {
    apiService.logout().catch(() => {});
    setUser(null);
  };

  // Mise à jour du profil et des préférences dans SQLite
  const updateProfile = async (updated: {
    name?: string;
    avatar_url?: string;
    preferences?: Partial<UserPreferences>;
  }): Promise<boolean> => {
    try {
      const updatedUser = await apiService.updateProfile(updated);
      setUser(updatedUser);
      return true;
    } catch (err) {
      console.error('Erreur mise à jour profil:', err);
      return false;
    }
  };

  const isAdmin = user?.role === 'admin';
  const isJuriste = user?.role === 'juriste' || user?.role === 'admin';

  return (
    <AuthContext.Provider
      value={{
        user,
        isAdmin,
        isJuriste,
        isAuthenticated: Boolean(user),
        isLoading,
        loginUser,
        registerUser,
        loginWithOAuth,
        loginAdmin,
        logout,
        updateProfile,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
