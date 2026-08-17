import React from 'react';
import {
  Database,
  Cpu,
  Sparkles,
  RefreshCw,
  Menu,
  CheckCircle2,
  AlertCircle,
  Sun,
  Moon,
} from 'lucide-react';
import type { HealthResponse } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useTheme } from '../context/ThemeContext';
import { useRouter } from '../context/RouterContext';
import { VermegLogo } from './VermegLogo';

interface HeaderProps {
  health: HealthResponse | null;
  isLoadingHealth: boolean;
  onRefreshHealth: () => void;
  onToggleMobileSidebar?: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  health,
  isLoadingHealth,
  onRefreshHealth,
  onToggleMobileSidebar,
}) => {
  const { user } = useAuth();
  const { isDark, toggleTheme } = useTheme();
  const { navigate } = useRouter();

  return (
    <header className="sticky top-0 z-30 w-full border-b border-slate-800/80 bg-slate-950/80 backdrop-blur-xl">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
        {/* Left: Mobile Toggle & Official Vermeg Brand Logo */}
        <div className="flex items-center gap-3">
          {onToggleMobileSidebar && (
            <button
              onClick={onToggleMobileSidebar}
              className="p-2 rounded-xl bg-slate-900 border border-slate-800 text-slate-300 hover:text-white lg:hidden cursor-pointer"
              title="Menu"
            >
              <Menu className="w-5 h-5" />
            </button>
          )}

          <div
            onClick={() => navigate('/dashboard')}
            className="flex items-center gap-3 cursor-pointer select-none group"
          >
            {/* Official /vermeg Logo */}
            <VermegLogo size="sm" />

            <div className="flex items-baseline gap-2 border-l border-slate-800 pl-3">
              <span className="text-sm sm:text-base font-bold text-white group-hover:text-emerald-300 transition-colors">
                Legal Advisor AI
              </span>
              <span className="text-[10px] text-emerald-400 font-semibold px-2 py-0.5 rounded-full bg-emerald-500/10 border border-emerald-500/20 hidden md:inline-block">
                Assistant Tunisien
              </span>
            </div>
          </div>
        </div>

        {/* Right: Live Status Indicators & Profile Pill */}
        <div className="flex items-center gap-2.5">
          {/* Qdrant Status Pill */}
          <div
            className="hidden md:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/80 border border-slate-800 text-xs font-medium text-slate-300"
            title="Base vectorielle Qdrant"
          >
            <Database className="w-3.5 h-3.5 text-cyan-400" />
            <span>Qdrant :</span>
            {health?.qdrant_connected ? (
              <span className="text-emerald-400 flex items-center gap-1 font-semibold">
                <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                {health.collections_count} collections
              </span>
            ) : (
              <span className="text-rose-400 flex items-center gap-1 font-medium">
                <AlertCircle className="w-3.5 h-3.5 text-rose-400" />
                Déconnecté
              </span>
            )}
          </div>

          {/* Model Status Pill */}
          <div
            className="hidden lg:flex items-center gap-2 px-3 py-1.5 rounded-lg bg-slate-900/80 border border-slate-800 text-xs font-medium text-slate-300"
            title="Modèle de langage (Ollama Ministral 8B)"
          >
            <Sparkles className="w-3.5 h-3.5 text-amber-400" />
            <span className="text-slate-400">Ministral 8B :</span>
            <span className="text-emerald-400 font-semibold flex items-center gap-1">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 inline-block"></span>
              En ligne
            </span>
          </div>

          {/* Device Status */}
          <div
            className="hidden sm:flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-slate-900/80 border border-slate-800 text-xs font-mono text-slate-400"
            title="Device PyTorch / Inference"
          >
            <Cpu className="w-3.5 h-3.5 text-indigo-400" />
            <span>{health?.device || 'cpu'}</span>
          </div>

          {/* Theme Toggle Button (Light / Dark Mode) */}
          <button
            onClick={toggleTheme}
            title={isDark ? 'Passer en mode clair' : 'Passer en mode sombre'}
            className="p-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-amber-400 hover:text-amber-300 border border-slate-800 transition-all cursor-pointer"
          >
            {isDark ? (
              <Sun className="w-3.5 h-3.5 text-amber-400" />
            ) : (
              <Moon className="w-3.5 h-3.5 text-indigo-500" />
            )}
          </button>

          {/* Refresh Health Button */}
          <button
            onClick={onRefreshHealth}
            disabled={isLoadingHealth}
            title="Rafraîchir l'état du système"
            className="p-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-white border border-slate-800 transition-colors disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoadingHealth ? 'animate-spin text-emerald-400' : ''}`} />
          </button>

          {/* User Avatar Pill */}
          {user && (
            <button
              onClick={() => navigate('/profile')}
              className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-200 transition-colors cursor-pointer text-xs font-medium"
            >
              <div className="w-6 h-6 rounded-full bg-emerald-500/20 text-emerald-300 flex items-center justify-center font-bold text-[10px]">
                {user.name.slice(0, 2).toUpperCase()}
              </div>
              <span className="hidden sm:inline font-semibold">{user.name}</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
};
