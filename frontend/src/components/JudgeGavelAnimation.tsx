import React, { useState } from 'react';
import { Sparkles } from 'lucide-react';

interface JudgeGavelAnimationProps {
  className?: string;
  interactive?: boolean;
}

export const JudgeGavelAnimation: React.FC<JudgeGavelAnimationProps> = ({
  className = '',
  interactive = true,
}) => {
  const [isManualStriking, setIsManualStriking] = useState(false);

  const playGavelKnock = () => {
    try {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (!AudioCtx) return;
      const ctx = new AudioCtx();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();

      osc.type = 'triangle';
      osc.frequency.setValueAtTime(160, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(45, ctx.currentTime + 0.09);

      gain.gain.setValueAtTime(0.25, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.09);

      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.09);
    } catch {
      // Ignorer si les permissions audio du navigateur bloquent
    }
  };

  const handleManualStrike = () => {
    if (!interactive || isManualStriking) return;
    setIsManualStriking(true);
    // Déclencher le son au moment précis de l'impact (200ms après le départ)
    setTimeout(playGavelKnock, 210);
    setTimeout(() => setIsManualStriking(false), 850);
  };

  return (
    <div
      onClick={handleManualStrike}
      className={`relative flex flex-col items-center justify-center select-none cursor-pointer group ${className}`}
      title={interactive ? 'Cliquez pour faire retentir le marteau de justice !' : undefined}
    >
      {/* Subtle Ambient Atmosphere */}
      <div className="absolute inset-0 bg-gradient-to-t from-emerald-500/10 via-amber-500/5 to-transparent rounded-full blur-3xl pointer-events-none" />

      {/* SVG Canvas (340 x 240) */}
      <svg
        viewBox="0 0 340 240"
        className="w-64 sm:w-80 h-auto drop-shadow-2xl overflow-visible"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <defs>
          {/* Wood Body Gradients */}
          <linearGradient id="mahogany-body" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#8d3d19" />
            <stop offset="25%" stopColor="#5c2008" />
            <stop offset="60%" stopColor="#381103" />
            <stop offset="100%" stopColor="#1a0601" />
          </linearGradient>

          <linearGradient id="wood-sheen-diag" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#381103" />
            <stop offset="20%" stopColor="#8d3d19" />
            <stop offset="45%" stopColor="#e37e49" />
            <stop offset="70%" stopColor="#7a2e10" />
            <stop offset="100%" stopColor="#2c0b02" />
          </linearGradient>

          <linearGradient id="soundblock-wood" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#2e0c03" />
            <stop offset="20%" stopColor="#752b0f" />
            <stop offset="50%" stopColor="#ba5d2b" />
            <stop offset="80%" stopColor="#752b0f" />
            <stop offset="100%" stopColor="#240801" />
          </linearGradient>

          {/* Brass Gold Metal Gradients */}
          <linearGradient id="brass-gold-diag" x1="0" y1="1" x2="1" y2="0">
            <stop offset="0%" stopColor="#784f0a" />
            <stop offset="25%" stopColor="#f7d070" />
            <stop offset="45%" stopColor="#fffbe8" />
            <stop offset="70%" stopColor="#d49b28" />
            <stop offset="100%" stopColor="#5c3b06" />
          </linearGradient>

          <radialGradient id="table-shadow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="rgba(0,0,0,0.85)" />
            <stop offset="60%" stopColor="rgba(0,0,0,0.3)" />
            <stop offset="100%" stopColor="rgba(0,0,0,0)" />
          </radialGradient>
        </defs>

        {/* 1. Base Drop Shadow on table under the Sound Block */}
        <ellipse
          cx="115"
          cy="226"
          rx="82"
          ry="12"
          fill="url(#table-shadow)"
          className="animate-block-realistic"
        />

        {/* 2. Sound Block (Socle de marteau de juge — au sol) */}
        <g className="animate-block-realistic">
          {/* Base Lower Tier */}
          <rect
            x="40"
            y="202"
            width="150"
            height="18"
            rx="9"
            fill="url(#soundblock-wood)"
            stroke="#1c0701"
            strokeWidth="1"
          />
          <path
            d="M 48 204 Q 115 200 182 204"
            stroke="#f29563"
            strokeWidth="1.2"
            strokeLinecap="round"
            opacity="0.6"
          />

          {/* Upper Striking Plateau */}
          <rect
            x="50"
            y="185"
            width="130"
            height="20"
            rx="10"
            fill="url(#soundblock-wood)"
            stroke="#210802"
            strokeWidth="1"
          />
          {/* Upper Plateau Highlight Rim */}
          <path
            d="M 58 187 Q 115 183 172 187"
            stroke="#ffb085"
            strokeWidth="1.8"
            strokeLinecap="round"
            opacity="0.8"
          />
          {/* Striking Center Plate */}
          <ellipse
            cx="115"
            cy="187"
            rx="52"
            ry="4.5"
            fill="#571e08"
            opacity="0.4"
          />
        </g>

        {/* 3. Impact Shockwave Emitted on the Sound Block (115, 185) */}
        <g className="animate-shockwave-realistic pointer-events-none">
          <ellipse
            cx="115"
            cy="185"
            rx="46"
            ry="12"
            fill="none"
            stroke="#10b981"
            strokeWidth="3"
            opacity="0.9"
          />
          <ellipse
            cx="115"
            cy="185"
            rx="68"
            ry="16"
            fill="none"
            stroke="#fbbf24"
            strokeWidth="1.8"
            opacity="0.6"
          />
        </g>

        {/* 4. Complete Gavel Group:
            - Hand/Pommel holds high at (265, 70)
            - Handle stays diagonal UPWARDS at all times (-26° to -46°)
            - Only the mallet head descends to strike the block!
        */}
        <g
          className={isManualStriking ? 'animate-gavel-manual' : 'animate-gavel-realistic'}
          style={{ transformOrigin: '265px 70px' }}
        >
          {/* --- DIAGONAL GAVEL HANDLE (Maintenu en position haute) --- */}
          <g id="handle">
            {/* Main Handle Shaft extending diagonally from Mallet Head up to Hand Grip */}
            <path
              d="M 125 142 L 260 76 Q 268 72 265 67 Q 261 62 252 66 L 118 132 Z"
              fill="url(#wood-sheen-diag)"
              stroke="#2c0c03"
              strokeWidth="0.8"
            />
            {/* Top Gloss Reflection along the diagonal handle */}
            <path
              d="M 128 136 L 253 71"
              stroke="#ffb58a"
              strokeWidth="2"
              strokeLinecap="round"
              opacity="0.8"
            />

            {/* Neck Collar near Mallet Head */}
            <rect
              x="122"
              y="130"
              width="10"
              height="20"
              rx="3"
              transform="rotate(64 122 130)"
              fill="url(#soundblock-wood)"
              stroke="#240a02"
              strokeWidth="0.8"
            />
            <rect
              x="130"
              y="126"
              width="6"
              height="18"
              rx="2"
              transform="rotate(64 130 126)"
              fill="url(#brass-gold-diag)"
            />

            {/* Upper Grip Collar & Hand Pommel (High position) */}
            <rect
              x="244"
              y="68"
              width="8"
              height="16"
              rx="2.5"
              transform="rotate(64 244 68)"
              fill="url(#soundblock-wood)"
            />
            <circle
              cx="263"
              cy="69"
              r="7"
              fill="url(#wood-sheen-diag)"
              stroke="#210802"
              strokeWidth="0.8"
            />
          </g>

          {/* --- GAVEL MALLET HEAD (Tête orientée pour frapper le socle) --- */}
          <g
            id="mallet-head"
            transform="translate(115, 140) rotate(-26)"
          >
            {/* Top Stepped Wooden Ribs (Upper Cap) */}
            <rect x="-28" y="-48" width="56" height="9" rx="4.5" fill="url(#wood-sheen-diag)" stroke="#2b0d04" strokeWidth="0.8" />
            <path d="M -24 -46 Q 0 -49 24 -46" stroke="#ffb791" strokeWidth="1.2" strokeLinecap="round" opacity="0.8" />
            <rect x="-24" y="-39" width="48" height="8" rx="3.5" fill="url(#soundblock-wood)" stroke="#2b0d04" strokeWidth="0.8" />
            <rect x="-21" y="-31" width="42" height="7" rx="3" fill="url(#wood-sheen-diag)" />

            {/* Central Brass Gold Cylinder */}
            <rect
              x="-20"
              y="-24"
              width="40"
              height="48"
              rx="3"
              fill="url(#brass-gold-diag)"
              stroke="#87580b"
              strokeWidth="1"
            />
            {/* Specular Light Bar */}
            <rect x="-8" y="-24" width="7" height="48" fill="#fffbe8" opacity="0.65" />
            <line x1="-20" y1="-24" x2="20" y2="-24" stroke="#ffd978" strokeWidth="1.5" />
            <line x1="-20" y1="24" x2="20" y2="24" stroke="#87580b" strokeWidth="1.5" />

            {/* Bottom Stepped Wooden Ribs (Striking Face contacting block at y=185) */}
            <rect x="-21" y="24" width="42" height="7" rx="3" fill="url(#wood-sheen-diag)" />
            <rect x="-24" y="31" width="48" height="8" rx="3.5" fill="url(#soundblock-wood)" stroke="#2b0d04" strokeWidth="0.8" />
            <rect x="-28" y="39" width="56" height="9" rx="4.5" fill="url(#wood-sheen-diag)" stroke="#2b0d04" strokeWidth="0.8" />
            <path d="M -24 45 Q 0 48 24 45" stroke="#ffb791" strokeWidth="1.2" strokeLinecap="round" opacity="0.7" />
          </g>
        </g>
      </svg>

      {/* Judicial Authority Badge */}
      <div className="mt-2 flex items-center gap-1.5 px-3.5 py-1.5 rounded-full bg-slate-900/90 border border-emerald-500/30 text-[11px] font-bold text-emerald-400 shadow-lg group-hover:border-emerald-400 group-hover:scale-105 transition-all">
        <Sparkles className="w-3.5 h-3.5 text-amber-400 animate-spin" />
        <span>Autorité Juridique Tunisienne • RAG Certifié</span>
      </div>
    </div>
  );
};
