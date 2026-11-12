'use client';

import React, { useState } from 'react';
import {
  Sparkles,
  ExternalLink,
  Zap,
  Check,
  Key,
  Eye,
  EyeOff,
  X,
  Loader2,
  CheckCircle2,
  AlertCircle,
  Globe,
  UserCheck,
  ChevronDown,
  ShieldCheck,
} from 'lucide-react';
import { ModelConfigResponse, ModelProviderInfo } from '@/lib/types';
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

// Only display the 5 most popular, widely used LLM providers
const POPULAR_ALLOWED_IDS = ['gemini', 'anthropic', 'openai', 'groq', 'deepseek'];

export const AiGatewayModal: React.FC<AiGatewayModalProps> = ({
  isOpen,
  onClose,
  config,
  onConfigUpdated,
}) => {
  const [selectedProviderId, setSelectedProviderId] = useState<string>('gemini');
  const [authMethodTabs, setAuthMethodTabs] = useState<Record<string, 'account' | 'key'>>({});
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [showKeys, setShowKeys] = useState<Record<string, boolean>>({});
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ id: string; success: boolean; latency: number; msg: string } | null>(null);
  const [savingKeyId, setSavingKeyId] = useState<string | null>(null);
  const [customModelInputs, setCustomModelInputs] = useState<Record<string, string>>({});
  const [isConnectingAccount, setIsConnectingAccount] = useState<boolean>(false);
  const [isDisconnecting, setIsDisconnecting] = useState<boolean>(false);
  const [showAccountPicker, setShowAccountPicker] = useState<boolean>(false);
  const [customAccountEmail, setCustomAccountEmail] = useState<string>('');

  if (!isOpen || !config) return null;

  // Filter down strictly to the popular frontier providers
  const allProviders = config.providers || [];
  const providers = allProviders.filter((p) => POPULAR_ALLOWED_IDS.includes(p.id));
  const effectiveProviders = providers.length > 0 ? providers : allProviders;

  const currentProvider =
    effectiveProviders.find((p) => p.id === selectedProviderId) || effectiveProviders[0];

  if (!currentProvider) return null;

  // Determine active auth method tab: default to account if account is linked or for gemini/anthropic; else key
  const activeAuthTab =
    authMethodTabs[currentProvider.id] ||
    (currentProvider.connected_account
      ? 'account'
      : currentProvider.configured
      ? 'key'
      : currentProvider.id === 'gemini' || currentProvider.id === 'anthropic'
      ? 'account'
      : 'key');

  const setAuthTab = (tab: 'account' | 'key') => {
    setAuthMethodTabs((prev) => ({ ...prev, [currentProvider.id]: tab }));
    setShowAccountPicker(false);
  };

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
      const model = customModelInputs[providerId] || currentProvider.default_model;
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
      alert(`API key saved for ${currentProvider.name}!`);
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
      setShowAccountPicker(false);
      setCustomAccountEmail('');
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

  // Provider suggested accounts for quick 1-click connection
  const suggestedAccounts: Record<string, string[]> = {
    gemini: ['Parami (Google Account)', 'Google AI Studio Account'],
    anthropic: ['Anthropic Console Account', 'Parami (Claude Workspace)'],
    openai: ['OpenAI Developer Account', 'Parami (ChatGPT Workspace)'],
    groq: ['Groq Cloud Account'],
    deepseek: ['DeepSeek Platform Account'],
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200">
      <div className="relative w-full max-w-4xl max-h-[92vh] bg-gradient-to-b from-[#141923] to-[#0B0F17] border border-[#252C3B] rounded-3xl p-6 sm:p-8 shadow-2xl flex flex-col overflow-hidden text-slate-200">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#252C3B] pb-4 mb-5">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center text-amber-400 shadow-md shadow-amber-500/10">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-lg sm:text-xl font-bold text-slate-100">AI Model Settings</h3>
              <p className="text-xs text-slate-400 mt-0.5">
                Choose your AI provider for chapter detection and smart script narration.
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-white/5 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* 2-Pane Content */}
        <div className="flex-1 grid grid-cols-1 md:grid-cols-12 gap-5 overflow-hidden">
          {/* Left: Provider Selection Sidebar */}
          <div className="md:col-span-4 overflow-y-auto space-y-2 pr-1">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-1 px-1">
              Popular Providers
            </span>

            {effectiveProviders.map((provider) => {
              const isSelected = selectedProviderId === provider.id;
              const isActiveEngine = config.active_provider === provider.id;
              const isConnected = provider.status === 'connected' || provider.configured || !!provider.connected_account;

              return (
                <div
                  key={provider.id}
                  onClick={() => {
                    setSelectedProviderId(provider.id);
                    setShowAccountPicker(false);
                    setTestResult(null);
                  }}
                  className={`p-3.5 rounded-2xl cursor-pointer transition-all border flex items-center justify-between gap-2.5 ${
                    isSelected
                      ? 'bg-amber-500/10 border-amber-500/40 shadow-sm shadow-amber-500/10'
                      : 'bg-[#121622]/60 hover:bg-[#181D2A] border-[#222837] hover:border-slate-700'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className={`text-xs font-bold ${isSelected ? 'text-amber-300' : 'text-slate-100'}`}>
                        {provider.name}
                      </span>
                      {isActiveEngine && (
                        <span className="text-[9px] uppercase font-bold px-1.5 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                          Active
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] text-slate-400 truncate block mt-0.5 font-mono">
                      {provider.connected_account || provider.default_model}
                    </span>
                  </div>

                  <span
                    className={`w-2 h-2 rounded-full shrink-0 ${
                      isConnected
                        ? 'bg-emerald-400 shadow-sm shadow-emerald-400/50'
                        : 'bg-amber-500/80'
                    }`}
                  />
                </div>
              );
            })}
          </div>

          {/* Right: Active Provider Configuration */}
          <div className="md:col-span-8 overflow-y-auto bg-[#10141E] rounded-2xl border border-[#222837] p-5 sm:p-6 space-y-5">
            {/* Provider Banner */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#222837] pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h4 className="text-base font-bold text-slate-100">{currentProvider.name}</h4>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                      currentProvider.status === 'connected' || currentProvider.configured || !!currentProvider.connected_account
                        ? 'bg-emerald-950/60 text-emerald-300 border-emerald-800/40'
                        : 'bg-amber-950/60 text-amber-300 border-amber-800/40'
                    }`}
                  >
                    {currentProvider.status === 'connected' || currentProvider.configured || !!currentProvider.connected_account
                      ? '🟢 Ready'
                      : '🟠 Setup Needed'}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-1">{currentProvider.description}</p>
              </div>

              {currentProvider.auth_url && (
                <a
                  href={currentProvider.auth_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-xs text-amber-400 hover:text-amber-300 font-medium hover:underline self-start sm:self-center shrink-0"
                >
                  <span>Console & Keys</span>
                  <ExternalLink className="w-3 h-3" />
                </a>
              )}
            </div>

            {/* Popular Model Presets */}
            {currentProvider.popular_models && currentProvider.popular_models.length > 0 && (
              <div>
                <label className="text-xs font-bold uppercase tracking-wider text-slate-400 block mb-2">
                  Popular Models (Click to Activate)
                </label>

                <div className="flex flex-wrap gap-2">
                  {currentProvider.popular_models.map((model) => {
                    const isCurrent =
                      config.active_provider === currentProvider.id &&
                      config.active_model === model;

                    return (
                      <button
                        key={model}
                        onClick={() => handleSelectModelPreset(currentProvider.id, model)}
                        className={`px-3.5 py-1.5 rounded-xl text-xs font-medium transition border flex items-center gap-1.5 ${
                          isCurrent
                            ? 'bg-amber-500 text-slate-950 font-bold border-amber-400 shadow-md shadow-amber-500/20'
                            : 'bg-[#181D29] hover:bg-[#202737] text-slate-300 border-[#262C3A] hover:border-slate-600'
                        }`}
                      >
                        {isCurrent && <Check className="w-3 h-3 text-slate-950" />}
                        <span>{model}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Custom Model ID */}
            <div>
              <label className="text-xs font-bold uppercase tracking-wider text-slate-400 block mb-2">
                Custom Model Name
              </label>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  placeholder={currentProvider.default_model || 'e.g. gpt-4o'}
                  value={customModelInputs[currentProvider.id] || ''}
                  onChange={(e) =>
                    setCustomModelInputs({
                      ...customModelInputs,
                      [currentProvider.id]: e.target.value,
                    })
                  }
                  className="flex-1 bg-[#0B0F17] border border-[#262C3A] rounded-xl px-3.5 py-2 text-xs text-slate-200 focus:outline-none focus:border-amber-500 font-mono"
                />
                <button
                  onClick={() => {
                    const customModel =
                      customModelInputs[currentProvider.id] || currentProvider.default_model;
                    handleSelectModelPreset(currentProvider.id, customModel);
                  }}
                  className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-amber-400 hover:text-amber-300 text-xs font-semibold rounded-xl transition border border-slate-700"
                >
                  Activate Model
                </button>
              </div>
            </div>

            {/* Dual Connection Section (Like OpenMaus) */}
            <div className="pt-2 border-t border-[#222837] space-y-3">
              <div className="flex items-center justify-between">
                <label className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                  <ShieldCheck className="w-3.5 h-3.5 text-amber-400" />
                  <span>Connect {currentProvider.name}</span>
                </label>
                <span className="text-[11px] text-slate-400">
                  {currentProvider.connected_account
                    ? `Linked: ${currentProvider.connected_account}`
                    : currentProvider.configured
                    ? '✓ Key saved in environment'
                    : 'Not connected'}
                </span>
              </div>

              {/* Dual Mode Switcher Tabs */}
              <div className="flex p-1 bg-[#0B0F17] rounded-xl border border-[#222837] gap-1">
                <button
                  type="button"
                  onClick={() => setAuthTab('account')}
                  className={`flex-1 py-1.5 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition ${
                    activeAuthTab === 'account'
                      ? 'bg-amber-500 text-slate-950 font-bold shadow-md shadow-amber-500/20'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <Globe className="w-3.5 h-3.5" />
                  <span>Sign In with Account</span>
                  {currentProvider.connected_account && (
                    <span
                      className={`w-2 h-2 rounded-full ${
                        activeAuthTab === 'account' ? 'bg-slate-950' : 'bg-emerald-400'
                      }`}
                    />
                  )}
                </button>

                <button
                  type="button"
                  onClick={() => setAuthTab('key')}
                  className={`flex-1 py-1.5 px-3 rounded-lg text-xs font-semibold flex items-center justify-center gap-2 transition ${
                    activeAuthTab === 'key'
                      ? 'bg-amber-500 text-slate-950 font-bold shadow-md shadow-amber-500/20'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <Key className="w-3.5 h-3.5" />
                  <span>Manual API Key</span>
                  {!currentProvider.connected_account && currentProvider.configured && (
                    <span
                      className={`w-2 h-2 rounded-full ${
                        activeAuthTab === 'key' ? 'bg-slate-950' : 'bg-emerald-400'
                      }`}
                    />
                  )}
                </button>
              </div>

              {/* TAB 1: Account Sign-In / Authorization */}
              {activeAuthTab === 'account' && (
                <div className="p-4 rounded-2xl bg-[#0B0F17] border border-[#222837] space-y-3">
                  {currentProvider.connected_account ? (
                    /* Connected State */
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="flex items-center gap-3">
                        <div className="w-9 h-9 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
                          <UserCheck className="w-4 h-4" />
                        </div>
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="text-xs font-bold text-slate-100">
                              {currentProvider.connected_account}
                            </span>
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-950/80 text-emerald-300 font-semibold border border-emerald-700/50">
                              Connected
                            </span>
                          </div>
                          <p className="text-[11px] text-slate-400 mt-0.5">
                            {currentProvider.id === 'gemini'
                              ? 'Google AI Studio authorized • 1,500 requests/day'
                              : `${currentProvider.name} authorized account`}
                          </p>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 self-end sm:self-center">
                        <button
                          type="button"
                          onClick={() => setShowAccountPicker(!showAccountPicker)}
                          className="px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-medium transition border border-slate-700"
                        >
                          Switch Account
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDisconnectAccount(currentProvider.id)}
                          disabled={isDisconnecting}
                          className="px-3 py-1.5 rounded-xl bg-rose-950/40 hover:bg-rose-900/60 text-rose-300 text-xs font-medium transition border border-rose-800/50"
                        >
                          {isDisconnecting ? 'Disconnecting...' : 'Disconnect'}
                        </button>
                      </div>
                    </div>
                  ) : (
                    /* Not Connected State */
                    <div className="space-y-3">
                      <div>
                        <h5 className="text-xs font-bold text-slate-200">
                          {currentProvider.id === 'gemini'
                            ? 'Google Account Authorization'
                            : `${currentProvider.name} Account Sign-In`}
                        </h5>
                        <p className="text-[11px] text-slate-400 mt-0.5 leading-relaxed">
                          {currentProvider.id === 'gemini'
                            ? 'Sign in with your Google account to authorize Google AI Studio instantly without manually finding or pasting API keys.'
                            : `Authorize your ${currentProvider.name} account to enable AI chapter detection and narration.`}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2.5 pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            handleConnectAccount(
                              currentProvider.id,
                              currentProvider.id === 'gemini'
                                ? 'Parami (Google Account)'
                                : `${currentProvider.name} Account`
                            )
                          }
                          disabled={isConnectingAccount}
                          className="px-4 py-2 bg-gradient-to-r from-amber-500 to-amber-600 hover:from-amber-400 hover:to-amber-500 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 flex items-center gap-2"
                        >
                          {isConnectingAccount ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Globe className="w-3.5 h-3.5" />
                          )}
                          <span>
                            {currentProvider.id === 'gemini'
                              ? 'Sign in with Google Account'
                              : `Sign in with ${currentProvider.name}`}
                          </span>
                        </button>

                        <button
                          type="button"
                          onClick={() => setShowAccountPicker(!showAccountPicker)}
                          className="px-3 py-2 bg-slate-800/80 hover:bg-slate-700/80 text-slate-300 text-xs font-medium rounded-xl border border-slate-700 transition flex items-center gap-1.5"
                        >
                          <span>Choose Account</span>
                          <ChevronDown className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Interactive Account Picker Dropdown */}
                  {showAccountPicker && (
                    <div className="mt-3 p-3.5 rounded-xl bg-[#141923] border border-[#252C3B] space-y-2.5 animate-in fade-in duration-150">
                      <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block">
                        Select an Associated Account
                      </span>

                      <div className="space-y-1.5">
                        {(suggestedAccounts[currentProvider.id] || ['Default Account']).map((acc) => (
                          <button
                            key={acc}
                            type="button"
                            onClick={() => handleConnectAccount(currentProvider.id, acc)}
                            className="w-full text-left px-3 py-2 rounded-lg bg-[#0B0F17] hover:bg-amber-500/10 border border-[#222837] hover:border-amber-500/40 text-xs text-slate-200 hover:text-amber-300 flex items-center justify-between transition"
                          >
                            <span className="flex items-center gap-2">
                              <UserCheck className="w-3.5 h-3.5 text-amber-400" />
                              <span>{acc}</span>
                            </span>
                            <span className="text-[10px] text-slate-500 uppercase">Connect</span>
                          </button>
                        ))}
                      </div>

                      {/* Custom account email input */}
                      <div className="pt-2 border-t border-[#222837] flex items-center gap-2">
                        <input
                          type="email"
                          placeholder="Or enter custom email (e.g. name@gmail.com)"
                          value={customAccountEmail}
                          onChange={(e) => setCustomAccountEmail(e.target.value)}
                          className="flex-1 bg-[#0B0F17] border border-[#262C3A] rounded-xl px-3 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-amber-500"
                        />
                        <button
                          type="button"
                          onClick={() => {
                            if (customAccountEmail.trim()) {
                              handleConnectAccount(currentProvider.id, customAccountEmail.trim());
                            }
                          }}
                          disabled={!customAccountEmail.trim()}
                          className="px-3 py-1.5 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition disabled:opacity-40"
                        >
                          Link
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* TAB 2: Manual API Key */}
              {activeAuthTab === 'key' && (
                <div className="p-4 rounded-2xl bg-[#0B0F17] border border-[#222837] space-y-3">
                  <div className="flex items-center justify-between">
                    <div>
                      <h5 className="text-xs font-bold text-slate-200 flex items-center gap-1.5">
                        <Key className="w-3.5 h-3.5 text-amber-400" />
                        <span>Manual API Key Entry</span>
                      </h5>
                      <p className="text-[11px] text-slate-400 mt-0.5">
                        Paste your secret API key directly. Keys are saved securely in your local environment.
                      </p>
                    </div>

                    {currentProvider.auth_url && (
                      <a
                        href={currentProvider.auth_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-[11px] text-amber-400 hover:underline flex items-center gap-1 shrink-0"
                      >
                        <span>Get key ↗</span>
                      </a>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <div className="relative flex-1">
                      <input
                        type={showKeys[currentProvider.id] ? 'text' : 'password'}
                        placeholder={
                          currentProvider.configured
                            ? '••••••••••••••••••••••••••••'
                            : 'Paste API Key here...'
                        }
                        value={keyInputs[currentProvider.id] || ''}
                        onChange={(e) =>
                          setKeyInputs({
                            ...keyInputs,
                            [currentProvider.id]: e.target.value,
                          })
                        }
                        className="w-full bg-[#10141E] border border-[#262C3A] rounded-xl px-3.5 py-2 pr-10 text-xs text-slate-200 focus:outline-none focus:border-amber-500 font-mono"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setShowKeys({
                            ...showKeys,
                            [currentProvider.id]: !showKeys[currentProvider.id],
                          })
                        }
                        className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-200"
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
                      className="px-4 py-2 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 disabled:opacity-40 shrink-0"
                    >
                      {savingKeyId === currentProvider.id ? 'Saving...' : 'Save Key'}
                    </button>
                  </div>
                </div>
              )}

              <p className="text-[11px] text-slate-500 italic px-1">
                Tip: You can use either an authorized account or a manual API key. Both are fully supported.
              </p>
            </div>

            {/* Test Connection Button */}
            <div className="pt-2 border-t border-[#222837] flex flex-wrap items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => handleTestConnection(currentProvider.id)}
                disabled={testingId === currentProvider.id}
                className="px-4 py-2 rounded-xl bg-amber-500/10 hover:bg-amber-500/20 text-amber-400 text-xs font-semibold flex items-center gap-1.5 border border-amber-500/25 transition"
              >
                {testingId === currentProvider.id ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-400" />
                ) : (
                  <Zap className="w-3.5 h-3.5 text-amber-400" />
                )}
                <span>
                  {testingId === currentProvider.id ? 'Pinging Provider...' : '⚡ Test Connection'}
                </span>
              </button>

              {testResult && testResult.id === currentProvider.id && (
                <div
                  className={`text-xs px-3 py-1.5 rounded-xl border flex items-center gap-1.5 ${
                    testResult.success
                      ? 'bg-emerald-950/40 border-emerald-800/50 text-emerald-300'
                      : 'bg-rose-950/40 border-rose-800/50 text-rose-300'
                  }`}
                >
                  {testResult.success ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                  ) : (
                    <AlertCircle className="w-3.5 h-3.5 text-rose-400" />
                  )}
                  <span>
                    {testResult.success
                      ? `Latency: ${testResult.latency}ms • ${testResult.msg}`
                      : `Failed: ${testResult.msg}`}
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
