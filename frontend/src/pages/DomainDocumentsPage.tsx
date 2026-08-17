import React, { useState, useEffect } from 'react';
import {
  ChevronRight,
  Search,
  SlidersHorizontal,
  FileText,
  ArrowLeft,
  Eye,
} from 'lucide-react';
import { apiService } from '../services/api';
import type { LegalDocument, LegalDomain } from '../services/api';
import { useRouter } from '../context/RouterContext';

export const DomainDocumentsPage: React.FC = () => {
  const { params, navigate } = useRouter();
  const domainId = params.domain || 'finance';

  const [domain, setDomain] = useState<LegalDomain | null>(null);
  const [documents, setDocuments] = useState<LegalDocument[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedYear, setSelectedYear] = useState<string>('all');
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    fetchData();
  }, [domainId]);

  const fetchData = async () => {
    setIsLoading(true);
    try {
      const allDomains = await apiService.getDomains();
      const current = allDomains.find((d) => d.id === domainId) || null;
      setDomain(current);

      const docs = await apiService.getDocuments(domainId);
      setDocuments(docs);
    } catch (err) {
      console.error('Error loading domain documents:', err);
    } finally {
      setIsLoading(false);
    }
  };

  const years = Array.from(new Set(documents.map((d) => d.year).filter(Boolean))).sort((a, b) => (b as number) - (a as number));

  const filteredDocs = documents.filter((doc) => {
    const matchesSearch =
      doc.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      doc.short_title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (doc.official_reference && doc.official_reference.toLowerCase().includes(searchQuery.toLowerCase()));

    const matchesYear = selectedYear === 'all' || doc.year === parseInt(selectedYear);

    return matchesSearch && matchesYear;
  });

  return (
    <div className="w-full max-w-5xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-6 animate-fade-in">
      {/* Breadcrumb Navigation */}
      <nav className="flex items-center gap-2 text-xs text-slate-400">
        <button
          onClick={() => navigate('/legal-library')}
          className="hover:text-emerald-400 transition-colors flex items-center gap-1 cursor-pointer"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Bibliothèque juridique</span>
        </button>
        <ChevronRight className="w-3.5 h-3.5 text-slate-600" />
        <span className="text-slate-200 font-semibold">{domain?.name || 'Domaine'}</span>
      </nav>

      {/* Header Info */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-800/80">
        <div>
          <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
            {domain?.name || 'Textes juridiques'}
          </h2>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            {domain?.description || 'Liste des textes juridiques et fiscaux tunisiens disponibles.'}
          </p>
        </div>
        <span className="px-3 py-1.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-xs font-semibold self-start sm:self-center">
          {documents.length} document{documents.length > 1 ? 's' : ''} indexé{documents.length > 1 ? 's' : ''}
        </span>
      </div>

      {/* Search & Year Filters Bar */}
      <div className="flex flex-col sm:flex-row items-center justify-between gap-3 p-3 rounded-2xl glass-panel border border-slate-800">
        {/* Search */}
        <div className="relative w-full sm:flex-1">
          <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-2.5" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Rechercher une loi, un décret ou une référence..."
            className="w-full pl-9 pr-3.5 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
          />
        </div>

        {/* Year Dropdown */}
        {years.length > 0 && (
          <div className="flex items-center gap-2 w-full sm:w-auto">
            <SlidersHorizontal className="w-3.5 h-3.5 text-slate-400" />
            <select
              value={selectedYear}
              onChange={(e) => setSelectedYear(e.target.value)}
              className="px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200 focus:outline-none focus:border-emerald-500 cursor-pointer"
            >
              <option value="all">Toutes les années</option>
              {years.map((yr) => (
                <option key={yr as number} value={yr as number}>
                  Année {yr}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Documents Table / Card List */}
      <div className="rounded-2xl glass-panel border border-slate-800 overflow-hidden shadow-xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs text-slate-300">
            <thead className="bg-slate-900/90 text-slate-400 uppercase text-[10px] tracking-wider border-b border-slate-800">
              <tr>
                <th className="py-3.5 px-4 font-semibold">Titre du document</th>
                <th className="py-3.5 px-4 font-semibold">Année</th>
                <th className="py-3.5 px-4 font-semibold">Type</th>
                <th className="py-3.5 px-4 font-semibold">Référence</th>
                <th className="py-3.5 px-4 font-semibold text-center">Articles</th>
                <th className="py-3.5 px-4 font-semibold text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {filteredDocs.map((doc) => (
                <tr
                  key={doc.id}
                  className="hover:bg-slate-900/50 transition-colors group cursor-pointer"
                  onClick={() => navigate(`/document/${doc.id}`)}
                >
                  <td className="py-4 px-4 font-semibold text-slate-100 group-hover:text-emerald-300 transition-colors">
                    <div className="flex items-center gap-2.5">
                      <div className="p-2 rounded-lg bg-emerald-500/10 text-emerald-400 shrink-0">
                        <FileText className="w-4 h-4" />
                      </div>
                      <div>
                        <span>{doc.short_title}</span>
                        {doc.description && (
                          <p className="text-[10px] text-slate-500 line-clamp-1 font-normal mt-0.5">
                            {doc.description}
                          </p>
                        )}
                      </div>
                    </div>
                  </td>
                  <td className="py-4 px-4 font-mono text-slate-300">
                    {doc.year || '—'}
                  </td>
                  <td className="py-4 px-4">
                    <span className="px-2 py-0.5 rounded-md bg-slate-800 text-slate-300 text-[10px] font-medium">
                      {doc.document_type}
                    </span>
                  </td>
                  <td className="py-4 px-4 text-slate-400 font-mono text-[11px]">
                    {doc.official_reference || 'JORT'}
                  </td>
                  <td className="py-4 px-4 text-center font-semibold text-emerald-400">
                    {doc.article_count}
                  </td>
                  <td className="py-4 px-4 text-right">
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        navigate(`/document/${doc.id}`);
                      }}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-300 hover:text-emerald-200 border border-emerald-500/30 text-xs font-semibold transition-all cursor-pointer"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>Consulter</span>
                    </button>
                  </td>
                </tr>
              ))}

              {filteredDocs.length === 0 && !isLoading && (
                <tr>
                  <td colSpan={6} className="py-8 text-center text-slate-500 text-xs">
                    Aucun document trouvé pour cette recherche.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
