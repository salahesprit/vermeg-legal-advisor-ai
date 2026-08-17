import React, { useState, useRef, useEffect } from 'react';
import { Search, Send, Sparkles, SlidersHorizontal, ArrowRight, FileText } from 'lucide-react';
import { ClarificationInline } from './ClarificationInline';
import type { ClarificationQuestion } from '../services/api';

interface QueryInputProps {
  onSubmit: (question: string, years?: number[], useLlm?: boolean) => void;
  isLoading: boolean;
  suggestions: string[];
  clarificationQuestion?: ClarificationQuestion | null;
  onSelectClarification?: (chosenOption: string) => void;
  onCancelClarification?: () => void;
  initialQuestion?: string;
}

export const QueryInput: React.FC<QueryInputProps> = ({
  onSubmit,
  isLoading,
  suggestions,
  clarificationQuestion,
  onSelectClarification,
  onCancelClarification,
  initialQuestion = '',
}) => {
  const [question, setQuestion] = useState(initialQuestion);
  const [showOptions, setShowOptions] = useState(false);
  const [selectedYears, setSelectedYears] = useState<number[]>([]);
  const [useLlm, setUseLlm] = useState(true);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const availableYears = [2019, 2020, 2021, 2022, 2023, 2024, 2025];

  useEffect(() => {
    if (initialQuestion) {
      setQuestion(initialQuestion);
    }
  }, [initialQuestion]);

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 180)}px`;
    }
  }, [question]);

  const handleSubmit = (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!question.trim() || isLoading) return;
    onSubmit(
      question.trim(),
      selectedYears.length > 0 ? selectedYears : undefined,
      useLlm
    );
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleSuggestionClick = (sugg: string) => {
    setQuestion(sugg);
    onSubmit(sugg, selectedYears.length > 0 ? selectedYears : undefined, useLlm);
  };

  const toggleYear = (year: number) => {
    setSelectedYears((prev) =>
      prev.includes(year) ? prev.filter((y) => y !== year) : [...prev, year].sort()
    );
  };

  return (
    <div className="w-full max-w-4xl mx-auto">
      {/* 1. Clarification Box (MUST BE DIRECTLY ABOVE PROMPT INPUT) */}
      {clarificationQuestion && onSelectClarification && onCancelClarification && (
        <ClarificationInline
          question={clarificationQuestion}
          onSelectOption={onSelectClarification}
          onCancel={onCancelClarification}
        />
      )}

      {/* 2. Main Query Input Box Card */}
      <div className="relative rounded-2xl glass-panel p-3 sm:p-4 shadow-2xl transition-all duration-300 focus-within:border-emerald-500/50 focus-within:shadow-glow-emerald">
        <form onSubmit={handleSubmit} className="flex flex-col gap-2">
          {/* Label Header */}
          <div className="text-[11px] font-semibold text-slate-400 px-2 flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-slate-300">
              <Sparkles className="w-3.5 h-3.5 text-emerald-400" />
              Votre question juridique ou d'investissement
            </span>
            <span className="text-[10px] text-slate-500 hidden sm:inline">
              Interrogation multi-textes & cohérence territoriale
            </span>
          </div>

          {/* Text Area */}
          <div className="flex items-start gap-3 px-2 pt-1">
            <div className="mt-1.5 text-slate-400">
              <Search className="w-5 h-5 text-emerald-400" />
            </div>
            <textarea
              ref={textareaRef}
              rows={1}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Posez votre question juridique ou d'investissement... (ex: TVA, avantages fiscaux à Tozeur, compte en devises, SUARL)"
              disabled={isLoading}
              className="flex-1 bg-transparent border-0 text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-0 text-sm sm:text-base resize-none min-h-[46px] max-h-[180px] leading-relaxed py-1 font-normal"
            />
            {/* Submit Button */}
            <button
              type="submit"
              disabled={!question.trim() || isLoading}
              className="flex items-center justify-center p-3 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 hover:from-emerald-400 hover:to-teal-500 text-slate-950 font-bold shadow-md transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shrink-0 hover:scale-105 active:scale-95"
              title="Envoyer la question (Entrée)"
            >
              {isLoading ? (
                <div className="w-5 h-5 border-2 border-slate-950/30 border-t-slate-950 rounded-full animate-spin" />
              ) : (
                <Send className="w-5 h-5" />
              )}
            </button>
          </div>

          {/* Bottom Bar: Filters & Options */}
          <div className="flex items-center justify-between pt-2 px-2 border-t border-slate-800/60 text-xs text-slate-400">
            <div className="flex items-center gap-3 flex-wrap">
              <button
                type="button"
                onClick={() => setShowOptions(!showOptions)}
                className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border transition-colors cursor-pointer ${
                  showOptions || selectedYears.length > 0
                    ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30 font-medium'
                    : 'bg-slate-900/60 text-slate-400 border-slate-800 hover:text-slate-200'
                }`}
              >
                <SlidersHorizontal className="w-3.5 h-3.5" />
                <span>Filtres avancés</span>
                {selectedYears.length > 0 && (
                  <span className="px-1.5 py-0.2 rounded bg-emerald-500/20 text-[10px] font-bold text-emerald-300">
                    {selectedYears.length} an(s)
                  </span>
                )}
              </button>

              <label className="flex items-center gap-1.5 cursor-pointer select-none text-slate-400 hover:text-slate-200">
                <input
                  type="checkbox"
                  checked={useLlm}
                  onChange={(e) => setUseLlm(e.target.checked)}
                  className="rounded bg-slate-800 border-slate-700 text-emerald-500 focus:ring-0 w-3.5 h-3.5 cursor-pointer"
                />
                <Sparkles className="w-3 h-3 text-amber-400" />
                <span>Synthèse Ministral 8B</span>
              </label>
            </div>

            <div className="hidden sm:flex items-center gap-1 text-[11px] text-slate-400">
              <kbd className="px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono text-[10px] text-slate-300">
                Entrée
              </kbd>
              <span>pour envoyer</span>
            </div>
          </div>

          {/* Advanced Filter Collapse */}
          {showOptions && (
            <div className="p-3.5 mt-1 rounded-xl bg-slate-900/90 border border-slate-800 text-xs space-y-2 animate-fade-in">
              <div className="flex items-center justify-between">
                <span className="text-slate-300 font-medium flex items-center gap-1.5">
                  <FileText className="w-3.5 h-3.5 text-emerald-400" />
                  Cibler des lois de finances spécifiques :
                </span>
                {selectedYears.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedYears([])}
                    className="text-[11px] text-rose-400 hover:underline cursor-pointer"
                  >
                    Effacer filtre
                  </button>
                )}
              </div>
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
                          ? 'bg-emerald-500 text-slate-950 font-bold border-emerald-400 shadow-sm'
                          : 'bg-slate-800/80 text-slate-300 border-slate-700 hover:border-slate-600'
                      }`}
                    >
                      LF {year}
                    </button>
                  );
                })}
              </div>
              <p className="text-[11px] text-slate-400 italic">
                * Par défaut (sans sélection), le RAG effectue une détection temporelle automatique.
              </p>
            </div>
          )}
        </form>
      </div>

      {/* Suggestion Chips */}
      {suggestions.length > 0 && (
        <div className="mt-5">
          <div className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5 text-emerald-400" />
            Exemples de questions & cas fréquents :
          </div>
          <div className="flex flex-wrap gap-2">
            {suggestions.map((sugg, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => handleSuggestionClick(sugg)}
                disabled={isLoading}
                className="group flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-slate-900/70 hover:bg-slate-800 border border-slate-800 hover:border-emerald-500/40 text-xs text-slate-300 hover:text-emerald-300 transition-all duration-200 text-left disabled:opacity-50 cursor-pointer"
              >
                <span>{sugg}</span>
                <ArrowRight className="w-3 h-3 text-slate-400 group-hover:text-emerald-400 group-hover:translate-x-0.5 transition-transform shrink-0" />
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
