'use client';

import React from 'react';
import { googleSignInUrl } from '@/lib/api';

interface SignInProps {
  notice: 'failed' | 'not_set_up' | null;
}

const NOTICES = {
  failed: "Sign-in didn't finish. Please try again.",
  not_set_up: "Google sign-in isn't set up on this server yet.",
} as const;

/** The first screen when nobody is signed in. */
export const SignIn: React.FC<SignInProps> = ({ notice }) => (
  <main className="min-h-screen flex items-center justify-center px-4 py-10 bg-page text-ink font-serif">
    <div className="w-full max-w-md text-center">
      <h1 className="text-4xl font-semibold tracking-tight">Echo</h1>
      <p className="text-sm text-muted mt-3 leading-relaxed">Sign in to open your own private bookshelf.</p>
      <div className="mt-8 bg-paper border border-hairline rounded p-6 space-y-4">
        {notice && (
          <p role="status" className="text-xs px-3 py-2 rounded border border-ink text-ink">
            {NOTICES[notice]}
          </p>
        )}
        <button
          type="button"
          onClick={() => {
            window.location.href = googleSignInUrl();
          }}
          className="w-full px-4 py-3 rounded border border-ink bg-transparent text-ink text-sm font-semibold hover:bg-page transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
        >
          Sign in with Google
        </button>
      </div>
    </div>
  </main>
);
