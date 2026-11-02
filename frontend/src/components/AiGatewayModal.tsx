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

  const providers = config.providers || [];
  const currentProvider =
    providers.find((p) => p.id === selectedProviderId) || providers[0];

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
      const updatedProviders = providers.map((p) =>
        p.id === providerId ? { ...p, configured: true, status: 'connected' } : p
      );
      onConfigUpdated({
        ...config,
        providers: updatedProviders,
      });
      setKeyInputs((prev) => ({ ...prev, [providerId]: '' }));
      alert(`API key saved for ${providerId.toUpperCase()}!`);
    } catch (err: any) {
      alert(err.message || 'Failed to save API key');
    } finally {
      setSavingKeyId(null);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/85 backdrop-blur-md animate-in fade-in duration-200">
      <div className="relative w-full max-w-5xl max-h-[92vh] bg-gradient-to-b from-[#131722] to-[#0B0F17] border border-slate-800 rounded-3xl p-6 sm:p-8 shadow-2xl flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-800 pb-4 mb-5">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-2xl bg-gradient-to-tr from-indigo-600 to-cyan-500 flex items-center justify-center text-white shadow-lg shadow-indigo-500/25">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-lg sm:text-xl font-bold text-white">Universal AI Gateway</h3>
                <span className="text-[10px] uppercase font-bold tracking-wider px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                  OpenMaus Hub
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Switch cognitive intelligence across top AI providers with 0-downtime hot reloading
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="p-2 rounded-xl text-slate-400 hover:text-white hover:bg-slate-800 transition"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* 2-Pane Content */}
        <div className="flex-1 grid grid-cols-1 md:grid-cols-12 gap-5 overflow-hidden">
          {/* Left: Provider Selection Sidebar */}
          <div className="md:col-span-4 overflow-y-auto space-y-2 pr-1">
            <span className="text-[10px] font-bold uppercase tracking-wider text-slate-500 block mb-1">
              Select Provider
            </span>

            {providers.map((provider) => {
              const isSelected = selectedProviderId === provider.id;
              const isActiveEngine = config.active_provider === provider.id;

              return (
                <div
                  key={provider.id}
                  onClick={() => setSelectedProviderId(provider.id)}
                  className={`p-3 rounded-2xl cursor-pointer transition-all border flex items-center justify-between gap-2 ${
                    isSelected
                      ? 'bg-indigo-600/15 border-indigo-500/60 shadow-md shadow-indigo-600/10'
                      : 'bg-slate-900/50 hover:bg-slate-900 border-slate-800/80 hover:border-slate-700'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-bold text-slate-100">{provider.name}</span>
                      {isActiveEngine && (
                        <span className="text-[9px] uppercase font-bold px-1.5 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                          Active
                        </span>
                      )}
                    </div>
                    <span className="text-[11px] text-slate-400 truncate block mt-0.5">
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
          <div className="md:col-span-8 overflow-y-auto bg-slate-900/40 rounded-2xl border border-slate-800/80 p-5 space-y-5">
            {/* Provider Banner */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-800 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h4 className="text-base font-bold text-white">{currentProvider.name}</h4>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                      currentProvider.status === 'connected' || currentProvider.configured
                        ? 'bg-emerald-950/60 text-emerald-300 border-emerald-800/40'
                        : 'bg-amber-950/60 text-amber-300 border-amber-800/40'
                    }`}
                  >
                    {currentProvider.status === 'connected' || currentProvider.configured
                      ? '🟢 Ready'
                      : '🟠 Setup Required'}
                  </span>
                </div>
                <p className="text-xs text-slate-400 mt-1">{currentProvider.description}</p>
              </div>

              {currentProvider.auth_url && (
                <a
                  href={currentProvider.auth_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-xs text-indigo-400 hover:text-indigo-300 font-medium hover:underline self-start sm:self-center shrink-0"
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
                  Popular Model Presets (Click to Activate)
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
                        className={`px-3 py-1.5 rounded-xl text-xs font-medium transition border flex items-center gap-1.5 ${
                          isCurrent
                            ? 'bg-indigo-600 text-white border-indigo-500 shadow-md shadow-indigo-600/30'
                            : 'bg-slate-950/80 hover:bg-slate-800 text-slate-300 border-slate-800 hover:border-slate-700'
                        }`}
                      >
                        {isCurrent && <Check className="w-3 h-3 text-white" />}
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
                Custom Model ID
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
                  className="flex-1 bg-slate-950 border border-slate-800 rounded-xl px-3.5 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500 font-mono"
                />
                <button
                  onClick={() => {
                    const customModel =
                      customModelInputs[currentProvider.id] || currentProvider.default_model;
                    handleSelectModelPreset(currentProvider.id, customModel);
                  }}
                  className="px-4 py-2 bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold rounded-xl transition shadow-md shadow-indigo-600/20"
                >
                  Activate Model
                </button>
              </div>
            </div>

            {/* API Key Configuration */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <label className="text-xs font-bold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                  <Key className="w-3.5 h-3.5 text-indigo-400" />
                  <span>API Key</span>
                </label>
                <span className="text-[11px] text-slate-500">
                  {currentProvider.configured ? '✓ Key configured in environment' : 'No key detected'}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <input
                    type={showKeys[currentProvider.id] ? 'text' : 'password'}
                    placeholder={currentProvider.configured ? '••••••••••••••••••••••••••••' : 'Enter API Key...'}
                    value={keyInputs[currentProvider.id] || ''}
                    onChange={(e) =>
                      setKeyInputs({
                        ...keyInputs,
                        [currentProvider.id]: e.target.value,
                      })
                    }
                    className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3.5 py-2 pr-10 text-xs text-slate-200 focus:outline-none focus:border-indigo-500 font-mono"
                  />
                  <button
                    type="button"
                    onClick={() =>
                      setShowKeys({
                        ...showKeys,
                        [currentProvider.id]: !showKeys[currentProvider.id],
                      })
                    }
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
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
                  className="px-4 py-2 bg-slate-800 hover:bg-slate-700 text-white text-xs font-semibold rounded-xl transition border border-slate-700 disabled:opacity-50"
                >
                  {savingKeyId === currentProvider.id ? 'Saving...' : 'Save Key'}
                </button>
              </div>
            </div>

            {/* Test Connection Button */}
            <div className="pt-2 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-3">
              <button
                onClick={() => handleTestConnection(currentProvider.id)}
                disabled={testingId === currentProvider.id}
                className="px-4 py-2 rounded-xl bg-slate-800/90 hover:bg-slate-700 text-indigo-300 hover:text-white text-xs font-semibold flex items-center gap-1.5 border border-slate-700 transition"
              >
                {testingId === currentProvider.id ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400" />
                ) : (
                  <Zap className="w-3.5 h-3.5 text-indigo-400" />
                )}
                <span>
                  {testingId === currentProvider.id ? 'Pinging Vendor...' : '⚡ Test Connection'}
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
