import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';

interface RouterContextType {
  path: string;
  navigate: (to: string) => void;
  params: Record<string, string>;
}

const RouterContext = createContext<RouterContextType | undefined>(undefined);

export const RouterProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [path, setPath] = useState<string>(() => {
    return window.location.pathname || '/dashboard';
  });

  const navigate = useCallback((to: string) => {
    if (window.location.pathname !== to) {
      window.history.pushState({}, '', to);
    }
    setPath(to);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }, []);

  useEffect(() => {
    const handlePopState = () => {
      setPath(window.location.pathname || '/dashboard');
    };

    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  // Simple route param extractor
  const getParams = useCallback((): Record<string, string> => {
    const params: Record<string, string> = {};
    const segments = path.split('/').filter(Boolean);

    // /legal-library/:domain
    if (segments[0] === 'legal-library' && segments[1]) {
      params.domain = segments[1];
    }
    // /document/:id
    if (segments[0] === 'document' && segments[1]) {
      params.id = segments[1];
    }
    // /article/:id
    if (segments[0] === 'article' && segments[1]) {
      params.id = segments[1];
    }

    return params;
  }, [path]);

  return (
    <RouterContext.Provider value={{ path, navigate, params: getParams() }}>
      {children}
    </RouterContext.Provider>
  );
};

export const useRouter = (): RouterContextType => {
  const context = useContext(RouterContext);
  if (!context) {
    throw new Error('useRouter must be used within a RouterProvider');
  }
  return context;
};
