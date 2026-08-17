import React from 'react';
import {
  Landmark,
  TrendingUp,
  ArrowLeftRight,
  Building2,
  ScrollText,
  Scale,
  FileCheck,
  ShieldCheck,
} from 'lucide-react';

export const LegalBackgroundPattern: React.FC = () => {
  return (
    <div className="fixed inset-0 pointer-events-none overflow-hidden z-0 select-none">
      {/* 1. Ambient Dynamic Light Orbs */}
      <div className="absolute -top-32 -left-32 w-96 h-96 bg-red-600/10 rounded-full blur-3xl animate-pulse" />
      <div className="absolute top-1/3 -right-32 w-[30rem] h-[30rem] bg-emerald-500/10 rounded-full blur-3xl animate-pulse" style={{ animationDuration: '8s' }} />
      <div className="absolute -bottom-32 left-1/4 w-96 h-96 bg-cyan-500/10 rounded-full blur-3xl animate-pulse" style={{ animationDuration: '10s' }} />

      {/* 2. Delicate Background Geometric Grid Mesh */}
      <div
        className="absolute inset-0 opacity-[0.03]"
        style={{
          backgroundImage: `linear-gradient(to right, #ffffff 1px, transparent 1px), linear-gradient(to bottom, #ffffff 1px, transparent 1px)`,
          backgroundSize: '48px 48px',
        }}
      />

      {/* 3. Floating Legal Domain Badge Pills & Watermarks */}

      {/* Top Left: Loi de Finances & Fiscalité */}
      <div className="absolute top-12 left-8 md:left-16 animate-float-slow opacity-60 hover:opacity-100 transition-opacity">
        <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-2xl bg-slate-900/80 border border-emerald-500/20 backdrop-blur-md shadow-lg">
          <div className="p-1.5 rounded-xl bg-emerald-500/15 text-emerald-400">
            <Landmark className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-200">Lois de Finances</span>
              <span className="text-[9px] px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-300 font-mono">LF 2025</span>
            </div>
            <p className="text-[10px] text-slate-400">Fiscalité, TVA, IS & JORT</p>
          </div>
        </div>
      </div>

      {/* Top Right: Loi sur l'Investissement */}
      <div className="absolute top-16 right-8 md:right-24 animate-float-delayed opacity-60 hover:opacity-100 transition-opacity">
        <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-2xl bg-slate-900/80 border border-amber-500/20 backdrop-blur-md shadow-lg">
          <div className="p-1.5 rounded-xl bg-amber-500/15 text-amber-400">
            <TrendingUp className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-200">Investissement Tunisien</span>
              <span className="text-[9px] px-1.5 py-0.2 rounded bg-amber-500/20 text-amber-300 font-mono">Loi 2016-71</span>
            </div>
            <p className="text-[10px] text-slate-400">Primes régionales ZDR & TIA</p>
          </div>
        </div>
      </div>

      {/* Middle Left: Code des Changes & Devises */}
      <div className="absolute top-1/2 left-4 md:left-12 -translate-y-1/2 animate-float-reverse opacity-55 hover:opacity-100 transition-opacity">
        <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-2xl bg-slate-900/80 border border-cyan-500/20 backdrop-blur-md shadow-lg">
          <div className="p-1.5 rounded-xl bg-cyan-500/15 text-cyan-400">
            <ArrowLeftRight className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-200">Code des Changes</span>
              <span className="text-[9px] px-1.5 py-0.2 rounded bg-cyan-500/20 text-cyan-300 font-mono">BCT</span>
            </div>
            <p className="text-[10px] text-slate-400">Devises, Transferts & Comptes INR</p>
          </div>
        </div>
      </div>

      {/* Middle Right: Code des Sociétés Commerciales */}
      <div className="absolute top-1/2 right-4 md:right-14 -translate-y-1/2 animate-float-slow opacity-55 hover:opacity-100 transition-opacity">
        <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-2xl bg-slate-900/80 border border-indigo-500/20 backdrop-blur-md shadow-lg">
          <div className="p-1.5 rounded-xl bg-indigo-500/15 text-indigo-400">
            <Building2 className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-200">Code des Sociétés</span>
              <span className="text-[9px] px-1.5 py-0.2 rounded bg-indigo-500/20 text-indigo-300 font-mono">CSC</span>
            </div>
            <p className="text-[10px] text-slate-400">Statuts SARL, SUARL & SA</p>
          </div>
        </div>
      </div>

      {/* Bottom Left: Décrets & Circulaires */}
      <div className="absolute bottom-12 left-6 md:left-20 animate-float-delayed opacity-50 hover:opacity-100 transition-opacity">
        <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-2xl bg-slate-900/80 border border-purple-500/20 backdrop-blur-md shadow-lg">
          <div className="p-1.5 rounded-xl bg-purple-500/15 text-purple-400">
            <ScrollText className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-200">Décrets & Arrêtés</span>
              <span className="text-[9px] px-1.5 py-0.2 rounded bg-purple-500/20 text-purple-300 font-mono">JORT</span>
            </div>
            <p className="text-[10px] text-slate-400">Textes d'application réglementaires</p>
          </div>
        </div>
      </div>

      {/* Bottom Right: Justice & RAG Certifié */}
      <div className="absolute bottom-10 right-6 md:right-20 animate-float-reverse opacity-50 hover:opacity-100 transition-opacity">
        <div className="flex items-center gap-2.5 px-3.5 py-2 rounded-2xl bg-slate-900/80 border border-emerald-500/20 backdrop-blur-md shadow-lg">
          <div className="p-1.5 rounded-xl bg-emerald-500/15 text-emerald-400">
            <Scale className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-bold text-slate-200">Doctrines & RAG Validé</span>
              <span className="text-[9px] px-1.5 py-0.2 rounded bg-emerald-500/20 text-emerald-300 font-mono">IA</span>
            </div>
            <p className="text-[10px] text-slate-400">Ministral 8B • BGE-M3 Rerank</p>
          </div>
        </div>
      </div>

      {/* 4. Large Watermark Outline SVG Icons in the deep background */}
      <div className="absolute top-1/4 left-1/3 opacity-[0.03] text-emerald-400">
        <Landmark className="w-72 h-72" />
      </div>
      <div className="absolute bottom-1/4 right-1/3 opacity-[0.03] text-cyan-400">
        <FileCheck className="w-72 h-72" />
      </div>
      <div className="absolute top-10 right-1/4 opacity-[0.025] text-amber-400">
        <ShieldCheck className="w-64 h-64" />
      </div>
    </div>
  );
};
