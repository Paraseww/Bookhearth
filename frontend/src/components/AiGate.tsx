'use client';

import React from 'react';
import { ModelConfigResponse } from '@/lib/types';
import { AiSignInPanel } from './ClaudeAccountModal';

interface AiGateProps {
  config: ModelConfigResponse | null;
  /** Called once a Claude account is connected and in use. */
  onReady: () => void;
}

/** The first screen: Echo needs a connected Claude account before anything else. */
export const AiGate: React.FC<AiGateProps> = ({ config, onReady }) => (
  <main className="min-h-screen flex items-center justify-center px-4 py-10 bg-page text-ink font-serif">
    <div className="w-full max-w-lg">
      <div className="text-center mb-8">
        <h1 className="text-3xl font-semibold tracking-tight">Sign in to Claude</h1>
        <p className="text-sm text-muted mt-3 leading-relaxed">
          Echo uses your Claude account to check your books and prepare them for listening. Connect it to begin.
        </p>
      </div>
      <div className="bg-paper border border-hairline rounded p-6 sm:p-7 text-ink">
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
