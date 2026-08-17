import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Terminal,
  Play,
  Copy,
  Check,
  Cpu,
  Layers,
  Sparkles,
  RefreshCw,
  SlidersHorizontal,
  Code2,
  FileText,
  AlertCircle,
  Database,
  ShieldCheck,
  Compass,
  ShieldAlert,
  Lock,
  ArrowLeft,
} from 'lucide-react';
import { apiService } from '../services/api';
import type { VerbosePipelineResponse } from '../services/api';
import { useRouter } from '../context/RouterContext';
import { useAuth } from '../context/AuthContext';

const QUESTION_PRESETS = [
  {
    title: 'Fiscalité — TVA',
    question: 'Quel est le taux standard de TVA en Tunisie et les exonérations applicables ?',
    domain: 'Finance',
  },
  {
    title: 'Investissement — Kasserine',
    question: "Je veux investir dans l'agriculture à Kasserine, quelles sont les incitations et primes ?",
    domain: 'Investissement',
  },
  {
    title: 'Change — Compte en devises',
    question: "Quelles sont les conditions d'ouverture d'un compte en devises en Tunisie pour un résident ?",
    domain: 'Change',
  },
  {
    title: 'Sociétés — Création SUARL',
    question: 'Quelles sont les démarches et conditions légales pour créer une entreprise SUARL ?',
    domain: 'Sociétés',
  },
  {
    title: 'Solaire — Tozeur',
    question: "J'ai un projet photovoltaïque à Tozeur, quels sont les avantages et la procédure légale ?",
    domain: 'Énergie',
  },
];

export const PipelineInspectorPage: React.FC = () => {
  const { navigate } = useRouter();
  const { isAdmin } = useAuth();

  const [question, setQuestion] = useState<string>(
    "Je veux investir dans l'agriculture à Kasserine, quelles sont les incitations et primes ?"
  );
  const [selectedYears, setSelectedYears] = useState<number[]>([]);
  const [useLlm, setUseLlm] = useState<boolean>(true);
  const [showOptions, setShowOptions] = useState<boolean>(false);

  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [result, setResult] = useState<VerbosePipelineResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'terminal' | 'flow' | 'json' | 'answer'>('terminal');
  const [copiedTerminal, setCopiedTerminal] = useState<boolean>(false);
  const [copiedJson, setCopiedJson] = useState<boolean>(false);

  const availableYears = [2019, 2020, 2021, 2022, 2023, 2024, 2025, 2026];

  const handleRunVerbose = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!question.trim()) return;

    setIsLoading(true);
    setError(null);

    try {
      const data = await apiService.runVerbosePipeline({
        question: question.trim(),
        years: selectedYears.length > 0 ? selectedYears : undefined,
        use_llm: useLlm,
      });
      setResult(data);
    } catch (err: any) {
      console.error('Erreur exécution pipeline verbose:', err);
      setError(
        err?.response?.data?.detail ||
          err?.message ||
          "Erreur lors de l'exécution du diagnostic verbose du pipeline."
      );
    } finally {
      setIsLoading(false);
    }
  };

  const handleCopyTerminal = () => {
    if (!result?.raw_terminal_trace) return;
    navigator.clipboard.writeText(result.raw_terminal_trace);
    setCopiedTerminal(true);
    setTimeout(() => setCopiedTerminal(false), 2000);
  };

  const handleCopyJson = () => {
    if (!result?.analysis_json) return;
    navigator.clipboard.writeText(JSON.stringify(result.analysis_json, null, 2));
    setCopiedJson(true);
    setTimeout(() => setCopiedJson(false), 2000);
  };

  const toggleYear = (year: number) => {
    setSelectedYears((prev) =>
      prev.includes(year) ? prev.filter((y) => y !== year) : [...prev, year].sort()
    );
  };

  // 🔒 Restriction stricte d'accès aux seuls administrateurs
  if (!isAdmin) {
    return (
      <div className="w-full max-w-2xl mx-auto py-16 px-4 text-center space-y-6 animate-fade-in">
        <div className="w-16 h-16 rounded-2xl bg-amber-500/10 border border-amber-500/30 flex items-center justify-center mx-auto text-amber-400 shadow-lg">
          <Lock className="w-8 h-8" />
        </div>

        <div className="space-y-2">
          <h1 className="text-2xl font-extrabold text-white tracking-tight">
            Accès Réservé aux Administrateurs
          </h1>
          <p className="text-sm text-slate-400 max-w-md mx-auto">
            L'Inspecteur et Diagnostic Verbose du Pipeline RAG (<code className="text-emerald-400 font-mono">--verbose</code>) est un outil de supervision interne strictement réservé aux administrateurs système.
          </p>
        </div>

        <div className="pt-4 flex items-center justify-center gap-3">
          <button
            type="button"
            onClick={() => navigate('/dashboard')}
            className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs font-semibold text-slate-200 hover:text-white transition-colors cursor-pointer"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Retour au Tableau de bord</span>
          </button>

          <button
            type="button"
            onClick={() => navigate('/admin/login')}
            className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 text-xs font-bold shadow-md hover:shadow-glow-amber transition-all cursor-pointer"
          >
            <ShieldAlert className="w-4 h-4" />
            <span>Connexion Administrateur</span>
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full max-w-6xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-6 animate-fade-in">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-slate-800">
        <div className="space-y-1">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-cyan-500 to-blue-600 flex items-center justify-center text-slate-950 font-bold shadow-md">
              <Terminal className="w-5 h-5 text-white" />
            </div>
            <div>
              <h1 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight">
                Inspecteur de Pipeline RAG (Mode Verbose)
              </h1>
              <p className="text-xs text-slate-400">
                Émulateur web interactif de <code className="text-emerald-400 font-mono">py investissement_assistant.py --verbose</code>
              </p>
            </div>
          </div>
        </div>

        {result && (
          <div className="flex items-center gap-3 self-start sm:self-auto text-xs">
            <span className="px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-slate-300 font-mono flex items-center gap-1.5">
              <Cpu className="w-3.5 h-3.5 text-cyan-400" />
              <span>{result.execution_time_ms} ms</span>
            </span>
            <span className="px-3 py-1.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-bold">
              {result.chunks_count} Chunks indexés
            </span>
          </div>
        )}
      </div>

      {/* Query Formulation & Presets */}
      <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-4">
        {/* Presets */}
        <div>
          <span className="text-[11px] font-bold text-slate-400 uppercase tracking-wider block mb-2">
            Exemples de questions types pour tester le pipeline :
          </span>
          <div className="flex flex-wrap gap-2">
            {QUESTION_PRESETS.map((p, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  setQuestion(p.question);
                }}
                className={`px-3 py-1.5 rounded-xl text-xs font-medium border transition-all cursor-pointer ${
                  question === p.question
                    ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40 shadow-sm'
                    : 'bg-slate-900 border-slate-800 text-slate-300 hover:text-white hover:border-slate-700'
                }`}
              >
                <span className="text-emerald-400 font-semibold mr-1.5">[{p.domain}]</span>
                <span>{p.title}</span>
              </button>
            ))}
          </div>
        </div>

        {/* Input Form */}
        <form onSubmit={handleRunVerbose} className="space-y-3">
          <div className="relative">
            <textarea
              rows={2}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Saisissez votre question juridique pour inspecter l'arbre d'exécution..."
              disabled={isLoading}
              className="w-full px-4 py-3 rounded-xl bg-slate-900 border border-slate-800 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500 resize-none font-normal"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
            <div className="flex items-center gap-3 flex-wrap">
              <button
                type="button"
                onClick={() => setShowOptions(!showOptions)}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-xl border transition-colors cursor-pointer ${
                  showOptions || selectedYears.length > 0
                    ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30'
                    : 'bg-slate-900 border-slate-800 text-slate-400 hover:text-slate-200'
                }`}
              >
                <SlidersHorizontal className="w-3.5 h-3.5" />
                <span>Options d'exécution</span>
                {selectedYears.length > 0 && (
                  <span className="px-1.5 py-0.5 rounded bg-cyan-500/20 text-[10px] font-bold text-cyan-300">
                    {selectedYears.length} an(s)
                  </span>
                )}
              </button>

              <label className="flex items-center gap-2 cursor-pointer select-none text-slate-300">
                <input
                  type="checkbox"
                  checked={useLlm}
                  onChange={(e) => setUseLlm(e.target.checked)}
                  className="w-4 h-4 rounded bg-slate-800 border-slate-700 text-emerald-500 focus:ring-0 cursor-pointer"
                />
                <span>Activer inférence LLM (Ministral 8B)</span>
              </label>
            </div>

            <button
              type="submit"
              disabled={!question.trim() || isLoading}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 disabled:opacity-50 text-slate-950 font-bold text-xs sm:text-sm shadow-md transition-all cursor-pointer"
            >
              {isLoading ? (
                <>
                  <RefreshCw className="w-4 h-4 animate-spin" />
                  <span>Exécution du pipeline --verbose en cours...</span>
                </>
              ) : (
                <>
                  <Play className="w-4 h-4 fill-current" />
                  <span>Lancer l'inspection du Pipeline</span>
                </>
              )}
            </button>
          </div>

          {/* Options Drawer */}
          {showOptions && (
            <div className="p-3.5 rounded-xl bg-slate-900/80 border border-slate-800 space-y-2 animate-fade-in text-xs">
              <span className="font-semibold text-slate-300 block">
                Filtrer spécifiquement les Lois de Finances (LF) :
              </span>
              <div className="flex flex-wrap gap-1.5">
                {availableYears.map((year) => {
                  const isSelected = selectedYears.includes(year);
                  return (
                    <button
                      key={year}
                      type="button"
                      onClick={() => toggleYear(year)}
                      className={`px-2.5 py-1 rounded-lg border text-xs transition-all cursor-pointer ${
                        isSelected
                          ? 'bg-cyan-500 text-slate-950 font-bold border-cyan-400'
                          : 'bg-slate-800 text-slate-300 border-slate-700 hover:border-slate-600'
                      }`}
                    >
                      LF {year}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </form>
      </div>

      {/* Error Banner */}
      {error && (
        <div className="p-4 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-rose-300 text-xs flex items-start gap-3 animate-fade-in">
          <AlertCircle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
          <div>
            <h4 className="font-bold text-rose-200">Erreur lors de l'exécution du pipeline</h4>
            <p className="mt-0.5 leading-relaxed">{error}</p>
          </div>
        </div>
      )}

      {/* Results View Tabs */}
      {result && (
        <div className="space-y-4">
          {/* Navigation Bar */}
          <div className="flex items-center justify-between border-b border-slate-800 pb-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setActiveTab('terminal')}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                  activeTab === 'terminal'
                    ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
                }`}
              >
                <Terminal className="w-4 h-4" />
                <span>Console Terminal (--verbose)</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab('flow')}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                  activeTab === 'flow'
                    ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
                }`}
              >
                <Layers className="w-4 h-4" />
                <span>Étapes & Arbre de décision</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab('json')}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                  activeTab === 'json'
                    ? 'bg-purple-500/20 text-purple-300 border border-purple-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
                }`}
              >
                <Code2 className="w-4 h-4" />
                <span>Rapport JSON de Cohérence</span>
              </button>

              <button
                type="button"
                onClick={() => setActiveTab('answer')}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold transition-all cursor-pointer ${
                  activeTab === 'answer'
                    ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40 shadow-sm'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'
                }`}
              >
                <FileText className="w-4 h-4" />
                <span>Réponse Formatée</span>
              </button>
            </div>

            {activeTab === 'terminal' && (
              <button
                type="button"
                onClick={handleCopyTerminal}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs text-slate-300 hover:text-white transition-colors cursor-pointer"
              >
                {copiedTerminal ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedTerminal ? 'Copié !' : 'Copier les logs'}</span>
              </button>
            )}

            {activeTab === 'json' && (
              <button
                type="button"
                onClick={handleCopyJson}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-xs text-slate-300 hover:text-white transition-colors cursor-pointer"
              >
                {copiedJson ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedJson ? 'Copié !' : 'Copier JSON'}</span>
              </button>
            )}
          </div>

          {/* TAB 1: Terminal Trace View */}
          {activeTab === 'terminal' && (
            <div className="rounded-2xl border border-slate-800 bg-slate-950 overflow-hidden shadow-2xl">
              {/* Terminal Window Header Bar */}
              <div className="px-4 py-2.5 bg-slate-900/90 border-b border-slate-800 flex items-center justify-between text-xs font-mono text-slate-400">
                <div className="flex items-center gap-2">
                  <span className="w-3 h-3 rounded-full bg-rose-500/80 inline-block" />
                  <span className="w-3 h-3 rounded-full bg-amber-500/80 inline-block" />
                  <span className="w-3 h-3 rounded-full bg-emerald-500/80 inline-block" />
                  <span className="ml-2 text-slate-300">python investment_assistant.py --verbose</span>
                </div>
                <span className="text-[11px] text-slate-500">FastEmbed BGE-M3 • Qdrant • Ministral 8B</span>
              </div>

              {/* Terminal Content */}
              <pre className="p-5 font-mono text-[11px] sm:text-xs leading-relaxed text-slate-200 overflow-x-auto whitespace-pre-wrap max-h-[600px] select-text">
                {result.raw_terminal_trace}
              </pre>
            </div>
          )}

          {/* TAB 2: Visual Step-by-Step Pipeline Flow */}
          {activeTab === 'flow' && (
            <div className="space-y-4">
              {/* Stage 1: Extraction & Classification */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold text-cyan-400 uppercase tracking-wider flex items-center gap-2">
                    <Compass className="w-4 h-4" />
                    Étape 1 : Analyse & Classification de la question
                  </h3>
                  <span className="px-2 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-[10px] text-cyan-300 font-bold">
                    Domaine : {result.analysis_json?.legal_domain || 'Finance / Investissement'}
                  </span>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-500 block">Activité détectée :</span>
                    <span className="font-semibold text-slate-200">{result.extracted_info?.activity || 'Générale'}</span>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-500 block">Zone géographique / Région :</span>
                    <span className="font-semibold text-emerald-400">{result.extracted_info?.region || result.analysis_json?.governorate || 'Nationale'}</span>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-500 block">Type de projet :</span>
                    <span className="font-semibold text-slate-200">{result.extracted_info?.project_type || 'Standard'}</span>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-500 block">Unified Intent :</span>
                    <span className="font-semibold text-amber-400">{result.analysis_json?.unified_intent || 'factual'}</span>
                  </div>
                </div>
              </div>

              {/* Stage 2: ControlPlane & Query Routing */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3">
                <h3 className="text-xs font-bold text-amber-400 uppercase tracking-wider flex items-center gap-2">
                  <SlidersHorizontal className="w-4 h-4" />
                  Étape 2 : ControlPlane & Préparation de la Requête Vectorielle
                </h3>

                <div className="space-y-2 text-xs">
                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-500 block">Primary Query (Transmise aux collections) :</span>
                    <span className="font-mono text-emerald-300">{result.control_plane_info?.primary_query || result.question}</span>
                  </div>
                  <div className="p-3 rounded-xl bg-slate-900/60 border border-slate-800">
                    <span className="text-[10px] text-slate-500 block">Collections Qdrant interrogées ({result.analysis_json?.collections_queried?.length || 0}) :</span>
                    <div className="flex flex-wrap gap-1.5 mt-1.5">
                      {(result.analysis_json?.collections_queried || []).map((c: string, idx: number) => (
                        <span key={idx} className="px-2 py-0.5 rounded-md bg-slate-800 border border-slate-700 text-[10px] font-mono text-slate-300">
                          {c}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              </div>

              {/* Stage 3: Retrieved Chunks & Scoring */}
              <div className="p-5 rounded-2xl glass-panel border border-slate-800 space-y-3">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold text-emerald-400 uppercase tracking-wider flex items-center gap-2">
                    <Database className="w-4 h-4" />
                    Étape 3 : Chunks Juridiques Récupérés & Provenance ({result.analysis_json?.retrieved_chunks?.length || 0})
                  </h3>
                  <span className="text-[10px] text-slate-400 font-mono">Dense BGE-M3 + BM25</span>
                </div>

                <div className="space-y-2 text-xs">
                  {(result.analysis_json?.retrieved_chunks || []).map((chunk: any, idx: number) => (
                    <div key={idx} className="p-3.5 rounded-xl bg-slate-900/70 border border-slate-800 space-y-1.5">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-emerald-300 text-xs truncate">{chunk.reference}</span>
                        <div className="flex gap-1">
                          {(chunk.topics || []).map((t: string, i: number) => (
                            <span key={i} className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 text-[10px]">
                              {t}
                            </span>
                          ))}
                        </div>
                      </div>
                      <p className="text-slate-300 text-[11px] leading-relaxed italic bg-slate-950/40 p-2 rounded-lg border border-slate-800/60">
                        « {chunk.preview} »
                      </p>
                    </div>
                  ))}

                  {(!result.analysis_json?.retrieved_chunks || result.analysis_json.retrieved_chunks.length === 0) && (
                    <p className="text-slate-500 text-xs py-4 text-center">Aucun chunk intermédiaire retourné.</p>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: JSON Report */}
          {activeTab === 'json' && (
            <div className="rounded-2xl border border-slate-800 bg-slate-950 p-5 shadow-2xl overflow-hidden">
              <pre className="font-mono text-xs text-purple-300 leading-relaxed overflow-x-auto whitespace-pre-wrap max-h-[600px] select-text">
                {JSON.stringify(result.analysis_json, null, 2)}
              </pre>
            </div>
          )}

          {/* TAB 4: Formatted Answer */}
          {activeTab === 'answer' && (
            <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
              <div className="flex items-center gap-2 pb-3 border-b border-slate-800">
                <Sparkles className="w-4 h-4 text-emerald-400" />
                <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                  Réponse Générée par Ministral 8B
                </h3>
              </div>

              <div className="markdown-content text-slate-200">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {result.answer || 'Aucune réponse générée (mode sans LLM).'}
                </ReactMarkdown>
              </div>

              {result.analysis_json?.finance_summary?.sources && (
                <div className="pt-4 border-t border-slate-800 space-y-2 text-xs">
                  <span className="font-bold text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                    Sources Juridiques Officielles :
                  </span>
                  <ul className="list-disc list-inside space-y-1 text-slate-300">
                    {result.analysis_json.finance_summary.sources.map((s: string, i: number) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
