import React, { useState } from 'react';
import { HelpCircle, ArrowRight, X } from 'lucide-react';
import type { ClarificationQuestion } from '../services/api';

interface ClarificationModalProps {
  question: ClarificationQuestion;
  isOpen: boolean;
  onSelectOption: (option: string) => void;
  onCancel: () => void;
}

export const ClarificationModal: React.FC<ClarificationModalProps> = ({
  question,
  isOpen,
  onSelectOption,
  onCancel,
}) => {
  const [customValue, setCustomValue] = useState('');
  const [selectedOption, setSelectedOption] = useState<string>('');

  if (!isOpen) return null;

  const handleConfirm = () => {
    if (selectedOption) {
      onSelectOption(selectedOption);
    } else if (customValue.trim()) {
      onSelectOption(customValue.trim());
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-md animate-fade-in">
      <div className="w-full max-w-lg rounded-2xl glass-panel p-6 border border-emerald-500/30 shadow-glow-emerald animate-slide-up">
        {/* Header */}
        <div className="flex items-start justify-between gap-3 pb-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-emerald-500/20 text-emerald-400">
              <HelpCircle className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-bold text-base text-white">
                Précision Juridique Requise
              </h3>
              <p className="text-xs text-slate-400">
                Afin de cibler exactement les textes légaux applicables à votre situation
              </p>
            </div>
          </div>
          <button
            onClick={onCancel}
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Question Prompt */}
        <div className="mt-4 p-3 rounded-xl bg-slate-900/80 border border-slate-800 text-sm font-medium text-slate-100 leading-relaxed">
          {question.prompt}
        </div>

        {/* Options List */}
        <div className="mt-4 space-y-2 max-h-60 overflow-y-auto pr-1">
          {question.options.map((opt, idx) => (
            <label
              key={idx}
              className={`flex items-center gap-3 p-3 rounded-xl border text-xs sm:text-sm font-medium cursor-pointer transition-all ${
                selectedOption === opt
                  ? 'bg-emerald-500/15 border-emerald-400 text-emerald-300 shadow-sm'
                  : 'bg-slate-900/50 border-slate-800 text-slate-300 hover:bg-slate-800/80 hover:border-slate-700'
              }`}
            >
              <input
                type="radio"
                name="clarification_opt"
                value={opt}
                checked={selectedOption === opt}
                onChange={() => {
                  setSelectedOption(opt);
                  setCustomValue('');
                }}
                className="w-4 h-4 text-emerald-500 bg-slate-800 border-slate-700 focus:ring-0 cursor-pointer"
              />
              <span className="leading-snug">{opt}</span>
            </label>
          ))}
        </div>

        {/* Custom Write-in Input */}
        <div className="mt-4">
          <input
            type="text"
            value={customValue}
            onChange={(e) => {
              setCustomValue(e.target.value);
              setSelectedOption('');
            }}
            placeholder="Ou précisez autrement votre cas..."
            className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-800 text-xs sm:text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-emerald-500 transition-colors"
          />
        </div>

        {/* Actions */}
        <div className="mt-6 flex items-center justify-end gap-3 pt-4 border-t border-slate-800">
          <button
            type="button"
            onClick={onCancel}
            className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-300 text-xs sm:text-sm font-medium transition-colors cursor-pointer"
          >
            Annuler
          </button>
          <button
            type="button"
            disabled={!selectedOption && !customValue.trim()}
            onClick={handleConfirm}
            className="flex items-center gap-2 px-4 py-2 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 hover:from-emerald-400 hover:to-teal-500 text-white text-xs sm:text-sm font-semibold shadow-md transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
          >
            <span>Continuer la recherche</span>
            <ArrowRight className="w-4 h-4" />
          </button>
        </div>
      </div>
    </div>
  );
};
