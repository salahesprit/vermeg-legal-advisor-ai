import React, { useState } from 'react';
import { ArrowRight, AlertCircle, KeyRound } from 'lucide-react';
import { useRouter } from '../context/RouterContext';
import { useAuth } from '../context/AuthContext';
import { VermegLogo } from '../components/VermegLogo';

export const AdminLoginPage: React.FC = () => {
  const { navigate } = useRouter();
  const { loginAdmin } = useAuth();

  const [password, setPassword] = useState('');
  const [email, setEmail] = useState('MohamedSalah.ammiche@esprit.tn');
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!password) {
      setError("Veuillez saisir la clé d'authentification administrateur.");
      return;
    }

    setIsLoading(true);
    setError(null);
    try {
      const ok = await loginAdmin(password, email);
      if (ok) {
        navigate('/admin/dashboard');
      } else {
        setError('Clé d’accès administrateur invalide.');
      }
    } catch (err: any) {
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          'Erreur lors de l’authentification administrateur.'
      );
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-slate-950 text-slate-100 relative overflow-hidden">
      {/* Background Ambience */}
      <div className="fixed inset-0 pointer-events-none z-0">
        <div className="absolute top-0 right-1/4 w-96 h-96 bg-amber-500/10 rounded-full blur-3xl" />
        <div className="absolute bottom-0 left-1/4 w-96 h-96 bg-red-600/10 rounded-full blur-3xl" />
      </div>

      <div className="w-full max-w-md z-10 space-y-6 animate-slide-up">
        {/* Branding Header with /vermeg Logo */}
        <div className="text-center space-y-3 flex flex-col items-center">
          <VermegLogo size="md" />
          <div>
            <div className="flex items-center justify-center gap-2">
              <span className="text-sm font-bold text-white">Legal Advisor AI</span>
              <span className="text-slate-600 font-light">•</span>
              <span className="text-xs font-bold text-amber-400">Supervision</span>
            </div>
            <h1 className="text-xl font-bold text-white mt-1">Console d'Administration</h1>
            <p className="text-xs text-slate-400 mt-0.5">
              Accès réservé aux administrateurs système et superviseurs RAG
            </p>
          </div>
        </div>

        {/* Login Card */}
        <div className="rounded-3xl glass-panel p-8 border border-amber-500/30 shadow-2xl space-y-5">
          {error && (
            <div className="p-3 rounded-xl bg-rose-950/50 border border-rose-800/60 text-xs text-rose-300 flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Identifiant Administrateur
              </label>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-xs sm:text-sm text-slate-100 focus:outline-none focus:border-amber-400 transition-colors"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-slate-300 mb-1.5">
                Mot de passe / Clé de sécurité
              </label>
              <div className="relative">
                <KeyRound className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  className="w-full pl-10 pr-3.5 py-2.5 rounded-xl bg-slate-900 border border-slate-800 text-xs sm:text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-amber-400 transition-colors"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={isLoading}
              className="w-full mt-2 py-3 px-4 rounded-xl bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 font-bold text-xs sm:text-sm shadow-md transition-all cursor-pointer flex items-center justify-center gap-2 disabled:opacity-50"
            >
              {isLoading ? (
                <div className="w-4 h-4 border-2 border-slate-950/30 border-t-slate-950 rounded-full animate-spin" />
              ) : (
                <>
                  <span>Accéder à la console</span>
                  <ArrowRight className="w-4 h-4" />
                </>
              )}
            </button>
          </form>

          <div className="pt-3 border-t border-slate-800 text-center">
            <button
              type="button"
              onClick={() => navigate('/login')}
              className="text-xs text-slate-400 hover:text-emerald-400 hover:underline cursor-pointer"
            >
              ← Retour à l'espace utilisateur
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
