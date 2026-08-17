import React, { useState, useEffect } from 'react';
import {
  ArrowLeft,
  ChevronRight,
  Star,
  Copy,
  Check,
} from 'lucide-react';
import { apiService } from '../services/api';
import type { LegalArticle } from '../services/api';
import { useRouter } from '../context/RouterContext';

export const ArticleViewPage: React.FC = () => {
  const { params, navigate } = useRouter();
  const articleId = params.id || 'lf-2025_art-28';

  const [article, setArticle] = useState<LegalArticle | null>(null);
  const [activeTab, setActiveTab] = useState<'text' | 'info'>('text');
  const [isFavorite, setIsFavorite] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    fetchArticle();
  }, [articleId]);

  const fetchArticle = async () => {
    try {
      const art = await apiService.getArticleById(articleId);
      setArticle(art);
    } catch (err) {
      console.error('Error fetching article:', err);
    }
  };

  const handleCopy = () => {
    if (!article) return;
    const textToCopy = `${article.document_title} — ${article.article_label}\n\n${article.content}\n\nRéférence : ${article.references?.[0] || 'JORT'}`;
    navigator.clipboard.writeText(textToCopy);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="w-full max-w-5xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-6 animate-fade-in">
      {/* Breadcrumb Navigation */}
      <nav className="flex items-center gap-2 text-xs text-slate-400">
        <button
          onClick={() => navigate('/legal-library')}
          className="hover:text-emerald-400 transition-colors cursor-pointer"
        >
          Bibliothèque juridique
        </button>
        <ChevronRight className="w-3.5 h-3.5 text-slate-600" />
        {article && (
          <>
            <button
              onClick={() => navigate(`/document/${article.document_id}`)}
              className="hover:text-emerald-400 transition-colors cursor-pointer truncate max-w-[200px]"
            >
              {article.document_title}
            </button>
            <ChevronRight className="w-3.5 h-3.5 text-slate-600" />
          </>
        )}
        <span className="text-slate-200 font-semibold">{article?.article_label || 'Article'}</span>
      </nav>

      {/* Main Layout Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Side Metadata Panel */}
        <div className="lg:col-span-4 p-5 rounded-2xl glass-panel border border-slate-800 space-y-4">
          <div>
            <span className="text-xs font-bold text-emerald-400 uppercase tracking-wider">
              Document source
            </span>
            <h3 className="text-lg font-bold text-white mt-1 leading-snug">
              {article?.document_title || 'Loi de finances'}
            </h3>
          </div>

          <div className="space-y-2.5 pt-2 border-t border-slate-800 text-xs">
            <div className="flex items-center justify-between text-slate-400">
              <span>Année :</span>
              <span className="font-semibold text-slate-200">{article?.year || '2025'}</span>
            </div>
            <div className="flex items-center justify-between text-slate-400">
              <span>Domaine :</span>
              <span className="font-semibold text-emerald-400 uppercase text-[10px]">
                {article?.legal_domain || 'Fiscalité'}
              </span>
            </div>
            <div className="flex flex-col gap-1 text-slate-400">
              <span>Référence légale :</span>
              <span className="font-mono text-[11px] text-slate-300">
                {article?.references?.[0] || 'Journal Officiel de la République Tunisienne'}
              </span>
            </div>
          </div>

          <div className="pt-2">
            <button
              type="button"
              onClick={() => {
                if (article?.document_id) {
                  navigate(`/document/${article.document_id}`);
                } else {
                  navigate('/legal-library');
                }
              }}
              className="w-full flex items-center justify-center gap-2 py-2.5 px-3 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-300 hover:text-white border border-slate-800 text-xs font-semibold transition-colors cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Retour aux articles</span>
            </button>
          </div>
        </div>

        {/* Right Side Main Article Content */}
        <div className="lg:col-span-8 p-6 sm:p-8 rounded-2xl glass-panel border border-slate-800 shadow-2xl space-y-6">
          {/* Header Actions */}
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-slate-800">
            <div>
              <div className="flex items-center gap-2 text-xs font-semibold text-slate-400">
                <span>Référence :</span>
                <span className="text-slate-300 font-mono">{article?.references?.[0] || article?.article_label}</span>
              </div>
              <h2 className="text-2xl font-extrabold text-white mt-1">
                {article?.article_label || 'Article'}
              </h2>
              {article?.title && (
                <p className="text-sm font-semibold text-emerald-400 mt-1">
                  {article.title}
                </p>
              )}
            </div>

            {/* Quick action buttons */}
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setIsFavorite(!isFavorite)}
                className={`p-2 rounded-xl border transition-colors cursor-pointer ${
                  isFavorite
                    ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                    : 'bg-slate-900 text-slate-400 hover:text-amber-400 border-slate-800'
                }`}
                title="Ajouter aux favoris"
              >
                <Star className={`w-4 h-4 ${isFavorite ? 'fill-amber-400 text-amber-400' : ''}`} />
              </button>

              <button
                type="button"
                onClick={handleCopy}
                className="p-2 rounded-xl bg-slate-900 text-slate-400 hover:text-emerald-400 border border-slate-800 transition-colors cursor-pointer"
                title="Copier le texte de l'article"
              >
                {copied ? <Check className="w-4 h-4 text-emerald-400" /> : <Copy className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {/* Navigation Tabs */}
          <div className="flex items-center gap-2 border-b border-slate-800 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab('text')}
              className={`pb-2.5 px-3 font-semibold border-b-2 transition-all cursor-pointer ${
                activeTab === 'text'
                  ? 'border-emerald-400 text-emerald-400'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              Texte officiel
            </button>
            <button
              type="button"
              onClick={() => setActiveTab('info')}
              className={`pb-2.5 px-3 font-semibold border-b-2 transition-all cursor-pointer ${
                activeTab === 'info'
                  ? 'border-emerald-400 text-emerald-400'
                  : 'border-transparent text-slate-400 hover:text-slate-200'
              }`}
            >
              Informations & Métadonnées
            </button>
          </div>

          {/* Tab 1: Texte intégral */}
          {activeTab === 'text' && (
            <div className="space-y-6 animate-fade-in">
              <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800/80 text-slate-100 text-sm leading-relaxed whitespace-pre-line">
                {article?.content}
              </div>

              {article?.references && article.references.length > 0 && (
                <div className="p-4 rounded-xl bg-slate-900/50 border border-slate-800 text-xs text-slate-400 space-y-1">
                  <span className="font-semibold text-slate-300">Source et ancrage juridique :</span>
                  <p className="font-mono text-[11px] text-slate-300">
                    {article.references[0]}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Informations & Métadonnées */}
          {activeTab === 'info' && (
            <div className="space-y-4 text-xs animate-fade-in">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800">
                  <span className="text-slate-400 block mb-1">Domaine d'application :</span>
                  <span className="font-semibold text-slate-200">{article?.legal_domain || 'Fiscalité'}</span>
                </div>
                <div className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800">
                  <span className="text-slate-400 block mb-1">Thématique :</span>
                  <span className="font-semibold text-slate-200">{article?.legal_topic || 'Général'}</span>
                </div>
              </div>

              <div className="p-4 rounded-xl bg-slate-900/70 border border-slate-800 space-y-2">
                <span className="text-slate-400 font-semibold block">Tags d'indexation vectorielle :</span>
                <div className="flex flex-wrap gap-1.5">
                  {article?.tags?.map((tag, i) => (
                    <span
                      key={i}
                      className="px-2.5 py-1 rounded-md bg-slate-800 border border-slate-700 text-emerald-400 font-mono text-[11px]"
                    >
                      #{tag}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
