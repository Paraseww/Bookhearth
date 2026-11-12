'use client';

import React from 'react';
import { Volume2, Sparkles, Sliders, ExternalLink, Activity } from 'lucide-react';
import { ModelConfigResponse } from '@/lib/types';

interface HeaderProps {
  modelConfig: ModelConfigResponse | null;
  onOpenModelModal: () => void;
  backendOnline: boolean;
}

export const Header: React.FC<HeaderProps> = ({
  modelConfig,
  onOpenModelModal,
  backendOnline,
}) => {
  const activeProvider = modelConfig?.providers?.find(
    (p) => p.id === modelConfig.active_provider
  );

  return (
    <header className="sticky top-0 z-30 w-full backdrop-blur-xl bg-[#0B0F17]/85 border-b border-slate-800/80 px-4 sm:px-8 py-3.5 transition-all">
      <div className="max-w-7xl mx-auto flex items-center justify-between gap-4">
        {/* Brand Logo & Name */}
        <div className="flex items-center gap-3">
          <div className="relative flex items-center justify-center w-10 h-10 rounded-2xl bg-gradient-to-tr from-indigo-600 via-indigo-500 to-cyan-400 p-0.5 shadow-lg shadow-indigo-500/25">
            <div className="w-full h-full bg-[#0B0F17] rounded-[14px] flex items-center justify-center">
              <span className="text-indigo-400 font-black tracking-tight text-lg">◖e◗</span>
            </div>
            {/* Ambient soundwave pulses */}
            <span className="absolute -top-0.5 -right-0.5 flex h-3 w-3">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-cyan-400 opacity-75"></span>
              <span className="relative inline-flex rounded-full h-3 w-3 bg-cyan-500"></span>
            </span>
          </div>

          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-extrabold tracking-tight bg-gradient-to-r from-white via-slate-100 to-slate-400 bg-clip-text text-transparent">
                Echo
              </h1>
              <span className="text-[10px] uppercase font-bold tracking-widest px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                Audiobook AI
              </span>
            </div>
            <p className="text-xs text-slate-400 hidden sm:block">
              Turn any book into a cinematic audio experience
            </p>
          </div>
        </div>

        {/* Right Action Hub */}
        <div className="flex items-center gap-2.5 sm:gap-3">
          {/* Backend Status Indicator */}
          <div className="hidden md:flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900/80 border border-slate-800 text-xs">
            <span
              className={`w-2 h-2 rounded-full ${
                backendOnline ? 'bg-emerald-400 shadow-sm shadow-emerald-400/50' : 'bg-rose-500'
              }`}
            />
            <span className="text-slate-400 text-[11px] font-medium">
              {backendOnline ? 'Engine Online' : 'Connecting...'}
            </span>
          </div>

          {/* AI Gateway Switcher Pill (OpenMaus Hub) */}
          <button
            onClick={onOpenModelModal}
            className="flex items-center gap-2 px-3.5 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800/90 border border-slate-700/80 hover:border-indigo-500/60 text-slate-200 text-xs font-medium transition shadow-sm group"
            title="Configure Universal AI Gateway & Model Presets"
          >
            <Sparkles className="w-3.5 h-3.5 text-indigo-400 group-hover:rotate-12 transition-transform" />
            <div className="flex items-center gap-1.5">
              <span className="font-semibold text-slate-100">
                {activeProvider?.name || 'AI Gateway'}
              </span>
              <span className="text-[11px] text-slate-400 hidden lg:inline">
                ({activeProvider?.configured ? 'Auto-Routed' : 'Connect AI'})
              </span>
            </div>
            <Sliders className="w-3 h-3 text-slate-500 ml-0.5" />
          </button>

          {/* OpenAPI Docs Link */}
          <a
            href="/docs"
            target="_blank"
            rel="noopener noreferrer"
            className="hidden sm:flex items-center gap-1 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-400 hover:text-slate-200 border border-slate-800 text-xs font-medium transition"
          >
            <span>API Docs</span>
            <ExternalLink className="w-3 h-3" />
          </a>
        </div>
      </div>
    </header>
  );
};

