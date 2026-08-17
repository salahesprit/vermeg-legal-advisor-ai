import React from 'react';
import {
  PlusCircle,
  LayoutDashboard,
  BookOpen,
  History,
  Star,
  User,
  Settings,
  HelpCircle,
  LogOut,
  Shield,
  X,
  Terminal,
} from 'lucide-react';
import { useRouter } from '../context/RouterContext';
import { useAuth } from '../context/AuthContext';
import { VermegLogo } from './VermegLogo';

interface SidebarProps {
  isOpen?: boolean;
  onClose?: () => void;
  onNewQuestion?: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  isOpen = true,
  onClose,
  onNewQuestion,
}) => {
  const { path, navigate } = useRouter();
  const { user, isAdmin, logout } = useAuth();

  const handleNav = (targetPath: string) => {
    navigate(targetPath);
    if (onClose) onClose();
  };

  const navItems = [
    { label: 'Tableau de bord', path: '/dashboard', icon: LayoutDashboard },
    { label: 'Bibliothèque juridique', path: '/legal-library', icon: BookOpen },
    ...(isAdmin
      ? [{ label: 'Inspecteur Pipeline (--verbose)', path: '/test-pipeline', icon: Terminal, adminOnly: true }]
      : []),
    { label: 'Historique', path: '/history', icon: History },
    { label: 'Favoris', path: '/legal-library', icon: Star },
    { label: 'Profil', path: '/profile', icon: User },
    { label: 'Paramètres', path: '/settings', icon: Settings },
    { label: 'Aide & Support', path: '/settings', icon: HelpCircle },
  ];

  return (
    <>
      {/* Mobile Backdrop */}
      {isOpen && onClose && (
        <div
          onClick={onClose}
          className="fixed inset-0 z-40 bg-slate-950/80 backdrop-blur-sm lg:hidden transition-opacity"
        />
      )}

      {/* Sidebar Container */}
      <aside
        className={`fixed top-0 bottom-0 left-0 z-50 w-64 bg-slate-950/95 border-r border-slate-800/80 flex flex-col transition-transform duration-300 ease-in-out lg:translate-x-0 ${
          isOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Brand Header with Official /vermeg Logo */}
        <div className="p-5 border-b border-slate-800/80 flex items-center justify-between">
          <div className="space-y-1">
            <VermegLogo size="sm" />
            <span className="text-[11px] font-bold text-slate-300 block tracking-wide">
              Legal Advisor AI
            </span>
          </div>

          {onClose && (
            <button
              onClick={onClose}
              className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 lg:hidden"
            >
              <X className="w-5 h-5" />
            </button>
          )}
        </div>

        {/* Action Button: Nouvelle question */}
        <div className="p-4 pb-2">
          <button
            type="button"
            onClick={() => {
              if (onNewQuestion) {
                onNewQuestion();
              }
              handleNav('/dashboard');
            }}
            className="w-full flex items-center justify-center gap-2.5 py-3 px-4 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 hover:from-emerald-400 hover:to-teal-500 text-slate-950 font-bold text-xs tracking-wide shadow-md hover:shadow-glow-emerald transition-all duration-200 cursor-pointer"
          >
            <PlusCircle className="w-4 h-4 text-slate-950" />
            <span>Nouvelle question</span>
          </button>
        </div>

        {/* Navigation Items */}
        <nav className="flex-1 overflow-y-auto px-3 py-2 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive =
              path === item.path ||
              (item.path === '/legal-library' && path.startsWith('/legal-library')) ||
              (item.path === '/legal-library' && path.startsWith('/document')) ||
              (item.path === '/legal-library' && path.startsWith('/article'));

            return (
              <button
                key={item.label}
                onClick={() => handleNav(item.path)}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-medium transition-all text-left cursor-pointer ${
                  isActive
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-semibold shadow-sm'
                    : 'text-slate-400 hover:text-slate-100 hover:bg-slate-900/80 border border-transparent'
                }`}
              >
                <Icon className={`w-4 h-4 ${isActive ? 'text-emerald-400' : 'text-slate-400'}`} />
                <span>{item.label}</span>
              </button>
            );
          })}

          {/* Admin link if user is admin */}
          {isAdmin && (
            <div className="pt-3 mt-2 border-t border-slate-800/60">
              <button
                onClick={() => handleNav('/admin/dashboard')}
                className={`w-full flex items-center gap-3 px-3.5 py-2.5 rounded-xl text-xs font-semibold transition-all text-left cursor-pointer ${
                  path.startsWith('/admin')
                    ? 'bg-amber-500/15 text-amber-300 border border-amber-500/30 font-semibold'
                    : 'text-amber-400/80 hover:text-amber-300 hover:bg-amber-500/10'
                }`}
              >
                <Shield className="w-4 h-4 text-amber-400" />
                <span>Console Admin</span>
              </button>
            </div>
          )}
        </nav>

        {/* User Card & Logout Footer */}
        <div className="p-3 border-t border-slate-800/80 bg-slate-950">
          {user && (
            <div
              onClick={() => handleNav('/profile')}
              className="flex items-center gap-3 p-2 rounded-xl hover:bg-slate-900 cursor-pointer transition-colors mb-1"
            >
              <div className="w-8 h-8 rounded-full bg-gradient-to-tr from-emerald-600 to-teal-500 flex items-center justify-center text-xs font-bold text-white shadow-sm shrink-0">
                {user.name.slice(0, 2).toUpperCase()}
              </div>
              <div className="flex-1 min-w-0">
                <p className="text-xs font-semibold text-slate-200 truncate">{user.name}</p>
                <p className="text-[10px] text-slate-500 truncate">{user.email}</p>
              </div>
            </div>
          )}

          <button
            type="button"
            onClick={() => {
              logout();
              navigate('/login');
            }}
            className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-xs font-medium text-slate-400 hover:text-rose-400 hover:bg-rose-950/20 transition-colors cursor-pointer"
          >
            <LogOut className="w-4 h-4 text-rose-400" />
            <span>Déconnexion</span>
          </button>
        </div>
      </aside>
    </>
  );
};
