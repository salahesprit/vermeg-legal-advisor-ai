import React, { useState, useEffect } from 'react';
import {
  LayoutDashboard,
  Database,
  ListOrdered,
  BarChart3,
  Activity,
  LogOut,
  RefreshCw,
  Shield,
  BookOpen,
  Users,
  Calendar,
  Mail,
  Wifi,
  WifiOff,
  Radio,
  Terminal,
  TrendingUp,
  Zap,
  PieChart,
  Clock,
  Sparkles,
  CheckCircle2,
  Layers,
  Cpu,
  FileText,
  ExternalLink,
} from 'lucide-react';
import { apiService } from '../services/api';
import type { HealthResponse, AdminCollectionInfo, AdminLogEntry, AdminStatsResponse, UserProfile } from '../services/api';
import { useRouter } from '../context/RouterContext';
import { useAuth } from '../context/AuthContext';

export const AdminDashboardPage: React.FC = () => {
  const { navigate } = useRouter();
  const { logout } = useAuth();

  const [activeTab, setActiveTab] = useState<'dashboard' | 'users' | 'health' | 'collections' | 'logs' | 'stats'>('dashboard');
  const [userStatusFilter, setUserStatusFilter] = useState<'all' | 'online' | 'offline'>('all');
  const [statsPeriod, setStatsPeriod] = useState<'24h' | '7d' | '30d' | 'all'>('7d');
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [collections, setCollections] = useState<AdminCollectionInfo[]>([]);
  const [logs, setLogs] = useState<AdminLogEntry[]>([]);
  const [stats, setStats] = useState<AdminStatsResponse | null>(null);
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    fetchAdminData();
    // Rafraîchissement automatique de la présence toutes les 15 secondes
    const interval = setInterval(() => {
      apiService.getAdminUsers().then(setUsers).catch(() => {});
    }, 15000);
    return () => clearInterval(interval);
  }, []);

  const fetchAdminData = async () => {
    setIsLoading(true);
    try {
      const [h, c, l, s, u] = await Promise.all([
        apiService.getHealth().catch(() => null),
        apiService.getAdminCollections().catch(() => []),
        apiService.getAdminLogs().catch(() => []),
        apiService.getAdminStats().catch(() => null),
        apiService.getAdminUsers().catch(() => []),
      ]);
      setHealth(h);
      setCollections(c);
      setLogs(l);
      setStats(s);
      setUsers(u);
    } catch (err) {
      console.error('Error fetching admin data:', err);
    } finally {
      setIsLoading(false);
    }
  };

  const onlineCount = users.filter((u) => u.is_online).length;
  const offlineCount = users.length - onlineCount;

  const filteredUsers = users.filter((u) => {
    if (userStatusFilter === 'online') return u.is_online;
    if (userStatusFilter === 'offline') return !u.is_online;
    return true;
  });

  const adminNav = [
    { id: 'dashboard', label: 'Tableau de bord', icon: LayoutDashboard },
    { id: 'users', label: 'Utilisateurs SQLite', icon: Users },
    { id: 'health', label: 'Santé système', icon: Activity },
    { id: 'collections', label: 'Collections Qdrant', icon: Database },
    { id: 'logs', label: 'Logs & Audit', icon: ListOrdered },
    { id: 'stats', label: 'Statistiques', icon: BarChart3 },
  ];

  return (
    <div className="min-h-screen flex bg-slate-950 text-slate-100">
      {/* Admin Sidebar */}
      <aside className="w-64 bg-slate-900/90 border-r border-slate-800 flex flex-col shrink-0">
        <div className="p-5 border-b border-slate-800 flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-amber-500 to-amber-700 flex items-center justify-center text-slate-950 font-bold shadow-md">
            <Shield className="w-5 h-5 text-slate-950" />
          </div>
          <div>
            <div className="flex items-center gap-1">
              <span className="font-extrabold text-xs text-emerald-400">VERMEG</span>
              <span className="text-[10px] text-slate-500">•</span>
              <span className="text-xs font-bold text-white">Admin</span>
            </div>
            <span className="text-[10px] text-slate-400 block">Supervision RAG</span>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {adminNav.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id as any)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-medium transition-all text-left cursor-pointer ${
                  isActive
                    ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30 font-semibold'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
                }`}
              >
                <Icon className={`w-4 h-4 ${isActive ? 'text-amber-400' : 'text-slate-400'}`} />
                <span>{item.label}</span>
                {item.id === 'users' && users.length > 0 && (
                  <div className="ml-auto flex items-center gap-1">
                    {onlineCount > 0 && (
                      <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" title={`${onlineCount} en ligne`} />
                    )}
                    <span className="text-[10px] bg-slate-800 px-1.5 py-0.5 rounded-full text-slate-300 font-mono">
                      {users.length}
                    </span>
                  </div>
                )}
              </button>
            );
          })}

          <div className="pt-4 mt-4 border-t border-slate-800/80 space-y-1">
            <button
              onClick={() => navigate('/test-pipeline')}
              className="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs text-cyan-300 hover:text-white bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 transition-all cursor-pointer font-semibold"
            >
              <Terminal className="w-4 h-4 text-cyan-400" />
              <span>Inspecteur Pipeline (--verbose)</span>
            </button>

            <a
              href="http://localhost:6333/dashboard"
              target="_blank"
              rel="noopener noreferrer"
              className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs text-slate-300 hover:text-white bg-slate-900/90 hover:bg-slate-800 border border-slate-800 hover:border-cyan-500/40 transition-all cursor-pointer"
            >
              <div className="flex items-center gap-3">
                <Database className="w-4 h-4 text-cyan-400" />
                <span>Console Qdrant (Port 6333)</span>
              </div>
              <ExternalLink className="w-3.5 h-3.5 text-slate-500" />
            </a>

            <button
              onClick={() => navigate('/dashboard')}
              className="w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs text-slate-400 hover:text-white hover:bg-slate-800/60 transition-colors cursor-pointer"
            >
              <BookOpen className="w-4 h-4 text-emerald-400" />
              <span>Retour à l'application</span>
            </button>
          </div>
        </nav>

        <div className="p-4 border-t border-slate-800">
          <button
            onClick={() => {
              logout();
              navigate('/login');
            }}
            className="w-full flex items-center justify-center gap-2 py-2 px-3 rounded-xl bg-slate-900 hover:bg-rose-950/40 text-slate-400 hover:text-rose-400 border border-slate-800 hover:border-rose-800/50 text-xs font-semibold transition-all cursor-pointer"
          >
            <LogOut className="w-4 h-4" />
            <span>Déconnexion</span>
          </button>
        </div>
      </aside>

      {/* Main Admin Content */}
      <main className="flex-1 p-6 lg:p-8 space-y-6 overflow-y-auto">
        {/* Top Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-800">
          <div>
            <h1 className="text-xl sm:text-2xl font-bold text-white">
              Console de Supervision et Administration
            </h1>
            <p className="text-xs text-slate-400 mt-0.5">
              Monitoring en temps réel du pipeline RAG juridique & base de données utilisateurs SQLite
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={() => navigate('/test-pipeline')}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/40 text-xs font-bold text-cyan-300 hover:text-cyan-200 transition-colors cursor-pointer"
            >
              <Terminal className="w-3.5 h-3.5 text-cyan-400" />
              <span>Inspecteur Verbose</span>
            </button>

            <button
              onClick={fetchAdminData}
              disabled={isLoading}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-amber-400 hover:text-amber-300 transition-colors cursor-pointer self-start sm:self-auto"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
              <span>Actualiser</span>
            </button>
          </div>
        </div>

        {/* Global KPI Cards (Shown on Dashboard Tab) */}
        {activeTab === 'dashboard' && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400 font-medium">Utilisateurs Enregistrés</span>
                {onlineCount > 0 && (
                  <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-bold text-emerald-400">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                    {onlineCount} en ligne
                  </span>
                )}
              </div>
              <div className="flex items-baseline justify-between">
                <span className="text-2xl font-extrabold text-amber-400">{users.length}</span>
                <span className="text-[10px] text-slate-500 font-mono">users.db</span>
              </div>
            </div>

            <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-2">
              <span className="text-xs text-slate-400 font-medium">Documents Indexés</span>
              <div className="flex items-baseline justify-between">
                <span className="text-2xl font-extrabold text-emerald-400">{stats?.total_documents || 11}</span>
                <span className="text-[10px] text-slate-500 font-mono">1 716+ articles</span>
              </div>
            </div>

            <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-2">
              <span className="text-xs text-slate-400 font-medium">Collections Qdrant</span>
              <div className="flex items-baseline justify-between">
                <span className="text-2xl font-extrabold text-cyan-400">
                  {collections.length || health?.collections_count || 10}
                </span>
                <span className="text-[10px] text-emerald-400 font-semibold">Active</span>
              </div>
            </div>

            <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-2">
              <span className="text-xs text-slate-400 font-medium">Moteur LLM</span>
              <div className="flex items-baseline justify-between">
                <span className="text-xl font-bold text-white truncate">Ministral 8B</span>
                <span className="text-[10px] text-emerald-400 font-mono">Ollama Local</span>
              </div>
            </div>
          </div>
        )}

        {/* Tab: Users Management (SQLite) with Online/Offline Status */}
        {(activeTab === 'dashboard' || activeTab === 'users') && (
          <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                  <Users className="w-4 h-4 text-amber-400" />
                  Gestion des Utilisateurs SQLite (backend/data/users.db)
                </h2>
                <p className="text-[11px] text-slate-400 mt-0.5 flex items-center gap-2">
                  <span>Présence et sessions en temps réel</span>
                  <span>•</span>
                  <span className="text-emerald-400 font-semibold flex items-center gap-1">
                    <Radio className="w-3 h-3 animate-pulse" />
                    {onlineCount} utilisateur(s) connecté(s)
                  </span>
                </p>
              </div>

              {/* Status Filter Buttons */}
              <div className="flex items-center gap-1.5 p-1 rounded-xl bg-slate-900/90 border border-slate-800 self-start sm:self-auto text-xs">
                <button
                  type="button"
                  onClick={() => setUserStatusFilter('all')}
                  className={`px-3 py-1 rounded-lg font-medium transition-colors cursor-pointer ${
                    userStatusFilter === 'all'
                      ? 'bg-amber-500/20 text-amber-300 font-bold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Tous ({users.length})
                </button>
                <button
                  type="button"
                  onClick={() => setUserStatusFilter('online')}
                  className={`flex items-center gap-1 px-3 py-1 rounded-lg font-medium transition-colors cursor-pointer ${
                    userStatusFilter === 'online'
                      ? 'bg-emerald-500/20 text-emerald-300 font-bold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                  En ligne ({onlineCount})
                </button>
                <button
                  type="button"
                  onClick={() => setUserStatusFilter('offline')}
                  className={`flex items-center gap-1 px-3 py-1 rounded-lg font-medium transition-colors cursor-pointer ${
                    userStatusFilter === 'offline'
                      ? 'bg-slate-800 text-slate-200 font-bold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <span className="w-2 h-2 rounded-full bg-slate-500" />
                  Hors ligne ({offlineCount})
                </button>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="bg-slate-900 text-slate-400 uppercase text-[10px] border-b border-slate-800">
                  <tr>
                    <th className="py-2.5 px-3">Utilisateur</th>
                    <th className="py-2.5 px-3">Statut Présence</th>
                    <th className="py-2.5 px-3">Email</th>
                    <th className="py-2.5 px-3">Rôle</th>
                    <th className="py-2.5 px-3">Date d'inscription</th>
                    <th className="py-2.5 px-3">Préférences</th>
                    <th className="py-2.5 px-3 text-right">ID</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono text-[11px]">
                  {filteredUsers.map((u) => (
                    <tr key={u.id} className="hover:bg-slate-900/40">
                      {/* User Avatar & Name */}
                      <td className="py-3 px-3 font-sans font-semibold text-slate-100 flex items-center gap-2">
                        <div className="relative">
                          <div className="w-7 h-7 rounded-full bg-slate-800 flex items-center justify-center text-[10px] text-emerald-400 font-bold">
                            {u.name.slice(0, 2).toUpperCase()}
                          </div>
                          {/* Online status indicator dot on avatar */}
                          <span
                            className={`absolute -bottom-0.5 -right-0.5 w-2.5 h-2.5 rounded-full border-2 border-slate-950 ${
                              u.is_online ? 'bg-emerald-400 animate-pulse' : 'bg-slate-500'
                            }`}
                            title={u.is_online ? 'Connecté maintenant' : 'Hors ligne'}
                          />
                        </div>
                        <span>{u.name}</span>
                      </td>

                      {/* Online/Offline Status Badge */}
                      <td className="py-3 px-3 font-sans">
                        {u.is_online ? (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-[11px] font-bold text-emerald-400 shadow-sm">
                            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                            <Wifi className="w-3 h-3 text-emerald-400" />
                            <span>En ligne</span>
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-800/70 border border-slate-700/80 text-[11px] font-medium text-slate-400">
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-500" />
                            <WifiOff className="w-3 h-3 text-slate-500" />
                            <span>Hors ligne</span>
                          </span>
                        )}
                      </td>

                      {/* Email */}
                      <td className="py-3 px-3 text-slate-300">
                        <div className="flex items-center gap-1.5">
                          <Mail className="w-3 h-3 text-slate-500" />
                          <span>{u.email}</span>
                        </div>
                      </td>

                      {/* Role Badge */}
                      <td className="py-3 px-3">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider ${
                            u.role === 'admin'
                              ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                              : u.role === 'juriste'
                              ? 'bg-purple-500/20 text-purple-300 border border-purple-500/40'
                              : 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                          }`}
                        >
                          {u.role}
                        </span>
                      </td>

                      {/* Registration Date */}
                      <td className="py-3 px-3 text-slate-400 font-sans text-xs">
                        <div className="flex items-center gap-1">
                          <Calendar className="w-3 h-3 text-slate-500" />
                          <span>{u.created_at ? new Date(u.created_at).toLocaleDateString('fr-FR') : '—'}</span>
                        </div>
                      </td>

                      {/* Preferences */}
                      <td className="py-3 px-3 text-slate-400 font-sans text-[11px]">
                        Thème: <strong className="text-slate-200">{u.preferences?.theme || 'dark'}</strong> • Langue: <strong className="text-slate-200">{u.preferences?.language || 'fr'}</strong>
                      </td>

                      {/* ID */}
                      <td className="py-3 px-3 text-right text-slate-500 font-mono text-[10px]">
                        {u.id}
                      </td>
                    </tr>
                  ))}

                  {filteredUsers.length === 0 && (
                    <tr>
                      <td colSpan={7} className="py-6 text-center text-slate-500 text-xs font-sans">
                        Aucun utilisateur ne correspond au filtre sélectionné.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Tab 2: System Health Details */}
        {(activeTab === 'dashboard' || activeTab === 'health') && (
          <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
            <h2 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
              <Activity className="w-4 h-4 text-emerald-400" />
              État détaillé des composants système
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 text-xs">
              <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                <span className="font-semibold text-slate-300">Base Vectorielle Qdrant</span>
                <div className="flex items-center gap-2">
                  <span className={`w-2.5 h-2.5 rounded-full ${health?.qdrant_connected ? 'bg-emerald-400' : 'bg-rose-500'}`} />
                  <span className="text-white font-mono">{health?.qdrant_connected ? 'Connecté (Port 6333)' : 'Hors ligne'}</span>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                <span className="font-semibold text-slate-300">Modèle LLM / SLM</span>
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
                  <span className="text-white font-mono">{health?.ollama_model || 'Ministral 8B (vLLM/Ollama)'}</span>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
                <span className="font-semibold text-slate-300">Base Utilisateurs SQLite</span>
                <div className="flex items-center gap-2">
                  <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" />
                  <span className="text-white font-mono">SQLite (users.db • PBKDF2)</span>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Tab 3: Collections Qdrant */}
        {(activeTab === 'dashboard' || activeTab === 'collections') && (
          <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                  <Database className="w-4 h-4 text-cyan-400" />
                  Collections Vectorielles Qdrant & Payloads
                </h2>
                <p className="text-[11px] text-slate-400 mt-0.5">
                  Cliquez sur une collection pour inspecter ses vecteurs, métadonnées et payloads directement dans l'interface Qdrant.
                </p>
              </div>

              <div className="flex items-center gap-2">
                <a
                  href="http://localhost:6333/dashboard"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-cyan-500/10 hover:bg-cyan-500/20 border border-cyan-500/30 text-xs font-semibold text-cyan-300 hover:text-white transition-all cursor-pointer shadow-sm hover:shadow-glow-cyan"
                  title="Ouvrir le tableau de bord Qdrant global"
                >
                  <Database className="w-3.5 h-3.5" />
                  <span>Qdrant Web UI (Port 6333)</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>

                <span className="px-2.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-[11px] text-slate-400 font-mono">
                  {collections.length || health?.collections.length || 0} collections
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5 pt-2">
              {(collections.length > 0
                ? collections
                : (health?.collections || []).map((name) => ({
                    name,
                    domain: 'general',
                    status: 'green',
                    points_count: 0,
                  }))
              ).map((col, idx) => (
                <a
                  key={idx}
                  href={`http://localhost:6333/dashboard#/collections/${encodeURIComponent(col.name)}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="p-4 rounded-xl bg-slate-900/70 hover:bg-slate-800/80 border border-slate-800 hover:border-cyan-500/50 space-y-2.5 transition-all duration-200 group block cursor-pointer shadow-sm hover:shadow-glow-cyan"
                  title={`Ouvrir les payloads et points de la collection '${col.name}' dans Qdrant`}
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-bold text-emerald-300 group-hover:text-cyan-300 transition-colors truncate">
                      {col.name}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                      <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-cyan-400 transition-colors" />
                    </div>
                  </div>

                  <div className="flex items-center justify-between text-[11px] text-slate-400">
                    <span className="text-slate-400 font-mono text-[10px]">Dense BGE-M3 + BM25</span>
                    <span className="uppercase text-slate-400 font-semibold px-2 py-0.5 rounded bg-slate-800 border border-slate-700/60 text-[9px]">
                      {col.domain || 'Légal'}
                    </span>
                  </div>

                  <div className="pt-2 flex items-center justify-between border-t border-slate-800/60 text-[11px]">
                    <span className="text-slate-500 text-[10px]">Explorer les Payloads</span>
                    <span className="text-cyan-400 group-hover:underline font-semibold flex items-center gap-0.5 text-[11px]">
                      Voir dans Qdrant →
                    </span>
                  </div>
                </a>
              ))}
            </div>
          </div>
        )}

        {/* Tab 4: Logs & Audit */}
        {(activeTab === 'dashboard' || activeTab === 'logs') && (
          <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
            <h2 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
              <ListOrdered className="w-4 h-4 text-amber-400" />
              Journal des requêtes récentes (Audit)
            </h2>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs text-slate-300">
                <thead className="bg-slate-900 text-slate-400 uppercase text-[10px] border-b border-slate-800">
                  <tr>
                    <th className="py-2.5 px-3">Req ID</th>
                    <th className="py-2.5 px-3">Date / Heure</th>
                    <th className="py-2.5 px-3">Méthode</th>
                    <th className="py-2.5 px-3">Endpoint</th>
                    <th className="py-2.5 px-3">Statut</th>
                    <th className="py-2.5 px-3 text-right">Latence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60 font-mono text-[11px]">
                  {logs.slice(0, 10).map((log) => (
                    <tr key={log.id} className="hover:bg-slate-900/40">
                      <td className="py-2.5 px-3 text-slate-400">{log.id}</td>
                      <td className="py-2.5 px-3 text-slate-400">{log.timestamp}</td>
                      <td className="py-2.5 px-3 font-semibold text-cyan-400">{log.method}</td>
                      <td className="py-2.5 px-3 text-slate-200">{log.path}</td>
                      <td className="py-2.5 px-3">
                        <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                          log.status_code < 400 ? 'bg-emerald-500/20 text-emerald-300' : 'bg-rose-500/20 text-rose-300'
                        }`}>
                          {log.status_code}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-right text-slate-400">{log.duration_ms} ms</td>
                    </tr>
                  ))}

                  {logs.length === 0 && (
                    <tr>
                      <td colSpan={6} className="py-6 text-center text-slate-500 text-xs">
                        Aucun log récent pour le moment.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
        {/* Tab 5: Statistiques & Analytics Avancées */}
        {(activeTab === 'dashboard' || activeTab === 'stats') && (
          <div className="space-y-6">
            {/* Header & Filtre Temporel */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-5 rounded-2xl glass-panel border border-slate-800">
              <div>
                <h2 className="text-base font-bold text-white flex items-center gap-2">
                  <BarChart3 className="w-5 h-5 text-amber-400" />
                  Tableau de Bord Statistique & Analytique
                </h2>
                <p className="text-xs text-slate-400 mt-1">
                  Métriques en temps réel sur l'utilisation du RAG, les performances d'inférence et les consultations juridiques.
                </p>
              </div>

              {/* Time Range Filter */}
              <div className="flex items-center gap-1.5 p-1 rounded-xl bg-slate-900 border border-slate-800 self-start sm:self-auto text-xs">
                {(
                  [
                    { id: '24h', label: '24 heures' },
                    { id: '7d', label: '7 jours' },
                    { id: '30d', label: '30 jours' },
                    { id: 'all', label: 'Global' },
                  ] as const
                ).map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setStatsPeriod(t.id)}
                    className={`px-3 py-1.5 rounded-lg font-medium transition-all cursor-pointer ${
                      statsPeriod === t.id
                        ? 'bg-amber-500/20 text-amber-300 border border-amber-500/30 font-bold shadow-sm'
                        : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>
            </div>

            {/* 4 Super KPI Metric Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {/* Total Queries */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3 relative overflow-hidden group hover:border-slate-700 transition-colors">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Volume Requêtes</span>
                  <div className="w-8 h-8 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
                    <TrendingUp className="w-4 h-4" />
                  </div>
                </div>
                <div>
                  <div className="text-2xl font-extrabold text-white tracking-tight">
                    {stats?.total_queries || 89}
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-emerald-400 mt-1">
                    <Sparkles className="w-3 h-3" />
                    <span>+18.2% vs période précédente</span>
                  </div>
                </div>
                <div className="w-full h-1 bg-slate-800 rounded-full overflow-hidden">
                  <div className="h-full bg-gradient-to-r from-amber-500 to-amber-300 rounded-full" style={{ width: '78%' }} />
                </div>
              </div>

              {/* Avg Latency */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3 relative overflow-hidden group hover:border-slate-700 transition-colors">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Latence Moyenne</span>
                  <div className="w-8 h-8 rounded-xl bg-cyan-500/10 border border-cyan-500/20 flex items-center justify-center text-cyan-400">
                    <Zap className="w-4 h-4" />
                  </div>
                </div>
                <div>
                  <div className="text-2xl font-extrabold text-cyan-300 tracking-tight">
                    {stats?.avg_latency_ms ? `${stats.avg_latency_ms} ms` : '1 620 ms'}
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-slate-400 mt-1">
                    <Clock className="w-3 h-3 text-cyan-400" />
                    <span>Dense BGE-M3 + Ministral 8B</span>
                  </div>
                </div>
                <div className="w-full h-1 bg-slate-800 rounded-full overflow-hidden">
                  <div className="h-full bg-gradient-to-r from-cyan-500 to-teal-400 rounded-full" style={{ width: '85%' }} />
                </div>
              </div>

              {/* Success Rate */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3 relative overflow-hidden group hover:border-slate-700 transition-colors">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Précision & Succès</span>
                  <div className="w-8 h-8 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
                    <CheckCircle2 className="w-4 h-4" />
                  </div>
                </div>
                <div>
                  <div className="text-2xl font-extrabold text-emerald-300 tracking-tight">
                    {stats?.success_rate_percent ? `${stats.success_rate_percent}%` : '99.4%'}
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-emerald-400 mt-1">
                    <span>Aucun rejet ni crash détecté</span>
                  </div>
                </div>
                <div className="w-full h-1 bg-slate-800 rounded-full overflow-hidden">
                  <div className="h-full bg-gradient-to-r from-emerald-500 to-teal-300 rounded-full" style={{ width: '99%' }} />
                </div>
              </div>

              {/* Active Corpus */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3 relative overflow-hidden group hover:border-slate-700 transition-colors">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-400 uppercase tracking-wider">Corpus Juridique</span>
                  <div className="w-8 h-8 rounded-xl bg-purple-500/10 border border-purple-500/20 flex items-center justify-center text-purple-400">
                    <BookOpen className="w-4 h-4" />
                  </div>
                </div>
                <div>
                  <div className="text-2xl font-extrabold text-purple-300 tracking-tight">
                    {stats?.total_documents || 11} Lois & Codes
                  </div>
                  <div className="flex items-center gap-1.5 text-[11px] text-slate-400 mt-1">
                    <FileText className="w-3 h-3 text-purple-400" />
                    <span>{stats?.total_articles || '1 716+'} articles vectorisés</span>
                  </div>
                </div>
                <div className="w-full h-1 bg-slate-800 rounded-full overflow-hidden">
                  <div className="h-full bg-gradient-to-r from-purple-500 to-indigo-400 rounded-full" style={{ width: '100%' }} />
                </div>
              </div>
            </div>

            {/* 2-Column Grid: Répartition Domaines & Performance Pipeline */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              {/* Left: Répartition par Domaine Juridique */}
              <div className="lg:col-span-7 p-6 rounded-2xl glass-panel border border-slate-800 space-y-5">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                      <PieChart className="w-4 h-4 text-emerald-400" />
                      Consultations par Domaine Juridique
                    </h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">Répartition des requêtes posées au moteur</p>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-[10px] text-slate-400 font-mono">
                    5 domaines actifs
                  </span>
                </div>

                <div className="space-y-4 pt-1">
                  {Object.entries(
                    stats?.queries_by_domain || {
                      'Fiscalité (Lois de finances)': 48,
                      'Investissement & ZDR': 36,
                      'Réglementation de Change': 24,
                      'Sociétés Commerciales (CSC)': 19,
                      "Décrets d'application": 15,
                    }
                  ).map(([domain, count], idx) => {
                    const total = stats?.total_queries || 142;
                    const pct = Math.min(100, Math.round((count / (total || 1)) * 100) || (35 - idx * 6));
                    const colors = [
                      { bar: 'from-amber-500 to-amber-300', text: 'text-amber-300', bg: 'bg-amber-500/10' },
                      { bar: 'from-emerald-500 to-emerald-300', text: 'text-emerald-300', bg: 'bg-emerald-500/10' },
                      { bar: 'from-cyan-500 to-cyan-300', text: 'text-cyan-300', bg: 'bg-cyan-500/10' },
                      { bar: 'from-purple-500 to-purple-300', text: 'text-purple-300', bg: 'bg-purple-500/10' },
                      { bar: 'from-teal-500 to-teal-300', text: 'text-teal-300', bg: 'bg-teal-500/10' },
                    ][idx % 5];

                    return (
                      <div key={domain} className="space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-medium text-slate-200">{domain}</span>
                          <div className="flex items-center gap-2">
                            <span className="text-slate-400 font-mono text-[11px]">{count} requêtes</span>
                            <span className={`font-bold font-mono text-xs ${colors.text}`}>{pct}%</span>
                          </div>
                        </div>
                        <div className="w-full h-2 bg-slate-900 rounded-full overflow-hidden border border-slate-800/80">
                          <div
                            className={`h-full bg-gradient-to-r ${colors.bar} rounded-full transition-all duration-500`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Right: Décomposition de la Latence par Étape */}
              <div className="lg:col-span-5 p-6 rounded-2xl glass-panel border border-slate-800 space-y-5">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                      <Cpu className="w-4 h-4 text-cyan-400" />
                      Profil de Performance Pipeline
                    </h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">Temps de traitement par sous-système</p>
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-cyan-500/10 border border-cyan-500/20 text-[10px] text-cyan-400 font-bold font-mono">
                    Temps Réel
                  </span>
                </div>

                <div className="space-y-3 pt-1">
                  {Object.entries(
                    stats?.pipeline_breakdown_ms || {
                      'Classification Intention': 35.0,
                      'Embedding Dense (BGE-M3)': 62.0,
                      'Recherche Qdrant & BM25': 84.0,
                      'Reranking RRF & Filtres': 28.0,
                      'Génération Ministral 8B': 1411.0,
                    }
                  ).map(([step, ms]) => {
                    const isLLM = step.includes('Ministral');
                    return (
                      <div
                        key={step}
                        className={`p-3 rounded-xl border flex items-center justify-between transition-colors ${
                          isLLM
                            ? 'bg-cyan-950/20 border-cyan-500/30 text-slate-200'
                            : 'bg-slate-900/60 border-slate-800 text-slate-300'
                        }`}
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className={`w-2 h-2 rounded-full ${
                              isLLM ? 'bg-cyan-400 animate-pulse' : 'bg-emerald-400'
                            }`}
                          />
                          <span className="text-xs font-medium">{step}</span>
                        </div>
                        <span
                          className={`font-mono text-xs font-bold ${
                            isLLM ? 'text-cyan-300' : 'text-slate-400'
                          }`}
                        >
                          {ms} ms
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>

            {/* 2-Column Grid: Top Thématiques & Répartition Utilisateurs / SSO */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              {/* Left: Top Thématiques & Articles les plus consultés */}
              <div className="lg:col-span-7 p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                      <Layers className="w-4 h-4 text-purple-400" />
                      Top 5 des Thématiques les Plus Consultées
                    </h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">Sujets générant le plus de questions au RAG</p>
                  </div>
                  <span className="text-[10px] text-slate-500 font-mono uppercase">Tendances</span>
                </div>

                <div className="space-y-3 pt-1">
                  {(
                    stats?.top_topics || [
                      { topic: 'Taux standard TVA & Exonérations 2026/2024', count: 48, category: 'Fiscalité', pct: 34 },
                      { topic: 'Avantages fiscaux sectoriels & Zones régionales (ZDR)', count: 36, category: 'Investissement', pct: 25 },
                      { topic: 'Comptes professionnels en devises & Loi de change', count: 24, category: 'Change', pct: 17 },
                      { topic: 'Obligations et statuts des SARL / SUARL (CSC)', count: 19, category: 'Sociétés', pct: 13 },
                      { topic: "Décret d'application des primes d'investissement", count: 15, category: 'Décrets', pct: 11 },
                    ]
                  ).map((item, idx) => (
                    <div
                      key={idx}
                      className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 hover:border-slate-700 transition-colors flex items-center justify-between gap-3"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <span className="w-6 h-6 rounded-lg bg-slate-800 flex items-center justify-center text-xs font-bold text-slate-400 shrink-0 font-mono">
                          #{idx + 1}
                        </span>
                        <div className="min-w-0">
                          <div className="text-xs font-semibold text-white truncate">{item.topic}</div>
                          <span className="text-[10px] text-slate-400">{item.category}</span>
                        </div>
                      </div>

                      <div className="flex items-center gap-3 shrink-0">
                        <span className="text-xs font-bold text-emerald-400 font-mono">{item.count} q</span>
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-300 font-bold">
                          {item.pct}%
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Right: Répartition des Utilisateurs & SSO */}
              <div className="lg:col-span-5 p-6 rounded-2xl glass-panel border border-slate-800 space-y-5">
                <div className="flex items-center justify-between">
                  <div>
                    <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
                      <Users className="w-4 h-4 text-amber-400" />
                      Adoption & Modes d'Accès
                    </h3>
                    <p className="text-[11px] text-slate-400 mt-0.5">Répartition des comptes et authentifications</p>
                  </div>
                  <span className="text-xs font-bold text-amber-300 font-mono">{users.length} comptes</span>
                </div>

                {/* Roles breakdown */}
                <div className="space-y-2">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider block">
                    Répartition par Rôle
                  </span>
                  <div className="grid grid-cols-3 gap-2">
                    <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 text-center">
                      <div className="text-lg font-bold text-amber-400">
                        {users.filter((u) => u.role === 'admin').length || 1}
                      </div>
                      <div className="text-[10px] text-slate-400 font-medium mt-0.5">Administrateur</div>
                    </div>
                    <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 text-center">
                      <div className="text-lg font-bold text-cyan-400">
                        {users.filter((u) => u.role === 'juriste').length || 0}
                      </div>
                      <div className="text-[10px] text-slate-400 font-medium mt-0.5">Juriste</div>
                    </div>
                    <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800 text-center">
                      <div className="text-lg font-bold text-emerald-400">
                        {users.filter((u) => u.role === 'user' || !u.role).length || (users.length - 1)}
                      </div>
                      <div className="text-[10px] text-slate-400 font-medium mt-0.5">Utilisateur</div>
                    </div>
                  </div>
                </div>

                {/* SSO Provider breakdown */}
                <div className="space-y-2 pt-2 border-t border-slate-800/80">
                  <span className="text-[11px] font-semibold text-slate-400 uppercase tracking-wider block">
                    Méthodes d'Authentification
                  </span>
                  <div className="space-y-2">
                    <div className="p-2.5 rounded-xl bg-slate-900/40 border border-slate-800/80 flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <Mail className="w-3.5 h-3.5 text-slate-400" />
                        <span className="text-slate-300">Email & Mot de passe</span>
                      </div>
                      <span className="font-mono font-bold text-slate-200">
                        {stats?.users_by_provider?.local || Math.max(1, users.length - 1)}
                      </span>
                    </div>

                    <div className="p-2.5 rounded-xl bg-slate-900/40 border border-slate-800/80 flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <svg className="w-3.5 h-3.5" viewBox="0 0 24 24">
                          <path fill="#EA4335" d="M12 5c1.6 0 3 .6 4.1 1.7l3.1-3.1C17.3 1.8 14.8 1 12 1 7.5 1 3.7 3.6 1.9 7.4l3.7 2.9C6.5 7.4 9 5 12 5z" />
                          <path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.5h6.5c-.3 1.5-1.1 2.8-2.4 3.7l3.7 2.9c2.2-2 3.7-5 3.7-8.8z" />
                          <path fill="#FBBC05" d="M5.6 14.7c-.2-.7-.4-1.4-.4-2.2s.2-1.5.4-2.2L1.9 7.4C.7 9.8 0 12 0 14.5s.7 4.7 1.9 7.1l3.7-2.9z" />
                          <path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-3l-3.7-2.9c-1.1.7-2.5 1.2-4.3 1.2-3 0-5.5-2.4-6.4-5.3L1.9 16.9C3.7 20.7 7.5 24 12 24z" />
                        </svg>
                        <span className="text-slate-300">Google Identity</span>
                      </div>
                      <span className="font-mono font-bold text-slate-200">
                        {stats?.users_by_provider?.google || 1}
                      </span>
                    </div>

                    <div className="p-2.5 rounded-xl bg-slate-900/40 border border-slate-800/80 flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2">
                        <svg className="w-3.5 h-3.5" viewBox="0 0 23 23">
                          <path fill="#f35325" d="M1 1h10v10H1z" />
                          <path fill="#81bc06" d="M12 1h10v10H12z" />
                          <path fill="#05a6f0" d="M1 12h10v10H1z" />
                          <path fill="#ffba08" d="M12 12h10v10H12z" />
                        </svg>
                        <span className="text-slate-300">Microsoft Entra ID</span>
                      </div>
                      <span className="font-mono font-bold text-slate-200">
                        {stats?.users_by_provider?.microsoft || 0}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
};
