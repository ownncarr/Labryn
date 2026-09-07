'use client';

import React, { useState, useEffect, useMemo } from 'react';
import {
  Key,
  Shield,
  Save,
  Check,
  Eye,
  EyeOff,
  ExternalLink,
  Sparkles,
  Server,
  Zap,
  CheckCircle2,
  Sliders,
  Database,
  Lock,
  CheckSquare,
  Square,
  RefreshCw,
  AlertCircle,
  Search,
  X,
  Layers,
} from 'lucide-react';
import { fetchLiveModelsAPI, LiveModelInfo } from '@/lib/api';

interface ModelDefinition {
  id: string;
  name: string;
  contextWindow: string;
  speed: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning';
  badge?: string;
  description: string;
  isChat?: boolean;
}

interface PlatformDefinition {
  id: string;
  name: string;
  iconName: string;
  description: string;
  keyPlaceholder: string;
  keyPrefix?: string;
  docsUrl: string;
  models: ModelDefinition[];
}

const DEFAULT_PLATFORMS: PlatformDefinition[] = [
  {
    id: 'anthropic',
    name: 'Anthropic',
    iconName: 'Claude',
    description: 'Premier technical reasoning, long-context analysis, and complex code synthesis.',
    keyPlaceholder: 'sk-ant-api03-...',
    keyPrefix: 'sk-ant-',
    docsUrl: 'https://console.anthropic.com/settings/keys',
    models: [
      {
        id: 'claude-3-7-sonnet-20250219',
        name: 'Claude 3.7 Sonnet',
        contextWindow: '200k tokens',
        speed: 'Deep Reasoning',
        badge: 'Recommended for Labrynn',
        description: 'Hybrid reasoning and coding model. Excels at complex data science pipelines and hypothesis testing.',
      },
      {
        id: 'claude-3-5-sonnet-20241022',
        name: 'Claude 3.5 Sonnet',
        contextWindow: '200k tokens',
        speed: 'Balanced',
        badge: 'Technical Flagship',
        description: 'High-performance frontier model for rigorous data analysis, schema validation, and SQL/Python generation.',
      },
      {
        id: 'claude-3-5-haiku-20241022',
        name: 'Claude 3.5 Haiku',
        contextWindow: '200k tokens',
        speed: 'Ultra Fast',
        badge: 'Fast & Lightweight',
        description: 'Rapid inductive screening and low-latency preprocessing before heavy sandbox model training.',
      },
      {
        id: 'claude-3-opus-20240229',
        name: 'Claude 3 Opus',
        contextWindow: '200k tokens',
        speed: 'Deep Reasoning',
        description: 'Deep analytical synthesis for comprehensive research reports and theoretical data exploration.',
      },
    ],
  },
  {
    id: 'openai',
    name: 'OpenAI',
    iconName: 'GPT',
    description: 'Industry-standard general reasoning, STEM problem solving, and structured tool calling.',
    keyPlaceholder: 'sk-proj-...',
    keyPrefix: 'sk-',
    docsUrl: 'https://platform.openai.com/api-keys',
    models: [
      {
        id: 'gpt-4o',
        name: 'GPT-4o (Omni)',
        contextWindow: '128k tokens',
        speed: 'Fast',
        badge: 'Recommended',
        description: 'Versatile multimodal flagship. Strong general coding, statistical reasoning, and data transformation.',
      },
      {
        id: 'o3-mini',
        name: 'o3-mini',
        contextWindow: '200k tokens',
        speed: 'Deep Reasoning',
        badge: 'STEM Champion',
        description: 'Reasoning-focused model designed for mathematics, empirical validation, and code debugging.',
      },
      {
        id: 'o1',
        name: 'o1 (Reasoning)',
        contextWindow: '200k tokens',
        speed: 'Deep Reasoning',
        description: 'Full slow-thinking research model. Ideal for complex root-cause drift analysis and hypothesis testing.',
      },
      {
        id: 'gpt-4o-mini',
        name: 'GPT-4o Mini',
        contextWindow: '128k tokens',
        speed: 'Ultra Fast',
        badge: 'Cost Efficient',
        description: 'Fast, budget-friendly baseline model for iterative dataset profiling and schema inspection.',
      },
    ],
  },
  {
    id: 'google',
    name: 'Google Gemini',
    iconName: 'Gemini',
    description: 'Massive million-token context windows and high-throughput multimodal intelligence.',
    keyPlaceholder: 'AIzaSy...',
    keyPrefix: 'AIza',
    docsUrl: 'https://aistudio.google.com/app/apikey',
    models: [
      {
        id: 'gemini-2.5-flash',
        name: 'Gemini 2.5 Flash',
        contextWindow: '1M tokens',
        speed: 'Ultra Fast',
        badge: 'High Throughput',
        description: 'Sub-second latency with massive 1M token context. Excellent for scanning entire tabular catalogs.',
      },
      {
        id: 'gemini-2.0-pro-exp',
        name: 'Gemini 2.0 Pro Experimental',
        contextWindow: '2M tokens',
        speed: 'Deep Reasoning',
        badge: '2M Context',
        description: 'Frontier reasoning engine with unmatched context capacity for large multi-table joins and raw log files.',
      },
      {
        id: 'gemini-1.5-pro',
        name: 'Gemini 1.5 Pro',
        contextWindow: '2M tokens',
        speed: 'Balanced',
        description: 'Production workhorse for long-horizon research tracking and expansive dataset ingestion.',
      },
    ],
  },
  {
    id: 'deepseek',
    name: 'DeepSeek',
    iconName: 'DeepSeek',
    description: 'Open-weights frontier reasoning models with competitive mathematical and coding mastery.',
    keyPlaceholder: 'sk-...',
    keyPrefix: 'sk-',
    docsUrl: 'https://platform.deepseek.com/api_keys',
    models: [
      {
        id: 'deepseek-reasoner',
        name: 'DeepSeek-R1 (Reasoner)',
        contextWindow: '64k tokens',
        speed: 'Deep Reasoning',
        badge: 'Open Weights Flagship',
        description: 'Chain-of-thought reinforced reasoning model. Outstanding statistical analysis and ML script generation.',
      },
      {
        id: 'deepseek-chat',
        name: 'DeepSeek-V3',
        contextWindow: '64k tokens',
        speed: 'Fast',
        description: 'Cost-effective high-throughput general reasoning and data exploration engine.',
      },
    ],
  },
  {
    id: 'groq',
    name: 'Groq (LPU)',
    iconName: 'Groq',
    description: 'Ultra-low latency inference engine running open models at 300-500 tokens per second.',
    keyPlaceholder: 'gsk_...',
    keyPrefix: 'gsk_',
    docsUrl: 'https://console.groq.com/keys',
    models: [
      {
        id: 'llama-3.3-70b-versatile',
        name: 'Llama 3.3 70B Versatile',
        contextWindow: '128k tokens',
        speed: 'Ultra Fast',
        badge: '300+ tok/sec',
        description: 'Near-instantaneous feedback loops for rapid sandbox script drafting and real-time telemetry streaming.',
      },
      {
        id: 'deepseek-r1-distill-llama-70b',
        name: 'DeepSeek R1 Distill Llama 70B',
        contextWindow: '128k tokens',
        speed: 'Fast',
        badge: 'Fast Reasoning',
        description: 'Distilled reasoning model executed at hardware speed on Groq LPUs.',
      },
    ],
  },
  {
    id: 'ollama',
    name: 'Ollama / Local (Air-Gapped)',
    iconName: 'Local',
    description: 'Private, on-premises execution for strictly confidential enterprise datasets without internet egress.',
    keyPlaceholder: 'http://localhost:11434 (Host URL)',
    docsUrl: 'https://ollama.com',
    models: [
      {
        id: 'qwen2.5-coder:32b',
        name: 'Qwen 2.5 Coder (32B)',
        contextWindow: '32k tokens',
        speed: 'Balanced',
        badge: 'Local Best',
        description: 'Leading open coding model. Capable of drafting complex pandas, polars, and scikit-learn pipelines.',
      },
      {
        id: 'llama3.2:latest',
        name: 'Llama 3.2 (3B / 8B)',
        contextWindow: '128k tokens',
        speed: 'Fast',
        description: 'Lightweight local model suitable for rapid air-gapped schema inspections on developer laptops.',
      },
      {
        id: 'deepseek-r1:14b',
        name: 'DeepSeek-R1 (14B Local)',
        contextWindow: '64k tokens',
        speed: 'Deep Reasoning',
        badge: 'Air-Gapped',
        description: 'Reasoning model distilled for local GPU/Apple Silicon Mac execution.',
      },
    ],
  },
];

export default function SettingsPage() {
  const [selectedPlatform, setSelectedPlatform] = useState<string>('anthropic');
  const [apiKeys, setApiKeys] = useState<Record<string, string>>({
    anthropic: '',
    openai: '',
    google: '',
    deepseek: '',
    groq: '',
    ollama: 'http://localhost:11434',
  });
  const [preferredModels, setPreferredModels] = useState<Record<string, string>>({
    anthropic: 'claude-3-7-sonnet-20250219',
    openai: 'gpt-4o',
    google: 'gemini-2.5-flash',
    deepseek: 'deepseek-reasoner',
    groq: 'llama-3.3-70b-versatile',
    ollama: 'qwen2.5-coder:32b',
  });

  // Live Fetched Models Cache
  const [liveModels, setLiveModels] = useState<Record<string, LiveModelInfo[]>>({});
  const [liveFetchedAt, setLiveFetchedAt] = useState<Record<string, string>>({});
  const [isFetchingModels, setIsFetchingModels] = useState<boolean>(false);
  const [fetchError, setFetchError] = useState<string | null>(null);

  // Filter & Search
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [onlyReasoning, setOnlyReasoning] = useState<boolean>(true);

  const [showKey, setShowKey] = useState<boolean>(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [manualSaved, setManualSaved] = useState(false);

  // Sandbox settings
  const [ramCeiling, setRamCeiling] = useState('1024');
  const [timeoutSec, setTimeoutSec] = useState('30');
  const [isolationMode, setIsolationMode] = useState('subprocess');
  const [artifactDir, setArtifactDir] = useState('~/.labrynn/workspace_cache');

  // Load persisted settings on mount
  useEffect(() => {
    try {
      const savedKeys = localStorage.getItem('labrynn_api_keys') || localStorage.getItem('labryn_api_keys');
      if (savedKeys) setApiKeys((prev) => ({ ...prev, ...JSON.parse(savedKeys) }));

      const savedModels = localStorage.getItem('labrynn_preferred_models') || localStorage.getItem('labryn_preferred_models');
      if (savedModels) setPreferredModels((prev) => ({ ...prev, ...JSON.parse(savedModels) }));

      const savedPlatform = localStorage.getItem('labrynn_selected_platform') || localStorage.getItem('labryn_selected_platform');
      if (savedPlatform) setSelectedPlatform(savedPlatform);

      const savedLiveModels = localStorage.getItem('labrynn_live_models') || localStorage.getItem('labryn_live_models');
      if (savedLiveModels) setLiveModels(JSON.parse(savedLiveModels));

      const savedFetchedAt = localStorage.getItem('labrynn_live_fetched_at') || localStorage.getItem('labryn_live_fetched_at');
      if (savedFetchedAt) setLiveFetchedAt(JSON.parse(savedFetchedAt));

      const savedSandbox = localStorage.getItem('labrynn_sandbox_settings') || localStorage.getItem('labryn_sandbox_settings');
      if (savedSandbox) {
        const parsed = JSON.parse(savedSandbox);
        if (parsed.ramCeiling) setRamCeiling(parsed.ramCeiling);
        if (parsed.timeoutSec) setTimeoutSec(parsed.timeoutSec);
        if (parsed.isolationMode) setIsolationMode(parsed.isolationMode);
        if (parsed.artifactDir) setArtifactDir(parsed.artifactDir);
      }
    } catch {
      // Ignore localStorage errors
    }
  }, []);

  const triggerToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => {
      setToastMessage(null);
    }, 3500);
  };

  const handlePlatformChange = (platformId: string) => {
    setSelectedPlatform(platformId);
    setShowKey(false);
    setFetchError(null);
    setSearchQuery('');
    try {
      localStorage.setItem('labrynn_selected_platform', platformId);
      localStorage.setItem('labryn_selected_platform', platformId);
    } catch {
      // Ignore
    }
  };

  const handleKeyChange = (value: string) => {
    const updated = { ...apiKeys, [selectedPlatform]: value };
    setApiKeys(updated);
    try {
      localStorage.setItem('labrynn_api_keys', JSON.stringify(updated));
      localStorage.setItem('labryn_api_keys', JSON.stringify(updated));
    } catch {
      // Ignore
    }
  };

  const handleSelectModel = (modelId: string, modelName: string) => {
    const updated = { ...preferredModels, [selectedPlatform]: modelId };
    setPreferredModels(updated);
    try {
      localStorage.setItem('labrynn_preferred_models', JSON.stringify(updated));
      localStorage.setItem('labryn_preferred_models', JSON.stringify(updated));
    } catch {
      // Ignore
    }
    triggerToast(`Preference saved: ${modelName} is active for ${currentPlatform.name}.`);
  };

  // Live Model Fetching
  const handleFetchLiveModels = async () => {
    const key = apiKeys[selectedPlatform] || '';
    if (selectedPlatform !== 'ollama' && !key.trim()) {
      setFetchError(`Please enter a valid API key for ${currentPlatform.name} first.`);
      return;
    }

    setIsFetchingModels(true);
    setFetchError(null);

    try {
      const endpoint = selectedPlatform === 'ollama' ? key || 'http://localhost:11434' : undefined;
      const res = await fetchLiveModelsAPI(selectedPlatform, key, endpoint);

      if (res.ok && res.models) {
        const updatedLiveModels = { ...liveModels, [selectedPlatform]: res.models };
        const updatedFetchedAt = { ...liveFetchedAt, [selectedPlatform]: res.fetchedAt };

        setLiveModels(updatedLiveModels);
        setLiveFetchedAt(updatedFetchedAt);

        try {
          localStorage.setItem('labrynn_live_models', JSON.stringify(updatedLiveModels));
          localStorage.setItem('labrynn_live_fetched_at', JSON.stringify(updatedFetchedAt));
          localStorage.setItem('labryn_live_models', JSON.stringify(updatedLiveModels));
          localStorage.setItem('labryn_live_fetched_at', JSON.stringify(updatedFetchedAt));
        } catch {
          // Ignore
        }

        if (res.models.length > 0) {
          // Check if current preference exists in the newly fetched list
          const currentPref = preferredModels[selectedPlatform];
          const exists = res.models.some((m) => m.id === currentPref);
          if (!exists) {
            const firstModel = res.models[0];
            const updatedPrefs = { ...preferredModels, [selectedPlatform]: firstModel.id };
            setPreferredModels(updatedPrefs);
            try {
              localStorage.setItem('labrynn_preferred_models', JSON.stringify(updatedPrefs));
              localStorage.setItem('labryn_preferred_models', JSON.stringify(updatedPrefs));
            } catch {
              // Ignore
            }
            triggerToast(
              `Live sync complete! ${res.count} models found. Defaulted active model to ${firstModel.name}.`
            );
          } else {
            triggerToast(`Successfully fetched ${res.count} live models from ${currentPlatform.name}!`);
          }
        } else {
          triggerToast(res.message || `Connected to ${currentPlatform.name}, but 0 models were returned.`);
        }
      }
    } catch (err: any) {
      setFetchError(err.message || 'An error occurred while communicating with the provider API.');
      triggerToast(`Live fetch failed: ${err.message}`);
    } finally {
      setIsFetchingModels(false);
    }
  };

  const handleManualSaveAll = () => {
    setManualSaved(true);
    try {
      localStorage.setItem('labrynn_api_keys', JSON.stringify(apiKeys));
      localStorage.setItem('labrynn_preferred_models', JSON.stringify(preferredModels));
      localStorage.setItem('labrynn_selected_platform', selectedPlatform);
      localStorage.setItem('labrynn_live_models', JSON.stringify(liveModels));
      localStorage.setItem(
        'labrynn_sandbox_settings',
        JSON.stringify({ ramCeiling, timeoutSec, isolationMode, artifactDir })
      );
      // Mirror to legacy keys
      localStorage.setItem('labryn_api_keys', JSON.stringify(apiKeys));
      localStorage.setItem('labryn_preferred_models', JSON.stringify(preferredModels));
      localStorage.setItem('labryn_selected_platform', selectedPlatform);
      localStorage.setItem('labryn_live_models', JSON.stringify(liveModels));
      localStorage.setItem(
        'labryn_sandbox_settings',
        JSON.stringify({ ramCeiling, timeoutSec, isolationMode, artifactDir })
      );
    } catch {
      // Ignore
    }
    triggerToast('All system preferences & live model choices successfully saved.');
    setTimeout(() => setManualSaved(false), 2000);
  };

  const currentPlatform = DEFAULT_PLATFORMS.find((p) => p.id === selectedPlatform) || DEFAULT_PLATFORMS[0];
  const currentKey = apiKeys[selectedPlatform] || '';
  const isKeyConfigured = Boolean(currentKey.trim() && currentKey !== 'http://localhost:11434');

  // Live models vs default fallback models
  const platformLiveList = liveModels[selectedPlatform] || [];
  const isLiveActive = platformLiveList.length > 0;
  const rawModelList: Array<LiveModelInfo | ModelDefinition> = isLiveActive
    ? platformLiveList
    : currentPlatform.models;

  const currentPreferredModel = preferredModels[selectedPlatform] || rawModelList[0]?.id || '';

  // Filter models based on search query and reasoning filters
  const filteredModels = useMemo(() => {
    let list = rawModelList;

    if (selectedPlatform === 'openai' && isLiveActive && onlyReasoning) {
      list = list.filter((m) => {
        const item = m as LiveModelInfo;
        return item.isChat !== false;
      });
    }

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase().trim();
      list = list.filter(
        (m) =>
          m.id.toLowerCase().includes(q) ||
          m.name.toLowerCase().includes(q) ||
          m.description.toLowerCase().includes(q) ||
          (m.badge && m.badge.toLowerCase().includes(q))
      );
    }

    return list;
  }, [rawModelList, searchQuery, selectedPlatform, isLiveActive, onlyReasoning]);

  return (
    <div className="h-full w-full overflow-y-auto p-6 flex flex-col items-center select-text text-xs">
      <div className="w-full max-w-5xl space-y-6">
        {/* Toast Alert */}
        {toastMessage && (
          <div className="fixed bottom-6 right-6 z-50 bg-[#151922] border border-emerald-500/40 text-slate-200 px-4 py-3 rounded-lg shadow-2xl flex items-center gap-2.5 animate-in fade-in slide-in-from-bottom-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span className="text-xs font-medium">{toastMessage}</span>
          </div>
        )}

        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222532] pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              System &amp; Harness Settings
            </h1>
            <p className="text-[11px] text-slate-400 pt-0.5">
              Configure external LLM reasoning providers, fetch live account models, and tune physical sandbox bounds.
            </p>
          </div>

          <button
            onClick={handleManualSaveAll}
            className="px-4 py-2 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer"
          >
            {manualSaved ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Save className="w-3.5 h-3.5" />}
            <span>{manualSaved ? 'Preferences Saved' : 'Save Preferences'}</span>
          </button>
        </div>

        {/* =========================================================================
            SECTION 1: PLUGGABLE LLM REASONING PLATFORMS & LIVE MODELS
           ========================================================================= */}
        <div className="p-6 bg-[#12141a] border border-[#222532] rounded-xl space-y-6">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-slate-100 font-semibold text-sm">
              <Key className="w-4 h-4 text-slate-400" />
              <span>LLM Reasoning Engines (Live Discovery)</span>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              Labrynn connects directly to your provider account to fetch active, live models in real time.
              Select your platform, paste your API credentials, click <strong className="text-slate-200">Fetch Live Models</strong>, and pick your active reasoning model.
            </p>
          </div>

          {/* Step 1: Choose Platform */}
          <div className="space-y-2.5">
            <label className="text-[11px] font-semibold text-slate-300 uppercase tracking-wider block">
              Step 1: Select Platform
            </label>
            <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2">
              {DEFAULT_PLATFORMS.map((platform) => {
                const isSelected = platform.id === selectedPlatform;
                const hasKey = Boolean(apiKeys[platform.id]?.trim());
                const liveCount = liveModels[platform.id]?.length || 0;

                return (
                  <button
                    key={platform.id}
                    onClick={() => handlePlatformChange(platform.id)}
                    className={`relative flex flex-col items-start justify-between p-3 rounded-lg border text-left transition-all cursor-pointer ${
                      isSelected
                        ? 'bg-[#191d29] border-[#3b82f6] shadow-sm ring-1 ring-blue-500/20 text-slate-100'
                        : 'bg-[#151720] border-[#222634] hover:bg-[#181a24] text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <div className="flex items-center justify-between w-full mb-1.5">
                      <span className="font-semibold text-xs text-slate-200">{platform.name}</span>
                      {hasKey && (
                        <span
                          className="w-1.5 h-1.5 rounded-full bg-emerald-400 shadow-xs"
                          title="Key Configured"
                        />
                      )}
                    </div>
                    <span className="text-[10px] text-slate-400 leading-tight">
                      {liveCount > 0 ? (
                        <span className="text-emerald-400 font-medium flex items-center gap-1">
                          <span className="w-1 h-1 rounded-full bg-emerald-400" />
                          {liveCount} Live
                        </span>
                      ) : (
                        `${platform.models.length} Default`
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Step 2: Paste API Key & Fetch Live Models Action */}
          <div className="p-4 bg-[#151720] border border-[#242735] rounded-lg space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <label className="text-xs font-medium text-slate-200 block">
                  {currentPlatform.name} {currentPlatform.id === 'ollama' ? 'Host Endpoint' : 'API Key'}
                </label>
                <p className="text-[10px] text-slate-400">
                  {currentPlatform.description}
                </p>
              </div>

              <a
                href={currentPlatform.docsUrl}
                target="_blank"
                rel="noreferrer"
                className="text-[10px] text-blue-400 hover:text-blue-300 flex items-center gap-1 transition-colors"
              >
                <span>Get {currentPlatform.name} Key</span>
                <ExternalLink className="w-3 h-3" />
              </a>
            </div>

            {/* Input Row with Live Fetch Button */}
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
              <div className="relative flex-1 flex items-center">
                <input
                  type={showKey || currentPlatform.id === 'ollama' ? 'text' : 'password'}
                  value={currentKey}
                  onChange={(e) => handleKeyChange(e.target.value)}
                  placeholder={currentPlatform.keyPlaceholder}
                  className="w-full bg-[#111319] border border-[#272b3a] focus:border-blue-500 rounded-md py-2.5 pl-3 pr-20 text-slate-200 font-mono text-xs outline-hidden transition-colors"
                />

                <div className="absolute right-2 flex items-center gap-1.5">
                  {currentPlatform.id !== 'ollama' && (
                    <button
                      type="button"
                      onClick={() => setShowKey(!showKey)}
                      className="p-1 rounded text-slate-400 hover:text-slate-200 hover:bg-[#1f2230] transition-colors"
                      title={showKey ? 'Hide key' : 'Show key'}
                    >
                      {showKey ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                    </button>
                  )}
                  {isKeyConfigured ? (
                    <span className="px-1.5 py-0.5 rounded text-[10px] bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-medium">
                      Set
                    </span>
                  ) : (
                    <span className="px-1.5 py-0.5 rounded text-[10px] bg-slate-800 text-slate-400 border border-slate-700 font-medium">
                      Not Set
                    </span>
                  )}
                </div>
              </div>

              {/* FETCH LIVE MODELS BUTTON */}
              <button
                type="button"
                onClick={handleFetchLiveModels}
                disabled={isFetchingModels || (!currentKey.trim() && currentPlatform.id !== 'ollama')}
                className={`px-4 py-2.5 rounded-md font-medium text-xs flex items-center justify-center gap-2 shrink-0 transition-all cursor-pointer ${
                  !currentKey.trim() && currentPlatform.id !== 'ollama'
                    ? 'bg-[#1e212b] text-slate-400 border border-[#2b3040] cursor-not-allowed'
                    : isFetchingModels
                    ? 'bg-blue-600/60 text-white cursor-wait'
                    : 'bg-blue-600 hover:bg-blue-500 text-white shadow-md shadow-blue-500/20 active:scale-95'
                }`}
              >
                <RefreshCw className={`w-3.5 h-3.5 ${isFetchingModels ? 'animate-spin' : ''}`} />
                <span>{isFetchingModels ? 'Fetching Live...' : 'Fetch Models'}</span>
              </button>
            </div>

            {/* Error Banner */}
            {fetchError && (
              <div className="p-3 bg-red-950/40 border border-red-500/30 rounded-lg text-red-200 flex items-start gap-2.5 animate-in fade-in">
                <AlertCircle className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
                <div className="flex-1 text-[11px] leading-relaxed">
                  <span className="font-semibold text-red-300 block mb-0.5">Live Model Discovery Error:</span>
                  <span>{fetchError}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setFetchError(null)}
                  className="text-red-400 hover:text-red-200 transition-colors p-0.5"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            {/* Live Synchronized Status Bar */}
            {isLiveActive && (
              <div className="flex items-center justify-between p-2 bg-emerald-950/20 border border-emerald-500/20 rounded-md text-[11px] text-emerald-400">
                <div className="flex items-center gap-1.5">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  <span>
                    Live Connected: <strong>{platformLiveList.length} models</strong> retrieved directly from {currentPlatform.name} API.
                  </span>
                  {liveFetchedAt[selectedPlatform] && (
                    <span className="text-[10px] text-emerald-400/60 font-mono ml-1">
                      (Synced {new Date(liveFetchedAt[selectedPlatform]).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })})
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={handleFetchLiveModels}
                  disabled={isFetchingModels}
                  className="text-[10px] text-slate-300 hover:text-white flex items-center gap-1 bg-[#1a202c] hover:bg-[#232b3b] px-2 py-0.5 rounded border border-[#2d3748] transition-colors cursor-pointer"
                >
                  <RefreshCw className={`w-2.5 h-2.5 ${isFetchingModels ? 'animate-spin text-blue-400' : ''}`} />
                  <span>Refresh</span>
                </button>
              </div>
            )}

            <div className="flex items-center gap-1.5 text-[10px] text-slate-400 pt-0.5">
              <Lock className="w-3 h-3 text-slate-400" />
              <span>
                Stored securely in your local environment and directly injected into the LangGraph execution harness.
              </span>
            </div>
          </div>

          {/* Step 3: Available Models List with Live Selection */}
          <div className="space-y-3 pt-1">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#202330] pb-2.5">
              <div>
                <div className="flex items-center gap-2">
                  <label className="text-[11px] font-semibold text-slate-300 uppercase tracking-wider block">
                    Step 2: Available Models for {currentPlatform.name}
                  </label>
                  {isLiveActive ? (
                    <span className="px-1.5 py-0.2 rounded text-[9px] font-mono bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                      LIVE ({filteredModels.length})
                    </span>
                  ) : (
                    <span className="px-1.5 py-0.2 rounded text-[9px] font-mono bg-slate-800 text-slate-400 border border-slate-700">
                      OFFLINE BASELINE
                    </span>
                  )}
                </div>
                <p className="text-[10px] text-slate-400 pt-0.5">
                  Click any model card to select. Your preference is saved immediately for all research workflows.
                </p>
              </div>

              <div className="text-[10px] text-slate-400 font-mono bg-[#151720] px-3 py-1.5 rounded border border-[#222634] self-start sm:self-center">
                Active Preference:{' '}
                <span className="text-emerald-400 font-semibold">
                  {rawModelList.find((m) => m.id === currentPreferredModel)?.name || currentPreferredModel}
                </span>
              </div>
            </div>

            {/* If NOT live yet, show prompt encouraging user to fetch live models */}
            {!isLiveActive && (
              <div className="p-3.5 bg-[#151822] border border-blue-500/20 rounded-lg flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-1.5 text-blue-300 font-semibold text-xs">
                    <Sparkles className="w-3.5 h-3.5 text-blue-400 shrink-0" />
                    <span>Live Model Discovery</span>
                  </div>
                  <p className="text-[11px] text-slate-400">
                    Showing default models. Paste your {currentPlatform.name} API key above and click{' '}
                    <strong className="text-slate-200">Fetch Models</strong> to load your account&apos;s exact live models.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleFetchLiveModels}
                  disabled={isFetchingModels || (!currentKey.trim() && currentPlatform.id !== 'ollama')}
                  className={`px-3 py-1.5 rounded font-medium text-xs flex items-center gap-1.5 shrink-0 transition-all cursor-pointer ${
                    !currentKey.trim() && currentPlatform.id !== 'ollama'
                      ? 'bg-[#1e2230] text-slate-400 border border-[#2c3345] cursor-not-allowed'
                      : 'bg-blue-600 hover:bg-blue-500 text-white shadow-xs'
                  }`}
                >
                  <RefreshCw className={`w-3 h-3 ${isFetchingModels ? 'animate-spin' : ''}`} />
                  <span>{isFetchingModels ? 'Fetching...' : 'Fetch Live Models'}</span>
                </button>
              </div>
            )}

            {/* Filter / Search Bar if more than 4 models */}
            {rawModelList.length > 4 && (
              <div className="flex flex-col sm:flex-row gap-2 items-center justify-between pt-1">
                <div className="relative flex-1 w-full">
                  <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-slate-400" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder={`Filter ${rawModelList.length} models by name or capability...`}
                    className="w-full bg-[#14161f] border border-[#272b3a] focus:border-blue-500 rounded-md py-1.5 pl-8 pr-7 text-xs text-slate-200 outline-hidden transition-colors"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      className="absolute right-2 top-2 text-slate-400 hover:text-slate-200"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {selectedPlatform === 'openai' && isLiveActive && (
                  <button
                    type="button"
                    onClick={() => setOnlyReasoning(!onlyReasoning)}
                    className={`px-2.5 py-1.5 rounded text-[11px] font-medium border flex items-center gap-1.5 shrink-0 transition-colors cursor-pointer ${
                      onlyReasoning
                        ? 'bg-blue-600/20 text-blue-300 border-blue-500/30'
                        : 'bg-[#151720] text-slate-400 border-[#262a39] hover:text-slate-200'
                    }`}
                  >
                    <Layers className="w-3 h-3" />
                    <span>{onlyReasoning ? 'Reasoning & Chat Models Only' : 'Showing All Models'}</span>
                  </button>
                )}
              </div>
            )}

            {/* Empty Search Results */}
            {filteredModels.length === 0 && (
              <div className="p-8 text-center bg-[#14161f] border border-[#222634] rounded-lg space-y-2">
                <p className="text-slate-400 text-xs">No models match your search &quot;{searchQuery}&quot;.</p>
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  className="text-xs text-blue-400 hover:text-blue-300 font-medium"
                >
                  Clear search filter
                </button>
              </div>
            )}

            {/* Grid of Models with Checkboxes */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {filteredModels.map((model) => {
                const isSelected = currentPreferredModel === model.id;

                return (
                  <div
                    key={model.id}
                    onClick={() => handleSelectModel(model.id, model.name)}
                    className={`group relative p-3.5 rounded-lg border cursor-pointer transition-all flex items-start gap-3 select-none ${
                      isSelected
                        ? 'bg-[#181d28] border-emerald-500/50 ring-1 ring-emerald-500/30 shadow-xs'
                        : 'bg-[#14161f] border-[#222634] hover:bg-[#181b25] hover:border-[#2d3345]'
                    }`}
                  >
                    {/* Checkbox Icon */}
                    <div className="pt-0.5 shrink-0">
                      {isSelected ? (
                        <CheckSquare className="w-4 h-4 text-emerald-400" />
                      ) : (
                        <Square className="w-4 h-4 text-slate-400 group-hover:text-slate-300" />
                      )}
                    </div>

                    {/* Model Info */}
                    <div className="flex-1 min-w-0 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span
                            className={`font-semibold text-xs truncate ${
                              isSelected ? 'text-slate-100' : 'text-slate-300'
                            }`}
                            title={model.name}
                          >
                            {model.name}
                          </span>
                          {isLiveActive && (
                            <span className="px-1 py-0.2 rounded text-[8px] font-mono bg-cyan-950/40 text-cyan-400 border border-cyan-500/20 shrink-0">
                              LIVE
                            </span>
                          )}
                        </div>

                        {isSelected && (
                          <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30 flex items-center gap-1 shrink-0">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                            ACTIVE
                          </span>
                        )}

                        {!isSelected && model.badge && (
                          <span className="px-1.5 py-0.5 rounded text-[9px] bg-blue-500/10 text-blue-300 border border-blue-500/20 font-medium shrink-0">
                            {model.badge}
                          </span>
                        )}
                      </div>

                      <p className="text-[10px] text-slate-400 leading-relaxed line-clamp-2">
                        {model.description}
                      </p>

                      <div className="flex items-center gap-3 text-[10px] text-slate-400 pt-1 font-mono">
                        {model.contextWindow && (
                          <span className="flex items-center gap-1">
                            <Database className="w-2.5 h-2.5 text-slate-400" />
                            <span>{model.contextWindow}</span>
                          </span>
                        )}
                        {model.speed && (
                          <span className="flex items-center gap-1">
                            <Zap className="w-2.5 h-2.5 text-amber-400" />
                            <span>{model.speed}</span>
                          </span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* =========================================================================
            SECTION 2: LOCAL MACHINE EXECUTION & SANDBOXING
           ========================================================================= */}
        <div className="p-6 bg-[#12141a] border border-[#222532] rounded-xl space-y-5">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-slate-100 font-semibold text-sm">
              <Shield className="w-4 h-4 text-slate-400" />
              <span>Local Machine Execution &amp; Sandboxing</span>
            </div>
            <p className="text-[11px] text-slate-400">
              Configure strict physical hardware ceilings, execution timeouts, and workspace file storage for sandbox Python/SQL scripts.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
            {/* RAM Ceiling */}
            <div className="space-y-1.5">
              <label className="block text-slate-300 font-medium text-xs">
                Default Global RAM Ceiling
              </label>
              <select
                value={ramCeiling}
                onChange={(e) => {
                  setRamCeiling(e.target.value);
                  triggerToast(`RAM ceiling updated to ${e.target.value} MB.`);
                }}
                className="w-full bg-[#161821] border border-[#272b3a] focus:border-blue-500 rounded p-2 text-slate-200 font-mono text-xs outline-hidden"
              >
                <option value="512">512 MB (Strict Minimal)</option>
                <option value="1024">1,024 MB (1.0 GB - Standard Benchmark)</option>
                <option value="2048">2,048 MB (2.0 GB - Mid-scale ML)</option>
                <option value="4096">4,096 MB (4.0 GB - Gradient Boosting)</option>
                <option value="8192">8,192 MB (8.0 GB - Heavy PyTorch)</option>
              </select>
              <p className="text-[10px] text-slate-400">
                Models estimating memory above this threshold are automatically marked <code>EXCEEDED_RAM</code> in tournaments.
              </p>
            </div>

            {/* Sandbox Execution Timeout */}
            <div className="space-y-1.5">
              <label className="block text-slate-300 font-medium text-xs">
                Sandbox Execution Timeout
              </label>
              <select
                value={timeoutSec}
                onChange={(e) => {
                  setTimeoutSec(e.target.value);
                  triggerToast(`Timeout ceiling updated to ${e.target.value} seconds.`);
                }}
                className="w-full bg-[#161821] border border-[#272b3a] focus:border-blue-500 rounded p-2 text-slate-200 font-mono text-xs outline-hidden"
              >
                <option value="15">15 Seconds (Fast Unit)</option>
                <option value="30">30 Seconds (Standard Loop)</option>
                <option value="60">60 Seconds (1 Minute)</option>
                <option value="120">120 Seconds (2 Minutes)</option>
                <option value="300">300 Seconds (5 Minutes)</option>
              </select>
              <p className="text-[10px] text-slate-400">
                Subprocesses exceeding this wall-clock limit are terminated to prevent runaway infinite loops.
              </p>
            </div>

            {/* Isolation Mode */}
            <div className="space-y-1.5">
              <label className="block text-slate-300 font-medium text-xs">
                Process Isolation Mode
              </label>
              <select
                value={isolationMode}
                onChange={(e) => {
                  setIsolationMode(e.target.value);
                  triggerToast(`Isolation mode set to ${e.target.value}.`);
                }}
                className="w-full bg-[#161821] border border-[#272b3a] focus:border-blue-500 rounded p-2 text-slate-200 font-mono text-xs outline-hidden"
              >
                <option value="subprocess">Isolated Python Subprocess with psutil &amp; rlimit (Native)</option>
                <option value="docker">Docker Container Sandbox (Network Isolated)</option>
                <option value="virtualenv">Local Workspace Virtualenv (.venv)</option>
              </select>
              <p className="text-[10px] text-slate-400">
                Determines how analytical Python scripts are sandboxed from host machine files.
              </p>
            </div>

            {/* Temporary Artifact Directory */}
            <div className="space-y-1.5">
              <label className="block text-slate-300 font-medium text-xs">
                Workspace Storage Directory
              </label>
              <input
                type="text"
                value={artifactDir}
                onChange={(e) => setArtifactDir(e.target.value)}
                className="w-full bg-[#161821] border border-[#272b3a] focus:border-blue-500 rounded p-2 text-slate-200 font-mono text-xs outline-hidden"
              >
              </input>
              <p className="text-[10px] text-slate-400">
                Local directory storing datasets, models, plots, and reproduction scripts.
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
