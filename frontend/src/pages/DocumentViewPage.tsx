import React, { useState, useEffect } from 'react';
import {
  ChevronRight,
  Search,
  BookOpen,
  ExternalLink,
  FileText,
  Layers,
} from 'lucide-react';
import { apiService } from '../services/api';
import type { LegalDocument, LegalArticle } from '../services/api';
import { useRouter } from '../context/RouterContext';
import { OfficialPdfViewer } from '../components/OfficialPdfViewer';

export const DocumentViewPage: React.FC = () => {
  const { params, navigate } = useRouter();
  const documentId = params.id || 'lf-2025';

  const [document, setDocument] = useState<LegalDocument | null>(null);
  const [articles, setArticles] = useState<LegalArticle[]>([]);
  const [selectedArticle, setSelectedArticle] = useState<LegalArticle | null>(null);
  const [searchArticle, setSearchArticle] = useState('');
  const [viewMode, setViewMode] = useState<'pdf' | 'articles'>('pdf');

  useEffect(() => {
    fetchDoc();
  }, [documentId]);

  const fetchDoc = async () => {
    try {
      const doc = await apiService.getDocumentById(documentId);
      setDocument(doc);
      if (doc.articles && doc.articles.length > 0) {
        setArticles(doc.articles);
        setSelectedArticle(doc.articles[0]);
      }
    } catch (err) {
      console.error('Error loading document detail:', err);
    }
  };

  const filteredArticles = articles.filter(
    (a) =>
      a.article_label.toLowerCase().includes(searchArticle.toLowerCase()) ||
      a.article_number.includes(searchArticle) ||
      (a.title && a.title.toLowerCase().includes(searchArticle.toLowerCase())) ||
      a.content.toLowerCase().includes(searchArticle.toLowerCase())
  );

  return (
    <div className="w-full max-w-7xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-6 animate-fade-in">
      {/* Breadcrumbs */}
      <nav className="flex items-center gap-2 text-xs text-slate-400">
        <button
          onClick={() => navigate('/legal-library')}
          className="hover:text-emerald-400 transition-colors flex items-center gap-1 cursor-pointer"
        >
          <span>Bibliothèque juridique</span>
        </button>
        <ChevronRight className="w-3.5 h-3.5 text-slate-600" />
        {document && (
          <>
            <button
              onClick={() => navigate(`/legal-library/${document.domain_id}`)}
              className="hover:text-emerald-400 transition-colors cursor-pointer"
            >
              {document.domain_name}
            </button>
            <ChevronRight className="w-3.5 h-3.5 text-slate-600" />
          </>
        )}
        <span className="text-slate-200 font-semibold truncate max-w-xs">
          {document?.short_title || documentId}
        </span>
      </nav>

      {/* Main Document Layout Grid: Left Sidebar Info / Right PDF or Articles View */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column (Metadata + Mode selector) */}
        <div className="lg:col-span-4 space-y-4">
          {/* Document Summary Card */}
          <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-4">
            <div>
              <span className="px-2.5 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 text-[10px] font-bold">
                {document?.document_type || 'Document Officiel'}
              </span>
              <h2 className="text-lg font-bold text-white mt-2 leading-snug">
                {document?.title || documentId}
              </h2>
            </div>

            <div className="space-y-2 pt-2 border-t border-slate-800 text-xs">
              <div className="flex items-center justify-between text-slate-400">
                <span>Année fiscale :</span>
                <span className="font-semibold text-slate-200">{document?.year || '—'}</span>
              </div>
              <div className="flex items-center justify-between text-slate-400">
                <span>Articles indexés :</span>
                <span className="font-semibold text-emerald-400">{document?.article_count || articles.length}</span>
              </div>
              <div className="flex flex-col gap-1 text-slate-400">
                <span>Référence légale :</span>
                <span className="font-mono text-[11px] text-slate-300">
                  {document?.official_reference || 'JORT'}
                </span>
              </div>
            </div>
          </div>

          {/* View Mode Switcher */}
          <div className="rounded-2xl glass-panel border border-slate-800 p-3 flex gap-2">
            <button
              type="button"
              onClick={() => setViewMode('pdf')}
              className={`flex-1 flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl text-xs font-bold transition-all cursor-pointer ${
                viewMode === 'pdf'
                  ? 'bg-emerald-500 text-slate-950 shadow-glow-emerald'
                  : 'bg-slate-900/60 text-slate-400 hover:text-slate-200 border border-slate-800'
              }`}
            >
              <FileText className="w-4 h-4" />
              <span>Document PDF</span>
            </button>

            <button
              type="button"
              onClick={() => setViewMode('articles')}
              className={`flex-1 flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl text-xs font-bold transition-all cursor-pointer ${
                viewMode === 'articles'
                  ? 'bg-emerald-500 text-slate-950 shadow-glow-emerald'
                  : 'bg-slate-900/60 text-slate-400 hover:text-slate-200 border border-slate-800'
              }`}
            >
              <Layers className="w-4 h-4" />
              <span>Articles ({articles.length})</span>
            </button>
          </div>

          {/* Article Search & List (visible in articles mode) */}
          {viewMode === 'articles' && (
            <div className="rounded-2xl glass-panel border border-slate-800 p-4 space-y-3 animate-fade-in">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-slate-300 uppercase tracking-wider">
                  Articles disponibles
                </h3>
                <span className="text-[10px] text-slate-500 font-mono">
                  {filteredArticles.length} / {articles.length}
                </span>
              </div>

              <div className="relative">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="text"
                  value={searchArticle}
                  onChange={(e) => setSearchArticle(e.target.value)}
                  placeholder="Rechercher un article..."
                  className="w-full pl-8 pr-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
                />
              </div>

              <div className="space-y-1.5 max-h-[340px] overflow-y-auto pr-1">
                {filteredArticles.map((art) => {
                  const isSelected = selectedArticle?.id === art.id;
                  return (
                    <button
                      key={art.id}
                      type="button"
                      onClick={() => setSelectedArticle(art)}
                      className={`w-full flex items-center justify-between p-2.5 rounded-xl text-left text-xs transition-all cursor-pointer ${
                        isSelected
                          ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 font-bold shadow-sm'
                          : 'bg-slate-900/50 text-slate-300 border border-slate-800/80 hover:bg-slate-800/80'
                      }`}
                    >
                      <div className="min-w-0 flex-1 mr-2">
                        <span className="font-semibold">{art.article_label}</span>
                        {art.title && (
                          <p className="text-[11px] text-slate-400 truncate font-normal">
                            {art.title}
                          </p>
                        )}
                      </div>
                      <ChevronRight className={`w-3.5 h-3.5 ${isSelected ? 'text-emerald-400' : 'text-slate-600'}`} />
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Right Column: PDF Canvas Viewer or Selected Article Viewer */}
        <div className="lg:col-span-8">
          {viewMode === 'pdf' ? (
            <OfficialPdfViewer
              documentId={documentId}
              documentTitle={document?.title || 'Document PDF Officiel'}
              fileName={document?.source_file || `${documentId}.pdf`}
            />
          ) : (
            /* Articles View */
            selectedArticle ? (
              <div className="p-6 sm:p-8 rounded-2xl glass-panel border border-slate-800 space-y-6 shadow-2xl animate-fade-in">
                {/* Article Header */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-slate-800">
                  <div>
                    <div className="flex items-center gap-2 text-emerald-400 font-bold text-xs">
                      <BookOpen className="w-4 h-4" />
                      <span>{document?.short_title}</span>
                    </div>
                    <h3 className="text-xl sm:text-2xl font-extrabold text-white mt-1">
                      {selectedArticle.article_label}
                    </h3>
                    {selectedArticle.title && (
                      <p className="text-xs sm:text-sm font-semibold text-slate-300 mt-1">
                        {selectedArticle.title}
                      </p>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={() => navigate(`/article/${selectedArticle.id}`)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-emerald-400 hover:text-emerald-300 transition-colors shrink-0 cursor-pointer self-start sm:self-center"
                  >
                    <span>Plein écran</span>
                    <ExternalLink className="w-3.5 h-3.5" />
                  </button>
                </div>

                {/* Article Text Content */}
                <div className="space-y-4 text-slate-100 text-xs sm:text-sm leading-relaxed p-4 rounded-xl bg-slate-900/60 border border-slate-800/80">
                  <p className="whitespace-pre-line leading-loose">
                    {selectedArticle.content}
                  </p>
                </div>

                {/* References & Tags Footer */}
                <div className="space-y-3 pt-2">
                  {selectedArticle.references && selectedArticle.references.length > 0 && (
                    <div className="p-3 rounded-xl bg-slate-900/80 border border-slate-800 text-xs space-y-1">
                      <span className="font-semibold text-slate-300">Référence légale officielle :</span>
                      <p className="text-slate-400 font-mono text-[11px]">
                        {selectedArticle.references[0]}
                      </p>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <span className="text-[11px] text-slate-500">Mots-clés :</span>
                    {selectedArticle.tags?.map((tag, idx) => (
                      <span
                        key={idx}
                        className="px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-[10px] font-medium text-emerald-400"
                      >
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <div className="p-12 rounded-2xl glass-panel border border-slate-800 text-center text-slate-500 text-sm">
                Sélectionnez un article dans le panneau de gauche pour en afficher le texte intégral.
              </div>
            )
          )}
        </div>
      </div>
    </div>
  );
};
