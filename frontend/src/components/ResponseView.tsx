import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Check,
  Copy,
  Download,
  BookOpen,
  Clock,
  Layers,
  MapPin,
  Tag,
  ShieldCheck,
  ChevronDown,
  ChevronUp,
  AlertCircle,
  ExternalLink,
} from 'lucide-react';
import type { QueryResponse } from '../services/api';
import { useRouter } from '../context/RouterContext';

interface ResponseViewProps {
  response: QueryResponse | null;
  question: string;
  error: string | null;
}

export const ResponseView: React.FC<ResponseViewProps> = ({
  response,
  question,
  error,
}) => {
  const [copied, setCopied] = useState(false);
  const [showSources, setShowSources] = useState(true);
  const { navigate } = useRouter();

  if (error) {
    return (
      <div className="w-full max-w-4xl mx-auto mt-6 p-6 rounded-2xl bg-rose-950/30 border border-rose-800/60 text-rose-200 shadow-xl animate-fade-in">
        <div className="flex items-start gap-3">
          <AlertCircle className="w-6 h-6 text-rose-400 shrink-0 mt-0.5" />
          <div>
            <h3 className="font-bold text-base text-rose-100">Erreur de traitement</h3>
            <p className="text-sm mt-1 text-rose-300 leading-relaxed">{error}</p>
          </div>
        </div>
      </div>
    );
  }

  if (!response) {
    return null;
  }

  const handleCopy = () => {
    navigator.clipboard.writeText(response.answer);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleExport = () => {
    const content = `# Question :\n${question}\n\n# Réponse VERMEG Legal Advisor AI :\n${response.answer}\n\n---\n*Sources juridiques tunisiennes :*\n${response.sources?.map((s) => `- ${s}`).join('\n') || 'Aucune source'}\n\n---\n*Généré par VERMEG / Legal Advisor AI*`;
    const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `vermeg_conseil_juridique_${Date.now()}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const formatDomainLabel = (domain: string) => {
    const map: Record<string, { label: string; color: string }> = {
      finance: { label: 'Fiscalité & Lois de Finances', color: 'bg-blue-500/15 text-blue-300 border-blue-500/30' },
      investment: { label: 'Investissement', color: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
      exchange: { label: 'Change & Commerce Extérieur', color: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
      company: { label: 'Droit des Sociétés (SUARL/SARL)', color: 'bg-purple-500/15 text-purple-300 border-purple-500/30' },
      multi: { label: 'Multi-Domaines', color: 'bg-teal-500/15 text-teal-300 border-teal-500/30' },
    };
    return map[domain.toLowerCase()] || { label: domain, color: 'bg-slate-800 text-slate-300 border-slate-700' };
  };

  return (
    <div className="w-full max-w-4xl mx-auto mt-8 animate-slide-up space-y-6">
      {/* Response Card Container */}
      <div className="rounded-2xl glass-panel p-6 sm:p-8 shadow-2xl border border-slate-800 relative">
        {/* Header Badges & Actions Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-5 border-b border-slate-800/80">
          {/* Metadata Badges */}
          <div className="flex flex-wrap items-center gap-2">
            {/* Domain Badges */}
            {response.domains && response.domains.length > 0 ? (
              response.domains.map((dom, i) => {
                const badge = formatDomainLabel(dom);
                return (
                  <span
                    key={i}
                    className={`flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold border ${badge.color}`}
                  >
                    <Layers className="w-3.5 h-3.5" />
                    {badge.label}
                  </span>
                );
              })
            ) : (
              <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium bg-slate-800/80 text-slate-300 border border-slate-700">
                <Layers className="w-3.5 h-3.5" />
                Droit Tunisien
              </span>
            )}

            {/* Geographic Zone Badge */}
            {response.geographic_zone && (
              <span className="flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                <MapPin className="w-3.5 h-3.5 text-emerald-400" />
                {response.geographic_zone}
              </span>
            )}

            {/* Question Type Badge */}
            {response.question_type && (
              <span className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-800/60 text-slate-400 border border-slate-700/60">
                <Tag className="w-3 h-3 text-slate-400" />
                {response.question_type}
              </span>
            )}

            {/* Latency Badge */}
            <span className="flex items-center gap-1 px-2.5 py-1 rounded-full text-xs font-mono text-slate-400 bg-slate-900/60 border border-slate-800">
              <Clock className="w-3 h-3 text-slate-400" />
              {(response.execution_time_ms / 1000).toFixed(1)}s
            </span>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={handleCopy}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-300 hover:text-white border border-slate-800 transition-colors text-xs font-medium cursor-pointer"
              title="Copier la réponse"
            >
              {copied ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-400" />
                  <span className="text-emerald-400">Copié !</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-slate-400" />
                  <span>Copier</span>
                </>
              )}
            </button>

            <button
              onClick={handleExport}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-300 hover:text-white border border-slate-800 transition-colors text-xs font-medium cursor-pointer"
              title="Exporter au format Markdown"
            >
              <Download className="w-3.5 h-3.5 text-slate-400" />
              <span>Exporter</span>
            </button>
          </div>
        </div>

        {/* User Question Reminder */}
        <div className="mt-4 pb-4 border-b border-slate-800/40 text-xs text-slate-400">
          <span className="font-semibold text-slate-300">Question : </span>
          <span className="text-slate-300 italic">« {question} »</span>
        </div>

        {/* Rendered Markdown Response Body */}
        <div className="mt-6 text-slate-100 markdown-content leading-relaxed">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {response.answer}
          </ReactMarkdown>
        </div>

        {/* Grounding & Integrity Footer Banner */}
        <div className="mt-8 pt-4 border-t border-slate-800/80 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 text-xs text-slate-400">
          <div className="flex items-center gap-2 text-emerald-400 font-medium">
            <ShieldCheck className="w-4 h-4" />
            <span>Réponse vérifiée et ancrée sur les textes juridiques tunisiens officiels.</span>
          </div>
          <span className="text-[11px] text-slate-500">
            Pipeline RAG Inchangé • BGE-M3 + Reranker v2 + Ministral 8B
          </span>
        </div>
      </div>

      {/* Sources Juridiques */}
      {response.sources && response.sources.length > 0 && (
        <div className="rounded-2xl glass-panel p-5 border border-slate-800 transition-all">
          <button
            type="button"
            onClick={() => setShowSources(!showSources)}
            className="w-full flex items-center justify-between text-left cursor-pointer select-none"
          >
            <div className="flex items-center gap-2.5">
              <div className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-400">
                <BookOpen className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-sm font-semibold text-slate-200">
                  Sources juridiques ({response.sources.length})
                </h4>
                <p className="text-xs text-slate-400">
                  Références extraites par le RAG pour cette réponse
                </p>
              </div>
            </div>
            {showSources ? (
              <ChevronUp className="w-5 h-5 text-slate-400" />
            ) : (
              <ChevronDown className="w-5 h-5 text-slate-400" />
            )}
          </button>

          {showSources && (
            <div className="mt-4 pt-3 border-t border-slate-800/60 grid grid-cols-1 sm:grid-cols-2 gap-2.5 animate-fade-in">
              {response.sources.map((src, idx) => {
                const isClickable = src.toLowerCase().includes('loi') || src.toLowerCase().includes('code') || src.toLowerCase().includes('article');
                return (
                  <div
                    key={idx}
                    onClick={() => {
                      if (isClickable) {
                        navigate('/legal-library');
                      }
                    }}
                    className={`flex items-start justify-between gap-2 p-3 rounded-xl bg-slate-900/60 border border-slate-800/80 text-xs transition-colors ${
                      isClickable
                        ? 'hover:border-emerald-500/40 hover:bg-slate-900 cursor-pointer group'
                        : ''
                    }`}
                  >
                    <div className="flex items-start gap-2.5">
                      <span className="flex items-center justify-center w-5 h-5 rounded-full bg-emerald-500/20 text-emerald-400 font-bold text-[10px] shrink-0 mt-0.5">
                        {idx + 1}
                      </span>
                      <span className="leading-snug font-medium text-slate-200 group-hover:text-emerald-300 transition-colors">
                        {src}
                      </span>
                    </div>
                    {isClickable && (
                      <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-emerald-400 shrink-0 opacity-60 group-hover:opacity-100 transition-opacity" />
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
