import React, { useState, useRef } from 'react';
import {
  FileText,
  Download,
  ExternalLink,
  Maximize2,
  Minimize2,
  RefreshCw,
  Sparkles,
} from 'lucide-react';
import { apiService } from '../services/api';

interface OfficialPdfViewerProps {
  documentId: string;
  documentTitle?: string;
  fileName?: string;
}

export const OfficialPdfViewer: React.FC<OfficialPdfViewerProps> = ({
  documentId,
  documentTitle = 'Document PDF Officiel',
  fileName,
}) => {
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [reloadKey, setReloadKey] = useState<number>(0);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const containerRef = useRef<HTMLDivElement | null>(null);

  // URL du flux PDF officiel (servi par FastAPI avec Content-Type: application/pdf)
  const pdfStreamUrl = `/api/documents/${encodeURIComponent(documentId)}/pdf#toolbar=1&navpanes=1`;
  const downloadUrl = apiService.getDocumentDownloadUrl(documentId);
  const actualFileName = fileName || `${documentId}.pdf`;

  const toggleFullscreen = () => {
    if (!containerRef.current) return;
    if (!document.fullscreenElement) {
      containerRef.current.requestFullscreen().catch(() => {});
      setIsFullscreen(true);
    } else {
      document.exitFullscreen().catch(() => {});
      setIsFullscreen(false);
    }
  };

  const handleRefresh = () => {
    setIsLoading(true);
    setReloadKey((prev) => prev + 1);
  };

  return (
    <div
      ref={containerRef}
      className={`rounded-2xl glass-panel border border-slate-800 shadow-2xl overflow-hidden animate-fade-in flex flex-col ${
        isFullscreen ? 'fixed inset-0 z-50 bg-slate-950 rounded-none' : 'h-[820px]'
      }`}
    >
      {/* Top Header Controls Bar */}
      <div className="p-3 bg-slate-900/95 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs z-10">
        {/* Document Title & Badge */}
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 shrink-0">
            <FileText className="w-4 h-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-bold text-slate-100 truncate text-xs sm:text-sm">
                {documentTitle}
              </span>
              <span className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                <Sparkles className="w-2.5 h-2.5" />
                Officiel JORT
              </span>
            </div>
            <span className="text-[11px] text-slate-400 font-mono hidden md:inline">
              {actualFileName}
            </span>
          </div>
        </div>

        {/* Action Buttons Toolbar */}
        <div className="flex items-center gap-2 shrink-0">
          {/* Refresh Viewer */}
          <button
            type="button"
            onClick={handleRefresh}
            className="p-2 rounded-xl bg-slate-950/90 hover:bg-slate-800 border border-slate-800 text-slate-300 hover:text-white transition-all cursor-pointer"
            title="Recharger le document"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin text-emerald-400' : ''}`} />
          </button>

          {/* Open in New Tab */}
          <a
            href={pdfStreamUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1.5 px-3 py-2 rounded-xl bg-slate-950/90 hover:bg-slate-800 border border-slate-800 text-slate-200 hover:text-white transition-all text-xs cursor-pointer"
            title="Ouvrir dans un nouvel onglet"
          >
            <ExternalLink className="w-3.5 h-3.5 text-slate-300" />
            <span className="hidden sm:inline font-medium">Nouvel onglet</span>
          </a>

          {/* Fullscreen Button */}
          <button
            type="button"
            onClick={toggleFullscreen}
            className="p-2 rounded-xl bg-slate-950/90 hover:bg-slate-800 border border-slate-800 text-slate-300 hover:text-white transition-all cursor-pointer"
            title={isFullscreen ? 'Quitter le plein écran' : 'Plein écran'}
          >
            {isFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>

          {/* Explicit Download Action */}
          <a
            href={downloadUrl}
            download={actualFileName}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-xs shadow-md hover:shadow-emerald-500/20 transition-all cursor-pointer"
            title="Télécharger le fichier PDF certifié"
          >
            <Download className="w-3.5 h-3.5 text-slate-950" />
            <span className="hidden sm:inline">Télécharger</span>
          </a>
        </div>
      </div>

      {/* Main Native PDF View Container */}
      <div className="flex-1 w-full bg-slate-950 relative overflow-hidden">
        {isLoading && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-3 bg-slate-950/80 backdrop-blur-sm text-slate-300 text-xs">
            <div className="w-8 h-8 border-2 border-emerald-500/30 border-t-emerald-400 rounded-full animate-spin" />
            <span className="font-medium">Chargement du document certifié...</span>
          </div>
        )}

        {/* Native Browser PDF Engine Iframe */}
        <iframe
          key={`${documentId}-${reloadKey}`}
          src={pdfStreamUrl}
          className="w-full h-full border-0 bg-slate-900"
          title={documentTitle}
          onLoad={() => setIsLoading(false)}
        />
      </div>
    </div>
  );
};
