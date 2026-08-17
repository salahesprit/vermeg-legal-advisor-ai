import React, { useState } from 'react';
import { Lock, Mail, User, Eye, EyeOff, ArrowRight, ShieldCheck, CheckCircle2, Loader2 } from 'lucide-react';
import { useRouter } from '../context/RouterContext';
import { useAuth } from '../context/AuthContext';
import { VermegLogo } from '../components/VermegLogo';
import { JudgeGavelAnimation } from '../components/JudgeGavelAnimation';
import { LegalBackgroundPattern } from '../components/LegalBackgroundPattern';
import { fetchOAuthConfig, triggerGoogleOAuth, triggerMicrosoftOAuth } from '../services/oauth';

export const RegisterPage: React.FC = () => {
  const { navigate } = useRouter();
  const { registerUser, loginWithOAuth } = useAuth();

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [acceptTerms, setAcceptTerms] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [oauthLoadingProvider, setOauthLoadingProvider] = useState<'Google' | 'Microsoft' | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !email.trim() || !password) {
      setError('Veuillez renseigner tous les champs obligatoires.');
      return;
    }

    if (password !== confirmPassword) {
      setError('Les mots de passe ne correspondent pas.');
      return;
    }

    if (!acceptTerms) {
      setError('Veuillez accepter les conditions d’utilisation.');
      return;
    }

    setIsLoading(true);
    setError(null);
    try {
      await registerUser(name, email, password);
      navigate('/dashboard');
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          "Erreur lors de la création du compte. Veuillez vérifier vos informations."
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleOAuthLogin = async (provider: 'Google' | 'Microsoft') => {
    setOauthLoadingProvider(provider);
    setError(null);
    try {
      const config = await fetchOAuthConfig();
      if (provider === 'Google') {
        const payload = await triggerGoogleOAuth(config);
        await loginWithOAuth('google', payload);
      } else {
        const payload = await triggerMicrosoftOAuth(config);
        await loginWithOAuth('microsoft', payload);
      }
      navigate('/dashboard');
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          `Erreur lors de l'authentification avec ${provider}.`
      );
    } finally {
      setOauthLoadingProvider(null);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 sm:p-6 bg-slate-950 text-slate-100 relative overflow-hidden">
      {/* Personalized Legal & Financial Background Icons Pattern */}
      <LegalBackgroundPattern />

      <div className="w-full max-w-5xl grid grid-cols-1 md:grid-cols-12 gap-8 z-10 items-center">
        {/* Left Side: Presentation & Animated Gavel */}
        <div className="md:col-span-6 space-y-5 animate-fade-in p-2 sm:p-4 flex flex-col items-center md:items-start text-center md:text-left">
          <div className="space-y-2">
            <VermegLogo size="lg" />
            <div className="pt-1">
              <h2 className="text-xl sm:text-2xl font-black text-white tracking-tight">
                Legal Advisor AI
              </h2>
              <p className="text-xs sm:text-sm text-emerald-400 font-semibold mt-0.5">
                Création de compte • Espace Juridique & Fiscal Tunisien
              </p>
            </div>
          </div>

          {/* Animated Judge Gavel Striking on Sound Block */}
          <div className="py-2 w-full flex justify-center md:justify-start">
            <JudgeGavelAnimation />
          </div>

          <div className="space-y-2.5 pt-1 w-full max-w-md text-left">
            <div className="flex items-center gap-2.5 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Sécurisé et conforme aux normes d'audit</span>
            </div>
            <div className="flex items-center gap-2.5 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Fiabilité maximale basée sur le RAG BAAI/Ministral</span>
            </div>
            <div className="flex items-center gap-2.5 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Confidentiel et dédié aux professionnels</span>
            </div>
            <div className="flex items-center gap-2.5 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Disponible 24/7 pour vos analyses juridiques</span>
            </div>
          </div>

          <div className="pt-3 border-t border-slate-800 text-[11px] text-slate-500 flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
            <span>Protection des données personnelles assurée</span>
          </div>
        </div>

        {/* Right Side: Register Form */}
        <div className="md:col-span-6 rounded-3xl glass-panel p-7 sm:p-9 border border-slate-800/80 shadow-2xl animate-slide-up backdrop-blur-xl">
          <div className="mb-6">
            <h3 className="text-xl font-bold text-white">Informations personnelles</h3>
            <p className="text-xs text-slate-400 mt-1">
              Remplissez le formulaire ci-dessous pour créer votre profil
            </p>
          </div>

          {error && (
            <div className="mb-4 p-3 rounded-xl bg-rose-950/40 border border-rose-800/60 text-xs text-rose-300">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {/* Nom complet */}
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Nom complet
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Votre nom complet"
                  required
                  className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-900/90 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
                />
              </div>
            </div>

            {/* Email */}
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Email
              </label>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="votre.email@exemple.com"
                  required
                  className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-900/90 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
                />
              </div>
            </div>

            {/* Mot de passe */}
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Mot de passe
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Créer un mot de passe sécurisé"
                  required
                  className="w-full pl-10 pr-10 py-2.5 rounded-xl bg-slate-900/90 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3.5 top-3 text-slate-400 hover:text-slate-200 cursor-pointer"
                >
                  {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            {/* Confirmation mot de passe */}
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1">
                Confirmation du mot de passe
              </label>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type={showPassword ? 'text' : 'password'}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Confirmer votre mot de passe"
                  required
                  className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-900/90 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
                />
              </div>
            </div>

            {/* CGU Checkbox */}
            <div className="pt-1">
              <label className="flex items-start gap-2 cursor-pointer text-xs text-slate-400">
                <input
                  type="checkbox"
                  checked={acceptTerms}
                  onChange={(e) => setAcceptTerms(e.target.checked)}
                  className="mt-0.5 rounded bg-slate-800 border-slate-700 text-emerald-500 focus:ring-0 w-3.5 h-3.5 cursor-pointer"
                />
                <span>
                  J'accepte les{' '}
                  <span className="text-emerald-400 hover:underline">Conditions d'utilisation</span> et la{' '}
                  <span className="text-emerald-400 hover:underline">Politique de confidentialité</span>.
                </span>
              </label>
            </div>

            {/* Submit Button */}
            <button
              type="submit"
              disabled={isLoading}
              className="w-full mt-3 py-3 px-4 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 hover:from-emerald-400 hover:to-teal-500 text-slate-950 font-bold text-xs sm:text-sm shadow-lg hover:shadow-glow-emerald transition-all duration-200 cursor-pointer flex items-center justify-center gap-2 disabled:opacity-50"
            >
              {isLoading ? (
                <div className="w-4 h-4 border-2 border-slate-950/30 border-t-slate-950 rounded-full animate-spin" />
              ) : (
                <>
                  <span>Créer mon compte</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          {/* Social OAuth Dividers */}
          <div className="my-5 flex items-center justify-between gap-3 text-xs text-slate-500">
            <div className="flex-1 h-px bg-slate-800"></div>
            <span>Ou s'inscrire avec</span>
            <div className="flex-1 h-px bg-slate-800"></div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <button
              type="button"
              disabled={isLoading || oauthLoadingProvider !== null}
              onClick={() => handleOAuthLogin('Google')}
              className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {oauthLoadingProvider === 'Google' ? (
                <Loader2 className="w-4 h-4 animate-spin text-slate-300" />
              ) : (
                <svg className="w-4 h-4" viewBox="0 0 24 24">
                  <path
                    fill="#EA4335"
                    d="M12 5c1.6 0 3 .6 4.1 1.7l3.1-3.1C17.3 1.8 14.8 1 12 1 7.5 1 3.7 3.6 1.9 7.4l3.7 2.9C6.5 7.4 9 5 12 5z"
                  />
                  <path
                    fill="#4285F4"
                    d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5c-.3 1.5-1.1 2.8-2.4 3.7l3.7 2.9c2.2-2 3.7-5 3.7-8.8z"
                  />
                  <path
                    fill="#FBBC05"
                    d="M5.6 14.7c-.2-.7-.4-1.4-.4-2.2s.2-1.5.4-2.2L1.9 7.4C.7 9.8 0 12 0 14.5s.7 4.7 1.9 7.1l3.7-2.9z"
                  />
                  <path
                    fill="#34A853"
                    d="M12 24c3.2 0 6-1.1 8-3l-3.7-2.9c-1.1.7-2.5 1.2-4.3 1.2-3 0-5.5-2.4-6.4-5.3L1.9 16.9C3.7 20.7 7.5 24 12 24z"
                  />
                </svg>
              )}
              <span>{oauthLoadingProvider === 'Google' ? 'Inscription...' : 'Google'}</span>
            </button>

            <button
              type="button"
              disabled={isLoading || oauthLoadingProvider !== null}
              onClick={() => handleOAuthLogin('Microsoft')}
              className="flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-medium text-slate-300 hover:text-white transition-colors cursor-pointer disabled:opacity-60 disabled:cursor-not-allowed"
            >
              {oauthLoadingProvider === 'Microsoft' ? (
                <Loader2 className="w-4 h-4 animate-spin text-slate-300" />
              ) : (
                <svg className="w-4 h-4" viewBox="0 0 23 23">
                  <path fill="#f35325" d="M1 1h10v10H1z" />
                  <path fill="#81bc06" d="M12 1h10v10H12z" />
                  <path fill="#05a6f0" d="M1 12h10v10H1z" />
                  <path fill="#ffba08" d="M12 12h10v10H12z" />
                </svg>
              )}
              <span>{oauthLoadingProvider === 'Microsoft' ? 'Inscription...' : 'Microsoft'}</span>
            </button>
          </div>

          {/* Already have an account */}
          <div className="mt-6 text-center text-xs text-slate-400">
            <span>Déjà un compte ? </span>
            <button
              type="button"
              onClick={() => navigate('/login')}
              className="text-emerald-400 font-semibold hover:underline cursor-pointer"
            >
              Se connecter
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
