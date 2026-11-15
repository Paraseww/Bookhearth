'use client';

import React, { useState } from 'react';
import {
  Sparkles,
  Zap,
  Eye,
  EyeOff,
  X,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Globe,
  UserCheck,
  RefreshCw,
} from 'lucide-react';
import { ModelConfigResponse } from '@/lib/types';
import {
  getModelConfig,
  updateModelConfig,
  verifyConnection,
  setApiKey,
  disconnectAccount,
} from '@/lib/api';
import { useEscapeKey } from '@/lib/hooks';

interface AiGatewayModalProps {
  isOpen: boolean;
  onClose: () => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

// Only display the 5 most popular LLM providers
const POPULAR_ALLOWED_IDS = ['gemini', 'anthropic', 'openai', 'groq', 'deepseek'];

function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

export const AiGatewayModal: React.FC<AiGatewayModalProps> = ({
  isOpen,
  onClose,
  config,
  onConfigUpdated,
}) => {
  const [selectedProviderId, setSelectedProviderId] = useState<string | null>(null);
  const [showManualKey, setShowManualKey] = useState<boolean>(false);
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [showKeys, setShowKeys] = useState<Record<string, boolean>>({});
  const [modelChoices, setModelChoices] = useState<Record<string, string>>({});
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ id: string; success: boolean; latency: number; msg: string } | null>(null);
  const [savingKeyId, setSavingKeyId] = useState<string | null>(null);
  const [isSwitching, setIsSwitching] = useState<boolean>(false);
  const [isDisconnecting, setIsDisconnecting] = useState<boolean>(false);
  const [isRetrying, setIsRetrying] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEscapeKey(isOpen, onClose);

  if (!isOpen) return null;

  const handleRetry = async () => {
    setIsRetrying(true);
    setError(null);
    try {
      onConfigUpdated(await getModelConfig());
    } catch (err) {
      setError(errorText(err, 'Backend unreachable'));
    } finally {
      setIsRetrying(false);
    }
  };

  const closeButton = (
    <button
      type="button"
      onClick={onClose}
      aria-label="Close AI settings"
      className="p-1.5 rounded-xl text-slate-400 hover:text-white hover:bg-white/5 transition"
    >
      <X className="w-5 h-5" />
    </button>
  );

  const errorBanner = error && (
    <div
      role="alert"
      className="mb-4 text-xs px-3 py-2 rounded-xl border bg-rose-950/40 border-rose-800/50 text-rose-300 flex items-start gap-2"
    >
      <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" aria-hidden="true" />
      <span className="flex-1 break-words">{error}</span>
      <button
        type="button"
        onClick={() => setError(null)}
        aria-label="Dismiss error"
        className="text-rose-300 hover:text-white"
      >
        <X className="w-3.5 h-3.5" />
      </button>
    </div>
  );

  // Filter down strictly to the popular frontier providers
  const allProviders = config?.providers || [];
  const providers = allProviders.filter((p) => POPULAR_ALLOWED_IDS.includes(p.id));
  const effectiveProviders = providers.length > 0 ? providers : allProviders;

  const currentProvider = config
    ? effectiveProviders.find((p) => p.id === (selectedProviderId ?? config.active_provider)) ||
      effectiveProviders[0]
    : undefined;

  if (!config || !currentProvider) {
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
          className="relative w-full max-w-md bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 shadow-2xl flex flex-col text-slate-200"
        >
          <div className="flex items-center justify-between mb-4">
            <h3 id="ai-gateway-title" className="text-base font-bold text-slate-100">
              AI Intelligence
            </h3>
            {closeButton}
          </div>
          {errorBanner}
          <p className="text-sm font-semibold text-slate-100">Backend unreachable</p>
          <p className="text-xs text-slate-400 mt-1">
            {config
              ? 'The backend did not report any AI providers.'
              : 'Could not load the AI configuration. Make sure the Echo backend is running, then retry.'}
          </p>
          <button
            type="button"
            onClick={handleRetry}
            disabled={isRetrying}
            className="mt-4 self-start px-3.5 py-2 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition disabled:opacity-50 flex items-center gap-1.5"
          >
            {isRetrying ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            <span>{isRetrying ? 'Retrying...' : 'Retry'}</span>
          </button>
        </div>
      </div>
    );
  }

  const isConnected = currentProvider.status === 'connected' || currentProvider.configured;
  const isActiveProvider = config.active_provider === currentProvider.id;
  const popularModels = currentProvider.popular_models || [];
  const defaultModelForProvider = isActiveProvider ? config.active_model : currentProvider.default_model;
  const chosenModel = modelChoices[currentProvider.id] ?? defaultModelForProvider;
  const modelOptions = popularModels.includes(chosenModel) ? popularModels : [chosenModel, ...popularModels];
  const isCurrentSelectionActive = isActiveProvider && chosenModel === config.active_model;

  const handleSelectModelPreset = async (providerId: string, model: string) => {
    setIsSwitching(true);
    setError(null);
    try {
      const updated = await updateModelConfig(providerId, model);
      onConfigUpdated(updated);
    } catch (err) {
      setError(errorText(err, 'Failed to switch model'));
    } finally {
      setIsSwitching(false);
    }
  };

  const handleTestConnection = async (providerId: string) => {
    setTestingId(providerId);
    setTestResult(null);
    try {
      const res = await verifyConnection(providerId, chosenModel);
      setTestResult({
        id: providerId,
        success: res.success,
        latency: res.latency_ms || 0,
        msg: res.message,
      });
    } catch (err) {
      setTestResult({
        id: providerId,
        success: false,
        latency: 0,
        msg: errorText(err, 'Connection test failed'),
      });
    } finally {
      setTestingId(null);
    }
  };

  const handleSaveApiKey = async (providerId: string) => {
    const key = (keyInputs[providerId] || '').trim();
    if (!key) return;

    setSavingKeyId(providerId);
    setError(null);
    try {
      const res = await setApiKey(providerId, key);
      let status = res.status;
      // A newly saved key should take effect: make that provider active.
      if (status.active_provider !== providerId) {
        const provider = status.providers.find((p) => p.id === providerId);
        status = await updateModelConfig(
          providerId,
          modelChoices[providerId] ?? provider?.default_model ?? currentProvider.default_model
        );
      }
      onConfigUpdated(status);
      setKeyInputs((prev) => ({ ...prev, [providerId]: '' }));
      setShowManualKey(false);
    } catch (err) {
      setError(errorText(err, 'Failed to save API key'));
    } finally {
      setSavingKeyId(null);
    }
  };

  const handleDisconnectAccount = async (providerId: string) => {
    setIsDisconnecting(true);
    setError(null);
    try {
      const res = await disconnectAccount(providerId);
      if (res && res.status) {
        onConfigUpdated(res.status);
      }
    } catch (err) {
      setError(errorText(err, 'Failed to remove account label'));
    } finally {
      setIsDisconnecting(false);
    }
  };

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
        className="relative w-full max-w-3xl max-h-[90vh] overflow-y-auto bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 sm:p-7 shadow-2xl flex flex-col text-slate-200"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222837] pb-4 mb-5">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h3 id="ai-gateway-title" className="text-base font-bold text-slate-100">AI Intelligence</h3>
              <p className="text-xs text-slate-400">
                Choose your AI model for chapter detection and smart narration.
              </p>
            </div>
          </div>

          {closeButton}
        </div>

        {errorBanner}

        {/* 2-Pane Content */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
          {/* Left: Clean Provider Sidebar */}
          <div className="md:col-span-4 space-y-1.5">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 px-2 block mb-1">
              Popular Providers
            </span>

            {effectiveProviders.map((provider) => {
              const isSelected = currentProvider.id === provider.id;
              const isActiveEngine = config.active_provider === provider.id;
              const providerConnected = provider.status === 'connected' || provider.configured;

              return (
                <button
                  key={provider.id}
                  type="button"
                  aria-pressed={isSelected}
                  onClick={() => {
                    setSelectedProviderId(provider.id);
                    setShowManualKey(false);
                    setTestResult(null);
                  }}
                  className={`w-full text-left px-3.5 py-3 rounded-2xl transition-all border flex items-center justify-between gap-2.5 ${
                    isSelected
                      ? 'bg-amber-500/10 border-amber-500/40 text-amber-300 shadow-sm shadow-amber-500/10'
                      : 'bg-[#121622]/40 hover:bg-[#181D2A] border-[#222837] text-slate-300 hover:text-slate-100'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-bold">{provider.name}</span>
                      {isActiveEngine && providerConnected && (
                        <span className="text-[9px] font-bold px-1.5 py-0.2 rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                          Active
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] text-slate-400 truncate block mt-0.5">
                      {providerConnected
                        ? (provider.connected_account || (isActiveEngine ? `Active · ${config.active_model}` : 'Key saved'))
                        : 'Setup required'}
                    </span>
                  </div>

                  <span
                    className={`w-2 h-2 rounded-full shrink-0 ${
                      providerConnected
                        ? 'bg-emerald-400 shadow-sm shadow-emerald-400/50'
                        : 'bg-slate-600'
                    }`}
                  />
                </button>
              );
            })}
          </div>

          {/* Right: Uncluttered Configuration View */}
          <div className="md:col-span-8 bg-[#10141E] rounded-2xl border border-[#222837] p-5 space-y-5 flex flex-col justify-between">
            <div className="space-y-5">
              {/* Provider Title & Description */}
              <div className="flex items-start justify-between gap-3 border-b border-[#222837] pb-3.5">
                <div>
                  <div className="flex items-center gap-2">
                    <h4 className="text-sm font-bold text-slate-100">{currentProvider.name}</h4>
                    <span
                      className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                        isConnected
                          ? 'bg-emerald-950/60 text-emerald-300 border-emerald-800/40'
                          : 'bg-slate-800/60 text-slate-400 border-slate-700/50'
                      }`}
                    >
                      {isConnected ? '🟢 Ready' : '⚪ Not Connected'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-1">{currentProvider.description}</p>
                </div>

                {currentProvider.auth_url && (
                  <a
                    href={currentProvider.auth_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs text-amber-400 hover:text-amber-300 font-medium hover:underline shrink-0"
                  >
                    Console ↗
                  </a>
                )}
              </div>

              {/* Model picker */}
              <div className="p-3.5 rounded-xl bg-amber-500/5 border border-amber-500/20 space-y-2.5">
                <div className="flex items-center gap-2">
                  <Zap className="w-4 h-4 text-amber-400 shrink-0" aria-hidden="true" />
                  <label htmlFor="ai-model-select" className="text-xs font-bold text-slate-100">
                    Model
                  </label>
                  {isActiveProvider && (
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300 font-semibold border border-emerald-500/30">
                      In use: {config.active_model}
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <select
                    id="ai-model-select"
                    value={chosenModel}
                    onChange={(e) =>
                      setModelChoices((prev) => ({ ...prev, [currentProvider.id]: e.target.value }))
                    }
                    className="flex-1 min-w-0 bg-[#10141E] border border-[#262C3A] rounded-xl px-2.5 py-2 text-xs text-slate-200 focus:outline-none focus:border-amber-500 font-mono cursor-pointer"
                  >
                    {modelOptions.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() => handleSelectModelPreset(currentProvider.id, chosenModel)}
                    disabled={isSwitching || !isConnected || isCurrentSelectionActive}
                    title={!isConnected ? 'Save an API key for this provider first' : undefined}
                    className="px-3.5 py-2 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 disabled:opacity-40 shrink-0 flex items-center gap-1.5"
                  >
                    {isSwitching && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                    <span>
                      {isCurrentSelectionActive
                        ? 'In use'
                        : isActiveProvider
                          ? 'Use this model'
                          : 'Use this provider'}
                    </span>
                  </button>
                </div>
                {!isConnected && (
                  <p className="text-[11px] text-slate-400">
                    Save an API key below to use this provider.
                  </p>
                )}
              </div>

              {/* Clean Unified Connection Card */}
              <div>
                <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block mb-2">
                  Connection
                </span>

                {isConnected ? (
                  /* State A: Connected */
                  <div className="p-3.5 rounded-xl bg-[#0B0F17] border border-[#222837] flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                        <UserCheck className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-100 truncate">
                          {currentProvider.connected_account || 'API key saved'}
                        </div>
                        <p className="text-[11px] text-slate-400 mt-0.5 truncate">
                          {isActiveProvider ? 'Active provider' : 'Not the active provider'}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => setShowManualKey(true)}
                        className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition border border-slate-700"
                      >
                        Change Key
                      </button>
                      {/* Only clears the display label; the saved API key stays in use. */}
                      {currentProvider.connected_account && (
                        <button
                          type="button"
                          onClick={() => handleDisconnectAccount(currentProvider.id)}
                          disabled={isDisconnecting}
                          title="Removes the account label only. The saved API key stays in use; use Change Key to replace it."
                          className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition border border-slate-700 disabled:opacity-50"
                        >
                          {isDisconnecting ? 'Removing...' : 'Remove label'}
                        </button>
                      )}
                    </div>
                  </div>
                ) : null}

                {(!isConnected || showManualKey) && (
                  !showManualKey ? (
                    <div className="p-3.5 rounded-xl bg-[#0B0F17] border border-[#222837] space-y-3">
                      <button
                        type="button"
                        onClick={() => {
                          if (currentProvider.auth_url) {
                            window.open(currentProvider.auth_url, '_blank', 'noopener,noreferrer');
                          }
                          setShowManualKey(true);
                        }}
                        className="w-full py-2.5 px-4 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 flex items-center justify-center gap-2"
                      >
                        <Globe className="w-3.5 h-3.5" />
                        <span>
                          {currentProvider.id === 'gemini'
                            ? 'Get a free API key from Google AI Studio ↗'
                            : `Get an API key from the ${currentProvider.name} console ↗`}
                        </span>
                      </button>

                      <div className="text-center">
                        <button
                          type="button"
                          onClick={() => setShowManualKey(true)}
                          className="text-[11px] text-amber-400/90 hover:text-amber-300 font-medium hover:underline transition"
                        >
                          Already have a key? Paste it →
                        </button>
                      </div>
                    </div>
                  ) : (
                    /* Manual API Key Mode */
                    <div className="p-3.5 rounded-xl bg-[#0B0F17] border border-[#222837] space-y-2.5">
                      <div className="flex items-center gap-2">
                        <div className="relative flex-1">
                          <input
                            type={showKeys[currentProvider.id] ? 'text' : 'password'}
                            name="api-key"
                            autoComplete="off"
                            spellCheck={false}
                            autoCapitalize="off"
                            autoCorrect="off"
                            aria-label={`${currentProvider.name} API key`}
                            placeholder="Paste API Key here..."
                            value={keyInputs[currentProvider.id] || ''}
                            onChange={(e) =>
                              setKeyInputs({
                                ...keyInputs,
                                [currentProvider.id]: e.target.value,
                              })
                            }
                            className="w-full bg-[#10141E] border border-[#262C3A] rounded-xl px-3 py-2 pr-9 text-xs text-slate-200 focus:outline-none focus:border-amber-500 font-mono"
                          />
                          <button
                            type="button"
                            aria-label={showKeys[currentProvider.id] ? 'Hide API key' : 'Show API key'}
                            onClick={() =>
                              setShowKeys({
                                ...showKeys,
                                [currentProvider.id]: !showKeys[currentProvider.id],
                              })
                            }
                            className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
                          >
                            {showKeys[currentProvider.id] ? (
                              <EyeOff className="w-3.5 h-3.5" />
                            ) : (
                              <Eye className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </div>

                        <button
                          type="button"
                          onClick={() => handleSaveApiKey(currentProvider.id)}
                          disabled={savingKeyId === currentProvider.id || !keyInputs[currentProvider.id]}
                          className="px-3.5 py-2 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 disabled:opacity-40 shrink-0"
                        >
                          {savingKeyId === currentProvider.id ? 'Saving...' : 'Connect'}
                        </button>
                      </div>

                      <div className="text-center">
                        <button
                          type="button"
                          onClick={() => setShowManualKey(false)}
                          className="text-[11px] text-slate-400 hover:text-amber-300 hover:underline transition"
                        >
                          {isConnected ? 'Cancel' : '← Back'}
                        </button>
                      </div>
                    </div>
                  )
                )}
              </div>
            </div>

            {/* Footer: Quiet Test Connection */}
            <div className="pt-3 border-t border-[#222837] flex items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => handleTestConnection(currentProvider.id)}
                disabled={testingId === currentProvider.id}
                className="px-3 py-1.5 rounded-xl bg-slate-800/80 hover:bg-slate-700 text-slate-300 hover:text-white text-xs font-medium flex items-center gap-1.5 border border-slate-700 transition"
              >
                {testingId === currentProvider.id ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" />
                ) : (
                  <Zap className="w-3.5 h-3.5 text-amber-400" />
                )}
                <span>{testingId === currentProvider.id ? 'Testing...' : 'Test Connection'}</span>
              </button>

              {testResult && testResult.id === currentProvider.id && (
                <div
                  className={`text-xs px-2.5 py-1 rounded-lg border flex items-center gap-1.5 ${
                    testResult.success
                      ? 'bg-emerald-950/40 border-emerald-800/50 text-emerald-300'
                      : 'bg-rose-950/40 border-rose-800/50 text-rose-300'
                  }`}
                >
                  {testResult.success ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  ) : (
                    <AlertCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                  )}
                  <span className="truncate">
                    {testResult.success ? `Ready (${testResult.latency}ms)` : testResult.msg}
                  </span>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
