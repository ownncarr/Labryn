'use client';

import React, { useState } from 'react';
import {
  Settings,
  Cpu,
  HardDrive,
  Shield,
  Key,
  Terminal,
  Save,
  Check,
} from 'lucide-react';

export default function SettingsPage() {
  const [saved, setSaved] = useState(false);

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  return (
    <div className="h-full w-full overflow-y-auto p-6 flex flex-col items-center select-text text-xs">
      <div className="w-full max-w-4xl space-y-6 animate-fade-in">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222532] pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              System &amp; Harness Settings
            </h1>
            <p className="text-[11px] text-slate-400">
              Configure physical execution bounds, sandbox engine paths, and external LLM reasoning providers.
            </p>
          </div>

          <button
            onClick={handleSave}
            className="px-4 py-2 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 transition-colors shadow"
          >
            {saved ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Save className="w-3.5 h-3.5" />}
            <span>{saved ? 'Preferences Saved' : 'Save Preferences'}</span>
          </button>
        </div>

        {/* Section 1: LLM Reasoning Providers (Model Agnostic) */}
        <div className="p-5 bg-[#12141a] border border-[#222532] rounded-lg space-y-4">
          <div className="flex items-center gap-2">
            <Key className="w-4 h-4 text-slate-400" />
            <h2 className="text-sm font-semibold text-slate-200">LLM Reasoning Engines (Pluggable)</h2>
          </div>
          <p className="text-[11px] text-slate-400">
            Labryn treats LLMs as interchangeable reasoning infrastructure. Model improvements act as tailwinds.
          </p>

          <div className="space-y-3 pt-1">
            <div>
              <label className="block text-slate-400 font-medium mb-1">Primary Agent Model</label>
              <select className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 outline-hidden">
                <option>Anthropic Claude 3.7 Sonnet (Recommended for technical reasoning)</option>
                <option>OpenAI GPT-4o</option>
                <option>Google Gemini 2.0 Flash / Pro</option>
                <option>Local Ollama / vLLM (Air-gapped on localhost:11434)</option>
              </select>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 font-medium mb-1">Anthropic API Key</label>
                <input
                  type="password"
                  defaultValue="sk-ant-api03-••••••••••••••••••••"
                  className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 font-mono outline-hidden"
                />
              </div>
              <div>
                <label className="block text-slate-400 font-medium mb-1">OpenAI API Key</label>
                <input
                  type="password"
                  defaultValue="sk-proj-••••••••••••••••••••"
                  className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 font-mono outline-hidden"
                />
              </div>
            </div>
          </div>
        </div>

        {/* Section 2: Machine Execution Sandbox */}
        <div className="p-5 bg-[#12141a] border border-[#222532] rounded-lg space-y-4">
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-slate-400" />
            <h2 className="text-sm font-semibold text-slate-200">Local Machine Execution &amp; Sandboxing</h2>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-400 font-medium mb-1">Default Global RAM Ceiling</label>
              <select className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 font-mono outline-hidden">
                <option>1,024 MB (1.0 GB)</option>
                <option>2,048 MB (2.0 GB)</option>
                <option>4,096 MB (4.0 GB)</option>
                <option>8,192 MB (8.0 GB)</option>
              </select>
            </div>
            <div>
              <label className="block text-slate-400 font-medium mb-1">Temporary Artifact Directory</label>
              <input
                type="text"
                defaultValue="~/.labryn/workspace_cache"
                className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 font-mono outline-hidden"
              />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
