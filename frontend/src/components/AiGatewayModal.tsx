'use client';

import React, { useState } from 'react';
import {
  Sparkles,
  Zap,
  Check,
  Eye,
  EyeOff,
  X,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Globe,
  UserCheck,
} from 'lucide-react';
import { ModelConfigResponse } from '@/lib/types';
import {
  updateModelConfig,
  verifyConnection,
  setApiKey,
  connectAccount,
  disconnectAccount,
} from '@/lib/api';

interface AiGatewayModalProps {
  isOpen: boolean;
  onClose: () => void;
  config: ModelConfigResponse | null;
  onConfigUpdated: (updated: ModelConfigResponse) => void;
}

// Only display the 5 most popular LLM providers
const POPULAR_ALLOWED_IDS = ['gemini', 'anthropic', 'openai', 'groq', 'deepseek'];

export const AiGatewayModal: React.FC<AiGatewayModalProps> = ({
  isOpen,
  onClose,
  config,
  onConfigUpdated,
}) => {
  const [selectedProviderId, setSelectedProviderId] = useState<string>('gemini');
  const [showManualKey, setShowManualKey] = useState<boolean>(false);
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [showKeys, setShowKeys] = useState<Record<string, boolean>>({});
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ id: string; success: boolean; latency: number; msg: string } | null>(null);
  const [savingKeyId, setSavingKeyId] = useState<string | null>(null);
  const [isConnectingAccount, setIsConnectingAccount] = useState<boolean>(false);
  const [isDisconnecting, setIsDisconnecting] = useState<boolean>(false);

  if (!isOpen || !config) return null;

  // Filter down strictly to the popular frontier providers
  const allProviders = config.providers || [];
  const providers = allProviders.filter((p) => POPULAR_ALLOWED_IDS.includes(p.id));
  const effectiveProviders = providers.length > 0 ? providers : allProviders;

  const currentProvider =
    effectiveProviders.find((p) => p.id === selectedProviderId) || effectiveProviders[0];

  if (!currentProvider) return null;

  const isConnected =
    currentProvider.status === 'connected' ||
    currentProvider.configured ||
    Boolean(currentProvider.connected_account);

  const handleSelectModelPreset = async (providerId: string, model: string) => {
    try {
      const updated = await updateModelConfig(providerId, model);
      onConfigUpdated(updated);
    } catch (err: any) {
      alert(err.message || 'Failed to switch model');
    }
  };

  const handleTestConnection = async (providerId: string) => {
    setTestingId(providerId);
    setTestResult(null);
    try {
      const model = currentProvider.default_model;
      const res = await verifyConnection(providerId, model);
      setTestResult({
        id: providerId,
        success: res.success,
        latency: res.latency_ms || 0,
        msg: res.message,
      });
    } catch (err: any) {
      setTestResult({
        id: providerId,
        success: false,
        latency: 0,
        msg: err.message || 'Connection test failed',
      });
    } finally {
      setTestingId(null);
    }
  };

  const handleSaveApiKey = async (providerId: string) => {
    const key = keyInputs[providerId];
    if (!key) return;

    setSavingKeyId(providerId);
    try {
      const res = await setApiKey(providerId, key);
      if (res && res.status) {
        onConfigUpdated(res.status);
      } else {
        const updatedProviders = allProviders.map((p) =>
          p.id === providerId
            ? { ...p, configured: true, status: 'connected', auth_method: 'api_key' as const }
            : p
        );
        onConfigUpdated({
          ...config,
          providers: updatedProviders,
        });
      }
      setKeyInputs((prev) => ({ ...prev, [providerId]: '' }));
      setShowManualKey(false);
    } catch (err: any) {
      alert(err.message || 'Failed to save API key');
    } finally {
      setSavingKeyId(null);
    }
  };

  const handleConnectAccount = async (providerId: string, accountName: string) => {
    setIsConnectingAccount(true);
    try {
      const res = await connectAccount(providerId, accountName);
      if (res && res.status) {
        onConfigUpdated(res.status);
      }
      setShowManualKey(false);
    } catch (err: any) {
      alert(err.message || 'Failed to connect account');
    } finally {
      setIsConnectingAccount(false);
    }
  };

  const handleDisconnectAccount = async (providerId: string) => {
    setIsDisconnecting(true);
    try {
      const res = await disconnectAccount(providerId);
      if (res && res.status) {
        onConfigUpdated(res.status);
      }
    } catch (err: any) {
      alert(err.message || 'Failed to disconnect account');
    } finally {
      setIsDisconnecting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200">
      <div className="relative w-full max-w-3xl bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 sm:p-7 shadow-2xl flex flex-col text-slate-200">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222837] pb-4 mb-5">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-base font-bold text-slate-100">AI Intelligence</h3>
              <p className="text-xs text-slate-400">
                Choose your AI model for chapter detection and smart narration.
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-1.5 rounded-xl text-slate-400 hover:text-white hover:bg-white/5 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* 2-Pane Content */}
        <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
          {/* Left: Clean Provider Sidebar */}
          <div className="md:col-span-4 space-y-1.5">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 px-2 block mb-1">
              Popular Providers
            </span>

            {effectiveProviders.map((provider) => {
              const isSelected = selectedProviderId === provider.id;
              const isActiveEngine = config.active_provider === provider.id;
              const providerConnected =
                provider.status === 'connected' ||
                provider.configured ||
                Boolean(provider.connected_account);

              return (
                <button
                  key={provider.id}
                  type="button"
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
                      {isActiveEngine && (
                        <span className="text-[9px] font-bold px-1.5 py-0.2 rounded bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                          Active
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] text-slate-400 truncate block mt-0.5">
                      {provider.connected_account || provider.default_model}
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

              {/* Model Selector */}
              {currentProvider.popular_models && currentProvider.popular_models.length > 0 && (
                <div>
                  <label className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block mb-2">
                    Model
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    {currentProvider.popular_models.map((model) => {
                      const isCurrent =
                        config.active_provider === currentProvider.id &&
                        config.active_model === model;

                      return (
                        <button
                          key={model}
                          type="button"
                          onClick={() => handleSelectModelPreset(currentProvider.id, model)}
                          className={`px-3 py-2 rounded-xl text-xs font-medium transition border flex items-center justify-between ${
                            isCurrent
                              ? 'bg-amber-500 text-slate-950 font-bold border-amber-400 shadow-md shadow-amber-500/20'
                              : 'bg-[#181D29] hover:bg-[#202737] text-slate-300 border-[#262C3A] hover:border-slate-600'
                          }`}
                        >
                          <span className="truncate">{model}</span>
                          {isCurrent && <Check className="w-3.5 h-3.5 shrink-0 ml-1 text-slate-950" />}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Clean Unified Connection Card */}
              <div>
                <label className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block mb-2">
                  Connection
                </label>

                {isConnected ? (
                  /* State A: Connected */
                  <div className="p-3.5 rounded-xl bg-[#0B0F17] border border-[#222837] flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                        <UserCheck className="w-4 h-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-100 truncate">
                          {currentProvider.connected_account
                            ? currentProvider.connected_account
                            : 'API Key Active'}
                        </div>
                        <p className="text-[11px] text-slate-400 mt-0.5 truncate">
                          {currentProvider.connected_account
                            ? 'Connected via account'
                            : 'Configured in environment'}
                        </p>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        if (currentProvider.connected_account) {
                          handleDisconnectAccount(currentProvider.id);
                        } else {
                          setShowManualKey(true);
                        }
                      }}
                      disabled={isDisconnecting}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition border border-slate-700 shrink-0"
                    >
                      {isDisconnecting ? 'Disconnecting...' : currentProvider.connected_account ? 'Disconnect' : 'Change Key'}
                    </button>
                  </div>
                ) : (
                  /* State B: Not Connected */
                  !showManualKey ? (
                    <div className="p-3.5 rounded-xl bg-[#0B0F17] border border-[#222837] space-y-2.5">
                      <button
                        type="button"
                        onClick={() =>
                          handleConnectAccount(
                            currentProvider.id,
                            currentProvider.id === 'gemini'
                              ? 'Google Account (AI Studio)'
                              : `${currentProvider.name} Account`
                          )
                        }
                        disabled={isConnectingAccount}
                        className="w-full py-2.5 px-4 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 flex items-center justify-center gap-2"
                      >
                        {isConnectingAccount ? (
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                        ) : (
                          <Globe className="w-3.5 h-3.5" />
                        )}
                        <span>
                          {currentProvider.id === 'gemini'
                            ? 'Continue with Google Account'
                            : `Sign in with ${currentProvider.name}`}
                        </span>
                      </button>

                      <div className="text-center">
                        <button
                          type="button"
                          onClick={() => setShowManualKey(true)}
                          className="text-[11px] text-slate-400 hover:text-amber-300 hover:underline transition"
                        >
                          Or enter API key manually →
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
                          ← Back to account sign-in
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
