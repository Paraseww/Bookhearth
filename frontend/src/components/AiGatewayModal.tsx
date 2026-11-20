'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Sparkles,
  Zap,
  X,
  Loader2,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  LogIn,
  LogOut,
  ExternalLink,
  ShieldCheck,
  Monitor,
  UserPlus,
  ArrowLeftRight,
  ArrowLeft,
  Unplug,
} from 'lucide-react';
import {
  ClaudeAccountChoice,
  ClaudeAccountInfo,
  ClaudeEngineStatus,
  ClaudeLoginState,
  ModelConfigResponse,
} from '@/lib/types';
import {
  activateClaude,
  cancelClaudeLogin,
  claudeLogout,
  forgetClaudeAccount,
  getClaudeLoginState,
  getClaudeStatus,
  getModelConfig,
  startClaudeLogin,
  submitClaudeLoginCode,
  updateModelConfig,
  verifyConnection,
} from '@/lib/api';
import { useEscapeKey } from '@/lib/hooks';

interface AiGatewayModalProps {
  isOpen: boolean;
  onClose: () => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

const CLAUDE_ID = 'claude_code';
const SIGN_IN_HOSTS = ['claude.com', 'claude.ai', 'console.anthropic.com', 'platform.claude.com', 'anthropic.com'];

const MODEL_LABELS: Record<string, string> = {
  sonnet: 'Sonnet (recommended)',
  haiku: 'Haiku (fastest, lightest on your plan)',
  opus: 'Opus (most capable, uses your plan fastest)',
  default: "Claude Code's own default model",
};
const FALLBACK_MODELS = ['sonnet', 'haiku', 'opus', 'default'];

type Busy = null | 'load' | 'start' | 'code' | 'cancel' | 'use-system' | 'use-app' | 'model' | 'logout' | 'forget' | 'test';

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

/** Only ever link to Anthropic's own sign-in pages. The backend applies the same rule first. */
export function claudeSignInLink(value: string | null | undefined): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    const host = url.hostname.toLowerCase();
    const trusted = SIGN_IN_HOSTS.some((allowed) => host === allowed || host.endsWith(`.${allowed}`));
    return url.protocol === 'https:' && trusted && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function planLabel(plan: string | null | undefined): string {
  const value = (plan || '').trim();
  return value ? `${value.charAt(0).toUpperCase()}${value.slice(1)} plan` : 'Signed in';
}

function accountLine(info: ClaudeAccountInfo): string {
  return [info.email, planLabel(info.plan)].filter(Boolean).join(' · ');
}

interface AiSignInPanelProps {
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

/**
 * The Claude account choice and sign-in flow. It loads its own status when it appears, so the
 * dialog (switch account / disconnect) and the full-page sign-in screen both render it as is.
 */
export const AiSignInPanel: React.FC<AiSignInPanelProps> = ({ config, onConfigUpdated }) => {
  const [claude, setClaude] = useState<ClaudeEngineStatus | null>(null);
  const [loadFailed, setLoadFailed] = useState<string | null>(null);
  const [login, setLogin] = useState<ClaudeLoginState | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState<Busy>(null);
  const [choosing, setChoosing] = useState(false);
  const [confirmSignOut, setConfirmSignOut] = useState(false);
  const [confirmDisconnect, setConfirmDisconnect] = useState(false);
  const [testResult, setTestResult] = useState<{ success: boolean; msg: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  /** Reloads the Claude accounts and the app-wide AI status shown outside this panel. */
  const refresh = useCallback(
    async (fresh = false) => {
      const [status, modelConfig] = await Promise.all([getClaudeStatus(fresh), getModelConfig()]);
      setClaude(status);
      setLoadFailed(null);
      onConfigUpdated(modelConfig);
    },
    [onConfigUpdated]
  );

  // The latest refresh, so the effect below runs only when the panel mounts. It used to
  // depend on `refresh`, which changes whenever the page re-renders: every refresh then
  // re-rendered the page, re-ran the effect and reset the screen (Switch account bounced back).
  const refreshRef = useRef(refresh);
  useEffect(() => {
    refreshRef.current = refresh;
  });

  // Load fresh status, and pick up a sign-in already in progress, when the panel appears.
  useEffect(() => {
    let cancelled = false;
    setChoosing(false);
    setConfirmSignOut(false);
    setConfirmDisconnect(false);
    setTestResult(null);
    setError(null);
    refreshRef.current(true).catch((err) => {
      if (!cancelled) setLoadFailed(errorText(err, 'Backend unreachable'));
    });
    getClaudeLoginState()
      .then((state) => {
        if (!cancelled && state.phase === 'waiting') setLogin(state);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // While a sign-in is waiting, check every two seconds whether it finished in the browser.
  const waiting = login?.phase === 'waiting';
  useEffect(() => {
    if (!waiting) return;
    let cancelled = false;
    const timer = window.setInterval(async () => {
      try {
        const state = await getClaudeLoginState();
        if (cancelled || state.phase === 'waiting') return;
        setLogin(state);
        if (state.phase === 'succeeded') {
          setCode('');
          setChoosing(false);
          await refresh(true);
        }
      } catch {
        // The next tick tries again.
      }
    }, 2000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [waiting, refresh]);

  const run = async (kind: NonNullable<Busy>, action: () => Promise<void>, fallback: string) => {
    setBusy(kind);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, fallback));
    } finally {
      setBusy(null);
    }
  };

  const handleReload = () =>
    run(
      'load',
      async () => {
        try {
          await refresh(true);
        } catch (err) {
          setLoadFailed(errorText(err, 'Backend unreachable'));
        }
      },
      'Backend unreachable'
    );

  const handleUse = (account: ClaudeAccountChoice) =>
    run(
      account === 'system' ? 'use-system' : 'use-app',
      async () => {
        setTestResult(null);
        await activateClaude(account);
        setChoosing(false);
        await refresh();
      },
      'Could not use that account'
    );

  const handleStart = () =>
    run(
      'start',
      async () => {
        setTestResult(null);
        const state = await startClaudeLogin();
        setLogin(state);
        if (state.phase === 'succeeded') {
          setChoosing(false);
          await refresh(true);
        }
        const link = claudeSignInLink(state.authorization_url);
        if (state.phase === 'waiting' && link) window.open(link, '_blank', 'noopener,noreferrer');
      },
      'Could not start sign-in'
    );

  const handleSubmitCode = () =>
    run(
      'code',
      async () => {
        const state = await submitClaudeLoginCode(code.trim());
        setLogin(state);
        if (state.phase === 'succeeded') {
          setCode('');
          setChoosing(false);
          await refresh(true);
        }
      },
      'Could not finish sign-in'
    );

  const handleCancel = () =>
    run(
      'cancel',
      async () => {
        await cancelClaudeLogin();
        setLogin(null);
        setCode('');
      },
      'Could not cancel sign-in'
    );

  const handleModel = (model: string) =>
    run('model', async () => onConfigUpdated(await updateModelConfig(CLAUDE_ID, model)), 'Could not change the model');

  const handleSignOutApp = () =>
    run(
      'logout',
      async () => {
        await claudeLogout();
        setConfirmSignOut(false);
        setLogin(null);
        setTestResult(null);
        await refresh(true);
      },
      'Could not sign out'
    );

  const handleDisconnect = () =>
    run(
      'forget',
      async () => {
        await forgetClaudeAccount();
        setConfirmDisconnect(false);
        setChoosing(false);
        setTestResult(null);
        await refresh(true);
      },
      'Could not disconnect'
    );

  const handleTest = () =>
    run(
      'test',
      async () => {
        setTestResult(null);
        const res = await verifyConnection(CLAUDE_ID);
        setTestResult({
          success: res.success,
          msg: res.success ? `Claude answered (${Math.round(res.latency_ms ?? 0)} ms)` : res.message,
        });
      },
      'Connection test failed'
    );

  const provider = config?.providers.find((p) => p.id === CLAUDE_ID);
  const models = provider?.popular_models?.length ? provider.popular_models : FALLBACK_MODELS;
  const claudeIsEngine = config?.active_provider === CLAUDE_ID;
  const activeModel = claudeIsEngine ? config?.active_model : undefined;
  const otherEngine =
    config && !claudeIsEngine && config.configured ? config.providers.find((p) => p.id === config.active_provider) : undefined;

  const connected = Boolean(claude?.selected && claude.signed_in);
  const signInLink = claudeSignInLink(login?.authorization_url);

  const primaryButton =
    'px-4 py-2.5 bg-amber-500 hover:bg-amber-400 text-slate-950 text-sm font-bold rounded-xl transition shadow-md shadow-amber-500/20 disabled:opacity-50 flex items-center justify-center gap-2';
  const smallPrimary = `${primaryButton} !py-2 !px-3 !text-xs shrink-0`;
  const quietButton =
    'px-3 py-1.5 rounded-xl bg-slate-800/80 hover:bg-slate-700 text-slate-300 hover:text-white text-xs font-medium flex items-center gap-1.5 border border-slate-700 transition disabled:opacity-50';
  const card = 'p-4 rounded-2xl bg-[#121622]/60 border border-[#222837]';
  const inUseBadge = (
    <span className="text-[11px] px-2 py-1 rounded-lg bg-emerald-500/15 text-emerald-300 font-semibold border border-emerald-500/30 shrink-0">
      In use
    </span>
  );

  let body: React.ReactNode;

  if (!claude) {
    body = loadFailed ? (
      <div className={card}>
        <p className="text-sm font-semibold text-slate-100">Could not load AI settings</p>
        <p className="text-xs text-slate-400 mt-1 leading-relaxed">
          Make sure the Echo backend is running. If you just updated Echo, stop the backend and start it again so it
          picks up the update.
        </p>
        <p className="text-[11px] text-slate-500 mt-2 break-words">Details: {loadFailed}</p>
        <button type="button" onClick={handleReload} disabled={busy === 'load'} className={`${quietButton} mt-3`}>
          {busy === 'load' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
          <span>{busy === 'load' ? 'Retrying...' : 'Retry'}</span>
        </button>
      </div>
    ) : (
      <div className={`${card} flex items-center gap-2 text-xs text-slate-400`}>
        <Loader2 className="w-4 h-4 animate-spin text-amber-400" aria-hidden="true" />
        <span>Checking Claude on this computer...</span>
      </div>
    );
  } else if (!claude.installed) {
    body = (
      <div className={card}>
        <p className="text-sm font-semibold text-slate-100">Claude Code is not installed on this computer</p>
        <p className="text-xs text-slate-400 mt-1.5 leading-relaxed">
          Echo uses your Claude plan through Claude Code, Anthropic&apos;s own program. Install it once, then come back
          here to sign in.
        </p>
        <ol className="text-xs text-slate-300 mt-3 space-y-1.5 list-decimal list-inside">
          <li>
            <a
              href={claude.install_url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-amber-400 hover:text-amber-300 font-medium hover:underline inline-flex items-center gap-1"
            >
              Install Claude Code <ExternalLink className="w-3 h-3" aria-hidden="true" />
            </a>
          </li>
          <li>Click &quot;Check again&quot; below.</li>
        </ol>
        <button type="button" onClick={handleReload} disabled={busy === 'load'} className={`${quietButton} mt-4`}>
          {busy === 'load' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
          <span>{busy === 'load' ? 'Checking...' : 'Check again'}</span>
        </button>
      </div>
    );
  } else if (waiting) {
    body = (
      <div className={`${card} space-y-4`}>
        <div className="flex items-center gap-2">
          <Loader2 className="w-4 h-4 text-amber-400 animate-spin shrink-0" aria-hidden="true" />
          <span className="text-sm font-bold text-slate-100">Waiting for you to sign in...</span>
        </div>
        <ol className="text-xs text-slate-300 space-y-3 list-decimal list-inside">
          <li>
            On the Claude page, choose the account you want and approve. If the page opens already signed in to the
            wrong account, switch accounts there first.
            {signInLink && (
              <a href={signInLink} target="_blank" rel="noopener noreferrer" className={`${quietButton} mt-2 w-fit !text-amber-300`}>
                <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Open the Claude sign-in page</span>
              </a>
            )}
          </li>
          <li>
            Copy the code the page shows and paste it here.
            <div className="flex items-center gap-2 mt-2">
              <input
                type="text"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && code.trim()) void handleSubmitCode();
                }}
                placeholder="Code from the Claude page"
                aria-label="Sign-in code from the Claude page"
                autoComplete="off"
                spellCheck={false}
                className="flex-1 min-w-0 bg-[#10141E] border border-[#262C3A] rounded-xl px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-amber-500 font-mono"
              />
              <button type="button" onClick={handleSubmitCode} disabled={!code.trim() || busy === 'code'} className={smallPrimary}>
                {busy === 'code' && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                <span>{busy === 'code' ? 'Checking...' : 'Finish'}</span>
              </button>
            </div>
          </li>
        </ol>
        <button type="button" onClick={handleCancel} disabled={busy === 'cancel'} className={quietButton}>
          Cancel sign-in
        </button>
      </div>
    );
  } else if (connected && !choosing) {
    const fromApp = claude.selected === 'app';
    body = (
      <div className="space-y-4">
        <div className={`${card} flex items-start justify-between gap-3`}>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" aria-hidden="true" />
              <span className="text-sm font-bold text-slate-100">Connected to Claude</span>
            </div>
            <p className="text-xs text-slate-300 mt-1 truncate">
              {[claude.account, planLabel(claude.plan)].filter(Boolean).join(' · ')}
            </p>
            <p className="text-[11px] text-slate-500 mt-0.5">
              {fromApp ? 'Signed in for Echo only' : 'The account already signed in on this computer'}
            </p>
          </div>
          {claude.active ? (
            inUseBadge
          ) : (
            <button
              type="button"
              onClick={() => claude.selected && handleUse(claude.selected)}
              disabled={busy === 'use-system' || busy === 'use-app'}
              className={smallPrimary}
            >
              <span>Use Claude</span>
            </button>
          )}
        </div>

        {otherEngine && (
          <p className="text-[11px] text-slate-400 px-1">
            Echo is currently using {otherEngine.name} (set in the .env file). Click &quot;Use Claude&quot; to switch.
          </p>
        )}

        <div className="p-4 rounded-2xl bg-amber-500/5 border border-amber-500/20 space-y-2">
          <label htmlFor="ai-model-select" className="text-xs font-bold text-slate-100 flex items-center gap-2">
            <Zap className="w-4 h-4 text-amber-400 shrink-0" aria-hidden="true" />
            Model
          </label>
          <select
            id="ai-model-select"
            value={activeModel ?? provider?.default_model ?? 'sonnet'}
            disabled={busy === 'model' || !claude.active}
            onChange={(e) => void handleModel(e.target.value)}
            className="w-full bg-[#10141E] border border-[#262C3A] rounded-xl px-2.5 py-2 text-xs text-slate-200 focus:outline-none focus:border-amber-500 cursor-pointer disabled:opacity-50"
          >
            {models.map((m) => (
              <option key={m} value={m}>
                {MODEL_LABELS[m] ?? m}
              </option>
            ))}
          </select>
          <p className="text-[11px] text-slate-400">
            Every AI task counts toward this account&apos;s Claude plan limits. Long books use more.
          </p>
        </div>

        <div className="flex items-center justify-between gap-3 flex-wrap">
          <button type="button" onClick={handleTest} disabled={busy === 'test'} className={quietButton}>
            {busy === 'test' ? <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" /> : <Zap className="w-3.5 h-3.5 text-amber-400" />}
            <span>{busy === 'test' ? 'Testing...' : 'Test connection'}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setChoosing(true);
              setTestResult(null);
              setLogin(null);
            }}
            className={quietButton}
          >
            <ArrowLeftRight className="w-3.5 h-3.5" />
            <span>Switch account</span>
          </button>
        </div>
        <div className="pt-3 border-t border-[#222837] flex items-center justify-between gap-2 flex-wrap">
          <p className="text-[11px] text-slate-500 max-w-[240px]">
            {confirmDisconnect
              ? fromApp
                ? 'Echo stops using this account. It stays signed in for Echo, so you can choose it again later.'
                : 'Echo stops using this account. Claude Code on this computer stays signed in.'
              : 'Stop using Claude in Echo. Reading and narration keep working.'}
          </p>
          {confirmDisconnect ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleDisconnect}
                disabled={busy === 'forget'}
                className={`${quietButton} !border-rose-800/60 !text-rose-300`}
              >
                {busy === 'forget' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Unplug className="w-3.5 h-3.5" />}
                <span>Yes, disconnect</span>
              </button>
              <button type="button" onClick={() => setConfirmDisconnect(false)} className={quietButton}>
                Keep it
              </button>
            </div>
          ) : (
            <button type="button" onClick={() => setConfirmDisconnect(true)} className={quietButton}>
              <Unplug className="w-3.5 h-3.5" />
              <span>Disconnect</span>
            </button>
          )}
        </div>
        {testResult && (
          <div
            role="status"
            className={`text-xs px-3 py-2 rounded-xl border flex items-center gap-2 ${
              testResult.success
                ? 'bg-emerald-950/40 border-emerald-800/50 text-emerald-300'
                : 'bg-rose-950/40 border-rose-800/50 text-rose-300'
            }`}
          >
            {testResult.success ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0" /> : <AlertCircle className="w-3.5 h-3.5 shrink-0" />}
            <span className="break-words">{testResult.msg}</span>
          </div>
        )}
      </div>
    );
  } else {
    // Choosing an account. Nothing is used until the person picks one here.
    const { system, app } = claude;
    const systemInUse = connected && claude.selected === 'system' && claude.active;
    const appInUse = connected && claude.selected === 'app' && claude.active;
    body = (
      <div className="space-y-3">
        <div className="px-1">
          <p className="text-sm font-bold text-slate-100">Choose the Claude account to use</p>
          <p className="text-xs text-slate-400 mt-1 leading-relaxed">
            Echo uses it for chapter checks, narration scripts and character voices. Nothing is used until you choose.
          </p>
        </div>

        {system.signed_in && (
          <div className={`${card} flex items-center justify-between gap-3`}>
            <div className="min-w-0 flex items-start gap-3">
              <Monitor className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-xs font-bold text-slate-100">The account on this computer</p>
                <p className="text-xs text-slate-300 mt-0.5 truncate">{accountLine(system)}</p>
                <p className="text-[11px] text-slate-500 mt-0.5">Already signed in to Claude Code here.</p>
              </div>
            </div>
            {systemInUse ? (
              inUseBadge
            ) : (
              <button type="button" onClick={() => handleUse('system')} disabled={busy !== null} className={smallPrimary}>
                {busy === 'use-system' && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                <span>Use this account</span>
              </button>
            )}
          </div>
        )}

        {app.signed_in ? (
          <div className={card}>
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0 flex items-start gap-3">
                <UserPlus className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" aria-hidden="true" />
                <div className="min-w-0">
                  <p className="text-xs font-bold text-slate-100">The account you signed in for Echo</p>
                  <p className="text-xs text-slate-300 mt-0.5 truncate">{accountLine(app)}</p>
                </div>
              </div>
              {appInUse ? (
                inUseBadge
              ) : (
                <button type="button" onClick={() => handleUse('app')} disabled={busy !== null} className={smallPrimary}>
                  {busy === 'use-app' && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  <span>Use this account</span>
                </button>
              )}
            </div>
            <div className="mt-3 pt-3 border-t border-[#222837] flex items-center justify-between gap-2 flex-wrap">
              <p className="text-[11px] text-slate-500">To sign in as someone else, sign this account out first.</p>
              {confirmSignOut ? (
                <div className="flex items-center gap-2">
                  <button type="button" onClick={handleSignOutApp} disabled={busy === 'logout'} className={`${quietButton} !border-rose-800/60 !text-rose-300`}>
                    {busy === 'logout' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <LogOut className="w-3.5 h-3.5" />}
                    <span>Yes, sign out</span>
                  </button>
                  <button type="button" onClick={() => setConfirmSignOut(false)} className={quietButton}>
                    Keep it
                  </button>
                </div>
              ) : (
                <button type="button" onClick={() => setConfirmSignOut(true)} className={quietButton}>
                  <LogOut className="w-3.5 h-3.5" />
                  <span>Sign out</span>
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className={`${card} flex items-center justify-between gap-3`}>
            <div className="min-w-0 flex items-start gap-3">
              <UserPlus className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" aria-hidden="true" />
              <div className="min-w-0">
                <p className="text-xs font-bold text-slate-100">
                  {system.signed_in ? 'A different account' : 'Sign in with your Claude account'}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5 leading-relaxed">
                  Opens the Claude sign-in page, where you pick the account. It is kept for Echo only
                  {system.signed_in ? ' and does not change the account on this computer.' : '.'}
                </p>
              </div>
            </div>
            <button type="button" onClick={handleStart} disabled={busy !== null} className={system.signed_in ? `${quietButton} shrink-0` : smallPrimary}>
              {busy === 'start' ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <LogIn className="w-3.5 h-3.5" />}
              <span>{busy === 'start' ? 'Opening...' : 'Sign in'}</span>
            </button>
          </div>
        )}

        {login && ['failed', 'expired'].includes(login.phase) && login.message && (
          <p role="status" className="text-xs text-rose-300 px-1">
            {login.message}
          </p>
        )}
        {confirmSignOut && (
          <p className="text-[11px] text-slate-400 px-1">
            This signs out only the account signed in for Echo. Claude Code in your terminal stays signed in.
          </p>
        )}

        {choosing && connected && (
          <button type="button" onClick={() => setChoosing(false)} className={quietButton}>
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back</span>
          </button>
        )}
      </div>
    );
  }

  return (
    <>
      {error && (
        <div
          role="alert"
          className="mb-4 text-xs px-3 py-2 rounded-xl border bg-rose-950/40 border-rose-800/50 text-rose-300 flex items-start gap-2"
        >
          <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
          <span className="flex-1 break-words">{error}</span>
          <button type="button" onClick={() => setError(null)} aria-label="Dismiss error" className="text-rose-300 hover:text-white">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {body}

      <p className="mt-5 pt-4 border-t border-[#222837] text-[11px] text-slate-500 flex items-start gap-2 leading-relaxed">
        <ShieldCheck className="w-3.5 h-3.5 shrink-0 mt-0.5 text-slate-400" aria-hidden="true" />
        <span>
          Sign-in happens on Anthropic&apos;s page and stays inside Claude Code on this computer. Echo never sees or
          stores your password or sign-in token.
        </span>
      </p>
    </>
  );
};

export const AiGatewayModal: React.FC<AiGatewayModalProps> = ({
  isOpen,
  onClose,
  config,
  onConfigUpdated,
}) => {
  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200"
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="ai-gateway-title"
        onClick={(e) => e.stopPropagation()}
        className="relative w-full max-w-lg max-h-[90vh] overflow-y-auto bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 sm:p-7 shadow-2xl flex flex-col text-slate-200"
      >
        <div className="flex items-center justify-between border-b border-[#222837] pb-4 mb-5">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h3 id="ai-gateway-title" className="text-base font-bold text-slate-100">
                AI Intelligence
              </h3>
              <p className="text-xs text-slate-400">Use your Claude account. No API key needed.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close AI settings"
            className="p-1.5 rounded-xl text-slate-400 hover:text-white hover:bg-white/5 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <AiSignInPanel config={config} onConfigUpdated={onConfigUpdated} />

      </div>
    </div>
  );
};
