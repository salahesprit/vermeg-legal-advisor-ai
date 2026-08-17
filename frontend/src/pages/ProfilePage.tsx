import React, { useState } from 'react';
import {
  User,
  Check,
  Camera,
  Bell,
  Globe,
  Moon,
  Sun,
  Laptop,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';

export const ProfilePage: React.FC = () => {
  const { user, updateProfile } = useAuth();
  const { theme: currentTheme, setTheme: setGlobalTheme } = useTheme();

  const [name, setName] = useState(user?.name || 'Utilisateur Z');
  const [email, setEmail] = useState(user?.email || 'utilisateur@vermeg.com');
  const [theme, setTheme] = useState<'dark' | 'light' | 'system'>(currentTheme || user?.preferences?.theme || 'dark');
  const [language, setLanguage] = useState<'fr' | 'ar' | 'en'>(user?.preferences?.language || 'fr');
  const [emailNotifications, setEmailNotifications] = useState(user?.preferences?.emailNotifications ?? true);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    setErrorMessage(null);
    try {
      const ok = await updateProfile({
        name,
        preferences: {
          theme,
          language,
          emailNotifications,
          defaultUseLlm: user?.preferences?.defaultUseLlm ?? true,
        },
      });
      if (ok) {
        setSavedSuccess(true);
        setTimeout(() => setSavedSuccess(false), 3000);
      } else {
        setErrorMessage("Erreur lors de l'enregistrement des modifications.");
      }
    } catch (err: any) {
      setErrorMessage(err?.response?.data?.detail || "Erreur lors de l'enregistrement des modifications.");
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <div className="w-full max-w-4xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-6 animate-fade-in">
      {/* Header */}
      <div className="pb-4 border-b border-slate-800/80">
        <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
          Mon profil & Préférences
        </h2>
        <p className="text-xs sm:text-sm text-slate-400 mt-1">
          Gérez vos informations personnelles et vos paramètres de consultation.
        </p>
      </div>

      {savedSuccess && (
        <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs flex items-center gap-2 animate-fade-in">
          <Check className="w-4 h-4 text-emerald-400" />
          <span>Vos modifications ont été enregistrées avec succès dans la base de données !</span>
        </div>
      )}

      {errorMessage && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-center gap-2 animate-fade-in">
          <span>{errorMessage}</span>
        </div>
      )}

      <form onSubmit={handleSave} className="grid grid-cols-1 md:grid-cols-12 gap-6 items-start">
        {/* Left Column: Personal info */}
        <div className="md:col-span-6 p-6 rounded-2xl glass-panel border border-slate-800 space-y-5">
          <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
            <User className="w-4 h-4 text-emerald-400" />
            Informations personnelles
          </h3>

          {/* Avatar Section */}
          <div className="flex items-center gap-4 pt-2">
            <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-emerald-500 to-teal-700 flex items-center justify-center text-xl font-bold text-white shadow-glow-emerald">
              {name.slice(0, 2).toUpperCase()}
            </div>
            <div>
              <button
                type="button"
                onClick={() => alert('Option de téléversement photo activée.')}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-300 hover:text-white transition-colors cursor-pointer"
              >
                <Camera className="w-3.5 h-3.5 text-emerald-400" />
                <span>Modifier la photo</span>
              </button>
              <p className="text-[10px] text-slate-500 mt-1">JPG, PNG ou WebP max 2 Mo</p>
            </div>
          </div>

          <div className="space-y-3 pt-2">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Nom complet
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                className="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Adresse email
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
              />
            </div>

            <div className="grid grid-cols-2 gap-3 pt-1 text-xs">
              <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                <span className="text-slate-500 block text-[10px]">Rôle d'accès :</span>
                <span className="font-semibold text-emerald-400 uppercase text-[11px]">
                  {user?.role || 'Utilisateur'}
                </span>
              </div>
              <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                <span className="text-slate-500 block text-[10px]">Membre depuis :</span>
                <span className="font-semibold text-slate-300 text-[11px]">
                  {user?.created_at ? new Date(user.created_at).toLocaleDateString('fr-FR') : '12/05/2024'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Right Column: Preferences */}
        <div className="md:col-span-6 p-6 rounded-2xl glass-panel border border-slate-800 space-y-5">
          <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
            <Globe className="w-4 h-4 text-emerald-400" />
            Paramètres & Consultation
          </h3>

          {/* Theme Selector */}
          <div className="space-y-2">
            <label className="text-xs font-semibold text-slate-300 block">Thème visuel</label>
            <div className="grid grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => {
                  setTheme('dark');
                  setGlobalTheme('dark');
                }}
                className={`flex items-center justify-center gap-2 p-2.5 rounded-xl border text-xs font-medium transition-all cursor-pointer ${
                  theme === 'dark'
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 shadow-sm'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <Moon className="w-3.5 h-3.5" />
                <span>Sombre</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setTheme('light');
                  setGlobalTheme('light');
                }}
                className={`flex items-center justify-center gap-2 p-2.5 rounded-xl border text-xs font-medium transition-all cursor-pointer ${
                  theme === 'light'
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 shadow-sm'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <Sun className="w-3.5 h-3.5" />
                <span>Clair</span>
              </button>
              <button
                type="button"
                onClick={() => {
                  setTheme('system');
                  setGlobalTheme('system');
                }}
                className={`flex items-center justify-center gap-2 p-2.5 rounded-xl border text-xs font-medium transition-all cursor-pointer ${
                  theme === 'system'
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 shadow-sm'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <Laptop className="w-3.5 h-3.5" />
                <span>Système</span>
              </button>
            </div>
          </div>

          {/* Language Selector */}
          <div className="space-y-1.5">
            <label className="text-xs font-semibold text-slate-300 block">Langue de l'interface</label>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value as any)}
              className="w-full px-3.5 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs sm:text-sm text-slate-100 focus:outline-none focus:border-emerald-500 cursor-pointer"
            >
              <option value="fr">Français (officiel)</option>
              <option value="ar">العربية (Arabe)</option>
              <option value="en">English (Anglais)</option>
            </select>
          </div>

          {/* Email Notification Toggle */}
          <div className="pt-2 border-t border-slate-800">
            <label className="flex items-center justify-between cursor-pointer">
              <div className="flex items-center gap-2.5">
                <Bell className="w-4 h-4 text-emerald-400" />
                <div>
                  <span className="text-xs font-semibold text-slate-200 block">
                    Notifications par email
                  </span>
                  <span className="text-[10px] text-slate-500">
                    Recevoir les mises à jour des nouveaux textes de loi
                  </span>
                </div>
              </div>
              <input
                type="checkbox"
                checked={emailNotifications}
                onChange={(e) => setEmailNotifications(e.target.checked)}
                className="w-4 h-4 rounded bg-slate-800 border-slate-700 text-emerald-500 focus:ring-0 cursor-pointer"
              />
            </label>
          </div>

          {/* Submit Button */}
          <div className="pt-4">
            <button
              type="submit"
              disabled={isSaving}
              className="w-full py-2.5 px-4 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 hover:from-emerald-400 hover:to-teal-500 disabled:opacity-50 text-slate-950 font-bold text-xs sm:text-sm shadow-md hover:shadow-glow-emerald transition-all cursor-pointer"
            >
              {isSaving ? 'Enregistrement dans SQLite...' : 'Enregistrer les modifications'}
            </button>
          </div>
        </div>
      </form>
    </div>
  );
};
