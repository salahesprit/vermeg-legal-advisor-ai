import { useState, useEffect } from 'react';
import { AuthProvider } from './context/AuthContext';
import { ThemeProvider } from './context/ThemeContext';
import { RouterProvider, useRouter } from './context/RouterContext';
import { Header } from './components/Header';
import { Sidebar } from './components/Sidebar';
import { apiService } from './services/api';
import type { HealthResponse } from './services/api';

// Pages
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import { DashboardPage } from './pages/DashboardPage';
import { LegalLibraryPage } from './pages/LegalLibraryPage';
import { DomainDocumentsPage } from './pages/DomainDocumentsPage';
import { DocumentViewPage } from './pages/DocumentViewPage';
import { ArticleViewPage } from './pages/ArticleViewPage';
import { HistoryPage } from './pages/HistoryPage';
import { ProfilePage } from './pages/ProfilePage';
import { SettingsPage } from './pages/SettingsPage';
import { AdminLoginPage } from './pages/AdminLoginPage';
import { AdminDashboardPage } from './pages/AdminDashboardPage';
import { PipelineInspectorPage } from './pages/PipelineInspectorPage';

function AppRoutes() {
  const { path, navigate } = useRouter();

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [isLoadingHealth, setIsLoadingHealth] = useState(false);
  const [isMobileSidebarOpen, setIsMobileSidebarOpen] = useState(false);

  useEffect(() => {
    fetchHealth();
  }, []);

  const fetchHealth = async () => {
    setIsLoadingHealth(true);
    try {
      const data = await apiService.getHealth();
      setHealth(data);
    } catch (err) {
      console.warn('Health check unavailable:', err);
    } finally {
      setIsLoadingHealth(false);
    }
  };

  // Route Handling
  // 1. Auth routes (No Sidebar / Header)
  if (path === '/login') {
    return <LoginPage />;
  }
  if (path === '/register') {
    return <RegisterPage />;
  }
  if (path === '/admin/login') {
    return <AdminLoginPage />;
  }
  if (path === '/admin/dashboard') {
    return <AdminDashboardPage />;
  }

  // 2. Main Authenticated App Layout (Header + Sidebar + Content)
  const renderCurrentPage = () => {
    if (path === '/legal-library') {
      return <LegalLibraryPage />;
    }
    if (path.startsWith('/legal-library/')) {
      return <DomainDocumentsPage />;
    }
    if (path.startsWith('/document/')) {
      return <DocumentViewPage />;
    }
    if (path.startsWith('/article/')) {
      return <ArticleViewPage />;
    }
    if (path === '/history') {
      return <HistoryPage />;
    }
    if (path === '/profile') {
      return <ProfilePage />;
    }
    if (path === '/settings') {
      return <SettingsPage />;
    }
    if (path === '/test-pipeline' || path === '/diagnostics') {
      return <PipelineInspectorPage />;
    }
    // Default: Dashboard
    return <DashboardPage />;
  };

  return (
    <div className="min-h-screen flex bg-slate-950 text-slate-100 relative">
      {/* Dynamic Background Mesh Gradients */}
      <div className="fixed inset-0 pointer-events-none z-0 overflow-hidden">
        <div className="absolute -top-40 -left-40 w-96 h-96 bg-emerald-500/10 rounded-full blur-3xl" />
        <div className="absolute top-1/3 -right-40 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl" />
        <div className="absolute -bottom-40 left-1/3 w-96 h-96 bg-teal-500/10 rounded-full blur-3xl" />
      </div>

      {/* Sidebar for Desktop & Drawer for Mobile */}
      <Sidebar
        isOpen={isMobileSidebarOpen}
        onClose={() => setIsMobileSidebarOpen(false)}
        onNewQuestion={() => {
          navigate('/dashboard');
        }}
      />

      {/* Main Content Area offset by Sidebar width on desktop */}
      <div className="flex-1 flex flex-col min-w-0 lg:pl-64 z-10">
        {/* Top Header */}
        <Header
          health={health}
          isLoadingHealth={isLoadingHealth}
          onRefreshHealth={fetchHealth}
          onToggleMobileSidebar={() => setIsMobileSidebarOpen(true)}
        />

        {/* Page Content */}
        <main className="flex-1 pb-16">
          {renderCurrentPage()}
        </main>

        {/* Footer */}
        <footer className="border-t border-slate-900 bg-slate-950/90 py-5 text-center text-xs text-slate-500">
          <div className="max-w-7xl mx-auto px-4 flex flex-col sm:flex-row items-center justify-between gap-2">
            <span>© 2026 VERMEG • Legal Advisor AI — Assistant Juridique & Fiscal Tunisien</span>
            <span className="text-slate-400">
              Corpus officiel validé • Ministral 8B & FastEmbed
            </span>
          </div>
        </footer>
      </div>
    </div>
  );
}

export function App() {
  return (
    <AuthProvider>
      <ThemeProvider>
        <RouterProvider>
          <AppRoutes />
        </RouterProvider>
      </ThemeProvider>
    </AuthProvider>
  );
}

export default App;
