import React, { useState, useEffect } from 'react';
import {
  Landmark,
  TrendingUp,
  ArrowLeftRight,
  Building2,
  ScrollText,
  FileText,
  LibraryBig,
  ArrowRight,
  BookOpen,
  Search,
} from 'lucide-react';
import { apiService } from '../services/api';
import type { LegalDomain } from '../services/api';
import { useRouter } from '../context/RouterContext';

export const LegalLibraryPage: React.FC = () => {
  const { navigate } = useRouter();
  const [domains, setDomains] = useState<LegalDomain[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    fetchDomains();
  }, []);

  const fetchDomains = async () => {
    setIsLoading(true);
    try {
      const data = await apiService.getDomains();
      setDomains(data);
    } catch (err) {
      console.error('Error fetching domains:', err);
    } finally {
      setIsLoading(false);
    }
  };

  const getLucideIcon = (iconName: string) => {
    switch (iconName) {
      case 'Landmark':
        return Landmark;
      case 'TrendingUp':
        return TrendingUp;
      case 'ArrowLeftRight':
        return ArrowLeftRight;
      case 'Building2':
        return Building2;
      case 'ScrollText':
        return ScrollText;
      case 'FileText':
        return FileText;
      case 'LibraryBig':
      default:
        return LibraryBig;
    }
  };

  const filteredDomains = domains.filter((d) =>
    d.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
    d.description.toLowerCase().includes(searchQuery.toLowerCase()) ||
    d.tags.some((t) => t.toLowerCase().includes(searchQuery.toLowerCase()))
  );

  return (
    <div className="w-full max-w-5xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-8 animate-fade-in">
      {/* Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-800/80">
        <div>
          <div className="flex items-center gap-2 text-emerald-400 font-bold text-xs uppercase tracking-wider mb-1">
            <BookOpen className="w-4 h-4" />
            <span>Corpus Juridique Tunisien</span>
          </div>
          <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
            Bibliothèque juridique
          </h2>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            Consultez les textes juridiques disponibles dans votre espace.
          </p>
        </div>

        {/* Search in library */}
        <div className="relative w-full sm:w-72">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Rechercher une catégorie..."
            className="w-full pl-9 pr-3.5 py-2 rounded-xl bg-slate-900/90 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
          />
        </div>
      </div>

      {/* Categories Grid - 7 Distinct Domains */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {filteredDomains.map((domain) => {
          const Icon = getLucideIcon(domain.icon);

          return (
            <div
              key={domain.id}
              onClick={() => navigate(`/legal-library/${domain.id}`)}
              className="group p-6 rounded-2xl glass-panel glass-panel-hover border border-slate-800/80 cursor-pointer flex flex-col justify-between transition-all duration-300 relative overflow-hidden"
            >
              <div className="space-y-4">
                {/* Icon & Count Badge */}
                <div className="flex items-start justify-between">
                  <div className="p-3 rounded-2xl bg-emerald-500/10 text-emerald-400 group-hover:scale-110 group-hover:bg-emerald-500/20 transition-all">
                    <Icon className="w-6 h-6" />
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-xs font-semibold text-slate-300 group-hover:text-emerald-400 group-hover:border-emerald-500/30 transition-colors">
                    {domain.document_count} document{domain.document_count > 1 ? 's' : ''}
                  </span>
                </div>

                {/* Title & Description */}
                <div>
                  <h3 className="text-lg font-bold text-white group-hover:text-emerald-300 transition-colors">
                    {domain.name}
                  </h3>
                  <p className="text-xs text-slate-400 mt-2 leading-relaxed line-clamp-2">
                    {domain.description}
                  </p>
                </div>

                {/* Tags */}
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {domain.tags.slice(0, 3).map((tag, idx) => (
                    <span
                      key={idx}
                      className="px-2 py-0.5 rounded-md bg-slate-900/60 border border-slate-800 text-[10px] text-slate-400 font-medium"
                    >
                      {tag}
                    </span>
                  ))}
                  {domain.tags.length > 3 && (
                    <span className="text-[10px] text-slate-500 py-0.5">
                      +{domain.tags.length - 3}
                    </span>
                  )}
                </div>
              </div>

              {/* Card Footer Action Link */}
              <div className="mt-6 pt-4 border-t border-slate-800/60 flex items-center justify-between text-xs font-semibold text-emerald-400 group-hover:text-emerald-300">
                <span>Consulter les documents</span>
                <ArrowRight className="w-4 h-4 group-hover:translate-x-1 transition-transform" />
              </div>
            </div>
          );
        })}
      </div>

      {isLoading && (
        <div className="text-center py-12 text-slate-500 text-sm animate-pulse">
          Chargement de la bibliothèque juridique...
        </div>
      )}
    </div>
  );
};
