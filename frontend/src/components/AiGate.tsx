'use client';

import React from 'react';
import { Sparkles } from 'lucide-react';
import { ModelConfigResponse } from '@/lib/types';
import { AiSignInPanel } from './AiGatewayModal';

interface AiGateProps {
  config: ModelConfigResponse | null;
  /** Called once a Claude account is connected and in use. */
  onReady: () => void;
}

/** The first screen: Echo needs a connected Claude account before anything else. */
export const AiGate: React.FC<AiGateProps> = ({ config, onReady }) => (
  <main className="min-h-screen flex items-center justify-center px-4 py-10 bg-[#121316] text-[#DDD7CE]">
    <div className="w-full max-w-lg">
      <div className="text-center mb-8">
        <div className="w-12 h-12 mx-auto mb-4 rounded-2xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
          <Sparkles className="w-6 h-6" aria-hidden="true" />
        </div>
        <span className="text-xs font-bold tracking-widest uppercase text-amber-500 block mb-1.5">
          Echo Literary Reader
        </span>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">Welcome to Echo</h1>
        <p className="text-sm text-slate-400 mt-2 leading-relaxed">
          Echo uses your Claude account to check your books and prepare them for listening. Connect it to begin.
        </p>
      </div>
      <div className="bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 sm:p-7 shadow-2xl text-slate-200">
        <AiSignInPanel
          config={config}
          onConfigUpdated={(updated) => {
            if (updated.configured) onReady();
          }}
        />
      </div>
    </div>
  </main>
);
