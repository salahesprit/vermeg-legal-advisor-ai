import React, { useState, useEffect } from 'react';
import {
  Landmark,
  TrendingUp,
  ArrowLeftRight,
  Building2,
  LibraryBig,
  Scale,
  Clock,
  ArrowRight,
  ExternalLink,
} from 'lucide-react';
import { QueryInput } from '../components/QueryInput';
import { ResponseView } from '../components/ResponseView';
import { apiService } from '../services/api';
import type { QueryResponse, ClarificationQuestion } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useRouter } from '../context/RouterContext';

const LOCAL_STORAGE_HISTORY_KEY = 'vermeg_legal_rag_history_v1';

export interface DashboardHistoryItem {
  id: string;
  question: string;
  response: QueryResponse;
  timestamp: number;
  domain?: string;
}

export const DashboardPage: React.FC = () => {
  const { user } = useAuth();
  const { navigate } = useRouter();

  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [currentQuestion, setCurrentQuestion] = useState<string>('');
  const [currentResponse, setCurrentResponse] = useState<QueryResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // History State
  const [history, setHistory] = useState<DashboardHistoryItem[]>(() => {
    try {
      const saved = localStorage.getItem(LOCAL_STORAGE_HISTORY_KEY);
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });

  // Clarification State
  const [clarificationQuestion, setClarificationQuestion] = useState<ClarificationQuestion | null>(null);
  const [clarificationContext, setClarificationContext] = useState<Record<string, string>>({});
  const [pendingQuestion, setPendingQuestion] = useState<string>('');
  const [pendingYears, setPendingYears] = useState<number[] | undefined>(undefined);
  const [pendingUseLlm, setPendingUseLlm] = useState<boolean>(true);

  useEffect(() => {
    fetchSuggestions();
  }, []);

  useEffect(() => {
    try {
      localStorage.setItem(LOCAL_STORAGE_HISTORY_KEY, JSON.stringify(history));
    } catch (e) {
      console.error('Error saving history:', e);
    }
  }, [history]);

  const fetchSuggestions = async () => {
    try {
      const data = await apiService.getSuggestions();
      setSuggestions(data);
    } catch (err) {
      console.warn('Suggestions unavailable:', err);
    }
  };

  const handleQuery = async (
    question: string,
    years?: number[],
    useLlm: boolean = true,
    context?: Record<string, string>
  ) => {
    setIsLoading(true);
    setError(null);
    setCurrentQuestion(question);

    try {
      const res = await apiService.submitQuery({
        question,
        years,
        use_llm: useLlm,
        context,
      });

      if (res.need_clarification && res.clarification_question) {
        setClarificationQuestion(res.clarification_question);
        setPendingQuestion(question);
        setPendingYears(years);
        setPendingUseLlm(useLlm);
        setIsLoading(false);
        return;
      }

      setClarificationQuestion(null);
      setCurrentResponse(res);

      // Add to history
      const newHistoryItem: DashboardHistoryItem = {
        id: Date.now().toString(),
        question,
        response: res,
        timestamp: Date.now(),
        domain: res.domains && res.domains.length > 0 ? res.domains[0] : 'Général',
      };
      setHistory((prev) => [newHistoryItem, ...prev.slice(0, 49)]);
    } catch (err: any) {
      console.error('Query error:', err);
      const errMsg =
        err.response?.data?.detail ||
        err.message ||
        "Une erreur s'est produite lors du traitement de votre question.";
      setError(errMsg);
      setCurrentResponse(null);
    } finally {
      setIsLoading(false);
    }
  };

  const handleClarificationOption = (chosenOption: string) => {
    if (!clarificationQuestion) return;
    const newContext = {
      ...clarificationContext,
      [clarificationQuestion.field_id]: chosenOption,
      __clarification_complete__: 'true',
    };
    setClarificationContext(newContext);
    setClarificationQuestion(null);

    // Re-submit with clarification context
    handleQuery(pendingQuestion, pendingYears, pendingUseLlm, newContext);
  };

  const handleCategoryClick = (promptQuery: string) => {
    setCurrentQuestion(promptQuery);
    setClarificationContext({});
    setClarificationQuestion(null);
    handleQuery(promptQuery);
  };

  const handleReopenHistory = (item: DashboardHistoryItem) => {
    setCurrentQuestion(item.question);
    setCurrentResponse(item.response);
    setError(null);
    setClarificationQuestion(null);
    window.scrollTo({ top: 250, behavior: 'smooth' });
  };

  return (
    <div className="w-full max-w-5xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-8 animate-fade-in">
      {/* Welcome Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-2 border-b border-slate-800/80">
        <div>
          <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight flex items-center gap-2">
            Bonjour, {user?.name || 'Utilisateur'} <span className="text-2xl">👋</span>
          </h2>
          <p className="text-xs sm:text-sm text-slate-400 mt-1">
            Comment puis-je vous aider aujourd'hui dans vos démarches juridiques ou fiscales ?
          </p>
        </div>
        <button
          onClick={() => navigate('/legal-library')}
          className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-emerald-400 transition-colors shrink-0 cursor-pointer"
        >
          <Landmark className="w-4 h-4" />
          <span>Explorer les textes officiels</span>
        </button>
      </div>

      {/* Domain Quick Categories */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
        <button
          type="button"
          onClick={() => handleCategoryClick('Quel est le taux standard de TVA et les exonérations applicables ?')}
          className="p-3.5 rounded-2xl glass-panel glass-panel-hover border border-slate-800 text-left cursor-pointer flex flex-col gap-1.5 group"
        >
          <div className="w-8 h-8 rounded-xl bg-blue-500/10 text-blue-400 flex items-center justify-center group-hover:scale-110 transition-transform">
            <Landmark className="w-4 h-4" />
          </div>
          <span className="font-bold text-xs text-slate-200 group-hover:text-emerald-300 transition-colors">Finance</span>
          <span className="text-[10px] text-slate-400 leading-tight">TVA, IRPP, IS, droits...</span>
        </button>

        <button
          type="button"
          onClick={() => handleCategoryClick('Quelles sont les incitations et primes pour un investissement dans une zone de développement régional ?')}
          className="p-3.5 rounded-2xl glass-panel glass-panel-hover border border-slate-800 text-left cursor-pointer flex flex-col gap-1.5 group"
        >
          <div className="w-8 h-8 rounded-xl bg-emerald-500/10 text-emerald-400 flex items-center justify-center group-hover:scale-110 transition-transform">
            <TrendingUp className="w-4 h-4" />
          </div>
          <span className="font-bold text-xs text-slate-200 group-hover:text-emerald-300 transition-colors">Investissement</span>
          <span className="text-[10px] text-slate-400 leading-tight">Loi 2016-71, incitations...</span>
        </button>

        <button
          type="button"
          onClick={() => handleCategoryClick('Quelles sont les conditions d\'ouverture d\'un compte en devises en Tunisie ?')}
          className="p-3.5 rounded-2xl glass-panel glass-panel-hover border border-slate-800 text-left cursor-pointer flex flex-col gap-1.5 group"
        >
          <div className="w-8 h-8 rounded-xl bg-amber-500/10 text-amber-400 flex items-center justify-center group-hover:scale-110 transition-transform">
            <ArrowLeftRight className="w-4 h-4" />
          </div>
          <span className="font-bold text-xs text-slate-200 group-hover:text-emerald-300 transition-colors">Échange</span>
          <span className="text-[10px] text-slate-400 leading-tight">Code des changes, devises...</span>
        </button>

        <button
          type="button"
          onClick={() => handleCategoryClick('Quelles sont les démarches et conditions pour créer une société SUARL ou SARL ?')}
          className="p-3.5 rounded-2xl glass-panel glass-panel-hover border border-slate-800 text-left cursor-pointer flex flex-col gap-1.5 group"
        >
          <div className="w-8 h-8 rounded-xl bg-purple-500/10 text-purple-400 flex items-center justify-center group-hover:scale-110 transition-transform">
            <Building2 className="w-4 h-4" />
          </div>
          <span className="font-bold text-xs text-slate-200 group-hover:text-emerald-300 transition-colors">Entreprises</span>
          <span className="text-[10px] text-slate-400 leading-tight">Sociétés, statuts, gérance...</span>
        </button>

        <button
          type="button"
          onClick={() => navigate('/legal-library')}
          className="p-3.5 rounded-2xl glass-panel glass-panel-hover border border-slate-800 text-left cursor-pointer flex flex-col gap-1.5 group col-span-2 sm:col-span-1"
        >
          <div className="w-8 h-8 rounded-xl bg-teal-500/10 text-teal-400 flex items-center justify-center group-hover:scale-110 transition-transform">
            <LibraryBig className="w-4 h-4" />
          </div>
          <span className="font-bold text-xs text-slate-200 group-hover:text-emerald-300 transition-colors">Autres textes</span>
          <span className="text-[10px] text-slate-400 leading-tight">Décrets, circulaires, codes...</span>
        </button>
      </div>

      {/* Central Question Input Section (Clarification is placed DIRECTLY above prompt inside QueryInput) */}
      <QueryInput
        onSubmit={(q, y, llm) => {
          setClarificationContext({});
          setClarificationQuestion(null);
          handleQuery(q, y, llm);
        }}
        isLoading={isLoading}
        suggestions={suggestions}
        clarificationQuestion={clarificationQuestion}
        onSelectClarification={handleClarificationOption}
        onCancelClarification={() => setClarificationQuestion(null)}
        initialQuestion={currentQuestion}
      />

      {/* Loading Indicator */}
      {isLoading && (
        <div className="w-full max-w-4xl mx-auto mt-6 p-8 rounded-2xl glass-panel text-center border border-emerald-500/20 shadow-glow-emerald">
          <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-emerald-500/10 text-emerald-400 mb-4 animate-spin">
            <Scale className="w-6 h-6" />
          </div>
          <h3 className="text-base font-bold text-white">
            Analyse juridique en cours...
          </h3>
          <p className="text-xs text-slate-400 mt-1 max-w-md mx-auto">
            Recherche dense BGE-M3, BM25, reranker v2 et génération Ministral 8B...
          </p>
        </div>
      )}

      {/* RAG Answer View */}
      {!isLoading && (
        <ResponseView
          response={currentResponse}
          question={currentQuestion}
          error={error}
        />
      )}

      {/* Recent History Preview */}
      {history.length > 0 && !currentResponse && !isLoading && (
        <div className="w-full max-w-4xl mx-auto pt-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-xs font-bold text-slate-400 uppercase tracking-wider flex items-center gap-2">
              <Clock className="w-3.5 h-3.5 text-emerald-400" />
              Historique récent
            </h3>
            <button
              type="button"
              onClick={() => navigate('/history')}
              className="text-xs text-emerald-400 hover:underline flex items-center gap-1 cursor-pointer font-medium"
            >
              <span>Voir tout l'historique</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="space-y-2">
            {history.slice(0, 4).map((item) => (
              <div
                key={item.id}
                onClick={() => handleReopenHistory(item)}
                className="flex items-center justify-between p-3.5 rounded-xl glass-panel glass-panel-hover border border-slate-800/80 cursor-pointer group"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-2 h-2 rounded-full bg-emerald-400 shrink-0" />
                  <p className="text-xs sm:text-sm font-medium text-slate-200 group-hover:text-emerald-300 transition-colors truncate">
                    {item.question}
                  </p>
                </div>
                <div className="flex items-center gap-3 shrink-0 text-[11px] text-slate-500">
                  <span className="hidden sm:inline px-2 py-0.5 rounded-md bg-slate-900 border border-slate-800 text-slate-400">
                    {item.domain || 'Fiscalité'}
                  </span>
                  <span>{new Date(item.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>
                  <ExternalLink className="w-3.5 h-3.5 text-slate-500 group-hover:text-emerald-400 opacity-0 group-hover:opacity-100 transition-opacity" />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
