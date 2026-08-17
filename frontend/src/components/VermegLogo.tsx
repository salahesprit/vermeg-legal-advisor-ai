import React from 'react';

interface VermegLogoProps {
  className?: string;
  size?: 'sm' | 'md' | 'lg' | 'xl';
  showTagline?: boolean;
}

export const VermegLogo: React.FC<VermegLogoProps> = ({
  className = '',
  size = 'md',
  showTagline = false,
}) => {
  const sizeClasses = {
    sm: 'h-6',
    md: 'h-8',
    lg: 'h-11',
    xl: 'h-16',
  };

  return (
    <div className={`inline-flex flex-col ${className}`}>
      <div className={`inline-flex items-center gap-1 ${sizeClasses[size]}`}>
        {/* Exact Vermeg Brand Vector Logo */}
        <svg
          viewBox="0 0 240 60"
          className="h-full w-auto select-none"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          {/* Red Slash Brand Mark */}
          <line
            x1="22"
            y1="48"
            x2="38"
            y2="12"
            stroke="#EF3E36"
            strokeWidth="8"
            strokeLinecap="round"
          />
          
          {/* "vermeg" Typography in crisp geometric curves */}
          <text
            x="50"
            y="43"
            fill="currentColor"
            fontFamily="'Outfit', 'Inter', system-ui, -apple-system, sans-serif"
            fontSize="44"
            fontWeight="800"
            letterSpacing="-1.5px"
            className="text-white"
          >
            vermeg
          </text>
        </svg>
      </div>
      {showTagline && (
        <span className="text-[10px] text-slate-400 font-semibold tracking-wider uppercase -mt-0.5">
          Technology For Financial Services
        </span>
      )}
    </div>
  );
};
