'use client';

import React from 'react';
import { Sparkles, LogIn } from 'lucide-react';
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
          Sign in to open your own private bookshelf.
        </p>
      </div>
      <div className="bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 sm:p-7 shadow-2xl text-slate-200 space-y-4">
        {notice && (
          <p role="status" className="text-xs px-3 py-2 rounded-xl border bg-rose-950/40 border-rose-800/50 text-rose-300">
            {NOTICES[notice]}
          </p>
        )}
        <button
          type="button"
          onClick={() => {
            window.location.href = googleSignInUrl();
          }}
          className="w-full flex items-center justify-center gap-2 px-4 py-3 rounded-xl bg-amber-500 hover:bg-amber-400 text-black text-sm font-bold transition"
        >
          <LogIn className="w-4 h-4" aria-hidden="true" />
          <span>Sign in with Google</span>
        </button>
      </div>
    </div>
  </main>
);
