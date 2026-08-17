import React, { useState } from 'react';
import { AlertTriangle, ArrowRight, X } from 'lucide-react';
import type { ClarificationQuestion } from '../services/api';

interface ClarificationInlineProps {
  question: ClarificationQuestion;
  onSelectOption: (option: string) => void;
  onCancel: () => void;
}

export const ClarificationInline: React.FC<ClarificationInlineProps> = ({
  question,
  onSelectOption,
  onCancel,
}) => {
  const [customValue, setCustomValue] = useState('');
  const [selectedOption, setSelectedOption] = useState<string>('');

  const handleSubmit = (optionToSubmit?: string) => {
    const val = optionToSubmit || selectedOption || customValue.trim();
    if (val) {
      onSelectOption(val);
    }
  };

  return (
    <div className="w-full mb-4 p-5 rounded-2xl bg-amber-500/10 border-2 border-amber-500/40 shadow-glow-emerald animate-fade-in">
      {/* Header */}
      <div className="flex items-start justify-between gap-3 pb-3 border-b border-amber-500/20">
        <div className="flex items-center gap-2 text-amber-400">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <span className="font-bold text-sm tracking-wide uppercase">
            ⚠ Précision nécessaire
          </span>
        </div>
        <button
          type="button"
          onClick={onCancel}
          className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800/80 transition-colors"
          title="Annuler la clarification"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Prompt Question */}
      <div className="mt-3 text-slate-100 font-semibold text-sm sm:text-base leading-relaxed">
        {question.prompt}
      </div>

      {/* Selectable Options Pills */}
      {question.options && question.options.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {question.options.map((opt, idx) => {
            const isSelected = selectedOption === opt;
            return (
              <button
                key={idx}
                type="button"
                onClick={() => {
                  setSelectedOption(opt);
                  setCustomValue('');
                  handleSubmit(opt);
                }}
                className={`px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold border transition-all cursor-pointer shadow-sm ${
                  isSelected
                    ? 'bg-emerald-500 text-slate-950 border-emerald-400 font-bold scale-105'
                    : 'bg-slate-900/90 text-slate-200 border-slate-700 hover:border-emerald-500 hover:bg-slate-800'
                }`}
              >
                {opt}
              </button>
            );
          })}
        </div>
      )}

      {/* Custom input option */}
      <div className="mt-3 flex items-center gap-2 pt-2">
        <input
          type="text"
          value={customValue}
          onChange={(e) => {
            setCustomValue(e.target.value);
            setSelectedOption('');
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              handleSubmit();
            }
          }}
          placeholder="Ou précisez autrement votre cas..."
          className="flex-1 px-3 py-2 rounded-xl bg-slate-900/90 border border-slate-700 text-xs sm:text-sm text-slate-100 placeholder-slate-400 focus:outline-none focus:border-amber-400 transition-colors"
        />
        {customValue.trim() && (
          <button
            type="button"
            onClick={() => handleSubmit()}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-gradient-to-r from-amber-500 to-emerald-600 hover:from-amber-400 hover:to-emerald-500 text-slate-950 font-bold text-xs sm:text-sm transition-all"
          >
            <span>Valider</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
    </div>
  );
};
