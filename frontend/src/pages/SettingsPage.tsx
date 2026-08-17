import React, { useState } from 'react';
import {
  Sparkles,
  HelpCircle,
  FileCheck,
  Check,
  Shield,
} from 'lucide-react';

export const SettingsPage: React.FC = () => {
  const [defaultLlm, setDefaultLlm] = useState(true);
  const [autoClarify, setAutoClarify] = useState(true);
  const [targetYears, setTargetYears] = useState<number[]>([2024, 2025]);
  const [savedSuccess, setSavedSuccess] = useState(false);

  const availableYears = [2019, 2020, 2021, 2022, 2023, 2024, 2025];

  const toggleYear = (year: number) => {
    setTargetYears((prev) =>
      prev.includes(year) ? prev.filter((y) => y !== year) : [...prev, year].sort()
    );
  };

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setSavedSuccess(true);
    setTimeout(() => setSavedSuccess(false), 3000);
  };

  return (
    <div className="w-full max-w-4xl mx-auto py-6 px-4 sm:px-6 lg:px-8 space-y-6 animate-fade-in">
      {/* Header */}
      <div className="pb-4 border-b border-slate-800/80">
        <h2 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
          Paramètres & Aide
        </h2>
        <p className="text-xs sm:text-sm text-slate-400 mt-1">
          Configurez le comportement par défaut de votre assistant et consultez la documentation.
        </p>
      </div>

      {savedSuccess && (
        <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 text-xs flex items-center gap-2 animate-fade-in">
          <Check className="w-4 h-4 text-emerald-400" />
          <span>Paramètres enregistrés avec succès !</span>
        </div>
      )}

      <form onSubmit={handleSave} className="space-y-6">
        {/* RAG Settings Card */}
        <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-5">
          <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-emerald-400" />
            Paramètres du moteur RAG
          </h3>

          <div className="space-y-4 text-xs">
            {/* LLM Synthesis Toggle */}
            <label className="flex items-center justify-between p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 cursor-pointer">
              <div className="space-y-0.5">
                <span className="font-semibold text-slate-200 block">
                  Activer la synthèse SLM Ministral 8B
                </span>
                <span className="text-slate-400 text-[11px]">
                  Génère une réponse rédigée en langage naturel basée sur les textes officiels indexés.
                </span>
              </div>
              <input
                type="checkbox"
                checked={defaultLlm}
                onChange={(e) => setDefaultLlm(e.target.checked)}
                className="w-4 h-4 rounded bg-slate-800 border-slate-700 text-emerald-500 focus:ring-0 cursor-pointer"
              />
            </label>

            {/* Auto Clarification */}
            <label className="flex items-center justify-between p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 cursor-pointer">
              <div className="space-y-0.5">
                <span className="font-semibold text-slate-200 block">
                  Détection automatique des ambiguïtés (Clarification)
                </span>
                <span className="text-slate-400 text-[11px]">
                  Permet au moteur de poser une question de précision géographique ou de statut si nécessaire.
                </span>
              </div>
              <input
                type="checkbox"
                checked={autoClarify}
                onChange={(e) => setAutoClarify(e.target.checked)}
                className="w-4 h-4 rounded bg-slate-800 border-slate-700 text-emerald-500 focus:ring-0 cursor-pointer"
              />
            </label>

            {/* Target Years */}
            <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-800 space-y-2">
              <span className="font-semibold text-slate-200 block">
                Lois de finances ciblées par défaut :
              </span>
              <div className="flex flex-wrap gap-2 pt-1">
                {availableYears.map((yr) => (
                  <button
                    key={yr}
                    type="button"
                    onClick={() => toggleYear(yr)}
                    className={`px-3 py-1.5 rounded-lg border text-xs transition-all cursor-pointer ${
                      targetYears.includes(yr)
                        ? 'bg-emerald-500 text-slate-950 font-bold border-emerald-400'
                        : 'bg-slate-800 text-slate-300 border-slate-700 hover:border-slate-600'
                    }`}
                  >
                    LF {yr}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="pt-2">
            <button
              type="submit"
              className="py-2.5 px-5 rounded-xl bg-gradient-to-r from-emerald-500 to-teal-600 hover:from-emerald-400 hover:to-teal-500 text-slate-950 font-bold text-xs shadow-md transition-all cursor-pointer"
            >
              Enregistrer les préférences RAG
            </button>
          </div>
        </div>

        {/* Help & Support Card */}
        <div className="p-6 rounded-2xl glass-panel border border-slate-800 space-y-4">
          <h3 className="text-sm font-bold text-white uppercase tracking-wider flex items-center gap-2">
            <HelpCircle className="w-4 h-4 text-emerald-400" />
            Aide & Documentation
          </h3>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-1.5">
              <h4 className="font-bold text-slate-200 flex items-center gap-2">
                <FileCheck className="w-4 h-4 text-emerald-400" />
                Comment poser une question ?
              </h4>
              <p className="text-slate-400 text-[11px] leading-relaxed">
                Formulez votre requête en précisant si possible la région (ex: Tozeur, Radès), le secteur d'activité ou le statut de résidence pour un ciblage optimal.
              </p>
            </div>

            <div className="p-4 rounded-xl bg-slate-900/60 border border-slate-800 space-y-1.5">
              <h4 className="font-bold text-slate-200 flex items-center gap-2">
                <Shield className="w-4 h-4 text-emerald-400" />
                Validité des sources
              </h4>
              <p className="text-slate-400 text-[11px] leading-relaxed">
                Toutes les réponses sont strictement appuyées sur les textes légaux officiels publiés au JORT et dans les codes tunisiens en vigueur.
              </p>
            </div>
          </div>
        </div>
      </form>
    </div>
  );
};
