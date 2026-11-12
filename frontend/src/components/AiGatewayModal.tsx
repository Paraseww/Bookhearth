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
} from 'lucide-react';
import { ModelConfigResponse, ModelProviderInfo } from '@/lib/types';
import { updateModelConfig, verifyConnection, setApiKey } from '@/lib/api';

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
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [showKeys, setShowKeys] = useState<Record<string, boolean>>({});
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<{ id: string; success: boolean; latency: number; msg: string } | null>(null);
  const [savingKeyId, setSavingKeyId] = useState<string | null>(null);
  const [customModelInputs, setCustomModelInputs] = useState<Record<string, string>>({});

  if (!isOpen || !config) return null;

  // Filter down strictly to the popular frontier providers
  const allProviders = config.providers || [];
  const providers = allProviders.filter((p) => POPULAR_ALLOWED_IDS.includes(p.id));
  const effectiveProviders = providers.length > 0 ? providers : allProviders;

  const currentProvider =
    effectiveProviders.find((p) => p.id === selectedProviderId) || effectiveProviders[0];

  if (!currentProvider) return null;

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
      await setApiKey(providerId, key);
      const updatedProviders = allProviders.map((p) =>
        p.id === providerId ? { ...p, configured: true, status: 'connected' } : p
      );
      onConfigUpdated({
        ...config,
        providers: updatedProviders,
      });
      setKeyInputs((prev) => ({ ...prev, [providerId]: '' }));
      alert(`API key saved for ${currentProvider.name}!`);
    } catch (err: any) {
      alert(err.message || 'Failed to save API key');
    } finally {
      setSavingKeyId(null);
    }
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

              return (
                <div
                  key={provider.id}
                  onClick={() => setSelectedProviderId(provider.id)}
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
                      {provider.default_model}
                    </span>
                  </div>

                  <span
                    className={`w-2 h-2 rounded-full shrink-0 ${
                      provider.status === 'connected' || provider.configured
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
                      currentProvider.status === 'connected' || currentProvider.configured
                        ? 'bg-emerald-950/60 text-emerald-300 border-emerald-800/40'
                        : 'bg-amber-950/60 text-amber-300 border-amber-800/40'
                    }`}
                  >
                    {currentProvider.status === 'connected' || currentProvider.configured
                      ? '🟢 Ready'
                      : '🟠 Key Needed'}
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

            {/* API Key Configuration */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <label className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                  <Key className="w-3.5 h-3.5 text-amber-400" />
                  <span>API Key</span>
                </label>
                <span className="text-[11px] text-slate-400">
                  {currentProvider.configured ? '✓ Key saved in environment' : 'No key entered'}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <input
                    type={showKeys[currentProvider.id] ? 'text' : 'password'}
                    placeholder={currentProvider.configured ? '••••••••••••••••••••••••••••' : 'Paste API Key here...'}
                    value={keyInputs[currentProvider.id] || ''}
                    onChange={(e) =>
                      setKeyInputs({
                        ...keyInputs,
                        [currentProvider.id]: e.target.value,
                      })
                    }
                    className="w-full bg-[#0B0F17] border border-[#262C3A] rounded-xl px-3.5 py-2 pr-10 text-xs text-slate-200 focus:outline-none focus:border-amber-500 font-mono"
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
                  onClick={() => handleSaveApiKey(currentProvider.id)}
                  disabled={savingKeyId === currentProvider.id || !keyInputs[currentProvider.id]}
                  className="px-4 py-2 bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-bold rounded-xl transition shadow-md shadow-amber-500/20 disabled:opacity-40"
                >
                  {savingKeyId === currentProvider.id ? 'Saving...' : 'Save Key'}
                </button>
              </div>
            </div>

            {/* Test Connection Button */}
            <div className="pt-2 border-t border-[#222837] flex flex-wrap items-center justify-between gap-3">
              <button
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
