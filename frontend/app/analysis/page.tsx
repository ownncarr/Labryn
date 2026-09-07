'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import {
  Terminal,
  Code2,
  CheckCircle2,
  HelpCircle,
  BarChart2,
  Cpu,
  ArrowRight,
  Sparkles,
  Send,
  Layers,
  Network,
  Maximize2,
  Sliders,
  FileCode,
  Activity,
} from 'lucide-react';

export default function AnalysisPage() {
  const [objective, setObjective] = useState('');
  const [activeCanvasTab, setActiveCanvasTab] = useState<'evidence' | 'graph' | 'terminal'>('evidence');
  const [isRunning, setIsRunning] = useState(false);
  const [customPrompt, setCustomPrompt] = useState('');

  const steps: any[] = [];
  const analysisOptions: any[] = [];

  const handleLaunch = (e: React.FormEvent) => {
    e.preventDefault();
    if (!objective.trim()) return;
    setIsRunning(true);
  };

  return (
    <div className="h-full w-full flex flex-col bg-[#0c0d10] select-text text-xs overflow-hidden">
      {/* Top Objective Bar */}
      <form onSubmit={handleLaunch} className="h-12 px-4 border-b border-[#222532] bg-[#12141a] flex items-center justify-between gap-4 shrink-0">
        <div className="flex items-center gap-2 flex-1 max-w-3xl">
          <span className="font-semibold text-slate-300 text-xs shrink-0">Objective:</span>
          <input
            type="text"
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="Formulate your analytical objective or technical question..."
            className="flex-1 bg-[#161821] border border-[#272b38] focus:border-slate-400 rounded px-3 py-1.5 text-slate-200 text-xs outline-hidden placeholder:text-slate-500 font-sans"
          />
        </div>

        <div className="flex items-center gap-2">
          <button
            type="submit"
            disabled={!objective.trim()}
            className="px-3.5 py-1.5 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 disabled:opacity-40 transition-colors shadow"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Launch Investigation</span>
          </button>
        </div>
      </form>

      {/* Dual-Surface Investigation Room */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Pane: Agent Thought & Action Stream (~45%) */}
        <div className="w-[45%] h-full border-r border-[#222532] bg-[#0e1014] flex flex-col overflow-hidden">
          <div className="h-9 px-3 border-b border-[#222532] bg-[#12141a] flex items-center justify-between shrink-0 select-none">
            <div className="flex items-center gap-2">
              <Terminal className="w-3.5 h-3.5 text-slate-400" />
              <span className="font-semibold text-slate-200 text-xs">Autonomous Agent Stream</span>
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#1c1f2b] text-slate-400 font-mono">
                {steps.length} Steps
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-[10px] font-mono text-slate-400">
              <span className="w-2 h-2 rounded-full bg-slate-500 inline-block" />
              <span>Sandbox Standby</span>
            </div>
          </div>

          {/* Stream Item List or Clean Empty State */}
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {steps.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center p-6 space-y-3 border border-dashed border-[#222532] rounded-lg">
                <div className="w-10 h-10 rounded-full bg-[#161822] border border-[#262b3a] flex items-center justify-center text-slate-400">
                  <Terminal className="w-5 h-5" />
                </div>
                <div className="space-y-1 max-w-xs">
                  <div className="font-medium text-slate-200 text-xs">Agent Stream Idle</div>
                  <p className="text-[11px] text-slate-500 leading-relaxed">
                    Formulate a research objective above to begin. The agent will formulate hypotheses, execute sandboxed code, and record empirical findings.
                  </p>
                </div>
              </div>
            ) : (
              <div className="space-y-3">
                {/* Dynamically executed steps will stream here */}
              </div>
            )}
          </div>

          {/* Steerability Input */}
          <div className="p-2 border-t border-[#222532] bg-[#121419] flex items-center gap-2 shrink-0">
            <input
              type="text"
              value={customPrompt}
              onChange={(e) => setCustomPrompt(e.target.value)}
              placeholder="Intervene, steer the agent, or propose a custom hypothesis..."
              className="flex-1 bg-[#161821] border border-[#272b3a] focus:border-slate-400 rounded px-2.5 py-1.5 text-slate-200 text-xs outline-hidden placeholder:text-slate-500"
            />
            <button
              disabled={!customPrompt.trim()}
              className="p-1.5 rounded bg-slate-300 hover:bg-white text-slate-900 disabled:opacity-40 transition-colors"
            >
              <Send className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Right Pane: Evidence Canvas & Graph (~55%) */}
        <div className="flex-1 h-full bg-[#0b0c0f] flex flex-col overflow-hidden">
          {/* Canvas Tabs */}
          <div className="h-9 px-3 border-b border-[#222532] bg-[#101217] flex items-center justify-between shrink-0 select-none">
            <div className="flex items-center gap-1">
              <button
                onClick={() => setActiveCanvasTab('evidence')}
                className={`px-3 py-1 rounded text-xs transition-colors ${
                  activeCanvasTab === 'evidence'
                    ? 'bg-[#1e222d] text-slate-100 font-medium'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Discovered Evidence
              </button>
              <button
                onClick={() => setActiveCanvasTab('graph')}
                className={`px-3 py-1 rounded text-xs transition-colors ${
                  activeCanvasTab === 'graph'
                    ? 'bg-[#1e222d] text-slate-100 font-medium'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Hypothesis Tree DAG
              </button>
              <button
                onClick={() => setActiveCanvasTab('terminal')}
                className={`px-3 py-1 rounded text-xs transition-colors ${
                  activeCanvasTab === 'terminal'
                    ? 'bg-[#1e222d] text-slate-100 font-medium'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                Sandbox Logs
              </button>
            </div>

            <Link
              href="/models"
              className="px-2.5 py-1 rounded bg-[#1c1f2b] hover:bg-[#252a3a] border border-[#2b3142] text-slate-200 text-xs flex items-center gap-1.5 transition-colors"
            >
              <span>View Models</span>
              <ArrowRight className="w-3 h-3 text-slate-400" />
            </Link>
          </div>

          {/* Canvas Content Empty States */}
          <div className="flex-1 overflow-y-auto p-6 flex flex-col items-center justify-center text-center">
            {activeCanvasTab === 'evidence' && (
              <div className="border border-dashed border-[#222532] rounded-xl p-12 max-w-md space-y-3 bg-[#111319]">
                <div className="w-12 h-12 rounded-full bg-[#181a24] border border-[#262b3a] flex items-center justify-center text-slate-400 mx-auto">
                  <BarChart2 className="w-6 h-6" />
                </div>
                <div className="font-semibold text-slate-200 text-sm">No Findings Recorded Yet</div>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Statistical evidence, cohort breakdowns, and verified findings will populate here once the agent begins testing hypotheses against your data.
                </p>
              </div>
            )}

            {activeCanvasTab === 'graph' && (
              <div className="border border-dashed border-[#222532] rounded-xl p-12 max-w-md space-y-3 bg-[#111319]">
                <div className="w-12 h-12 rounded-full bg-[#181a24] border border-[#262b3a] flex items-center justify-center text-slate-400 mx-auto">
                  <Network className="w-6 h-6" />
                </div>
                <div className="font-semibold text-slate-200 text-sm">Hypothesis DAG Standby</div>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  The visual hypothesis tree will map branched investigations, supporting tests, and refuted pathways as the agent explores the objective.
                </p>
              </div>
            )}

            {activeCanvasTab === 'terminal' && (
              <div className="w-full h-full p-4 bg-[#0d0e12] border border-[#222532] rounded-lg font-mono text-[11px] text-slate-500 text-left space-y-1">
                <div># Local Sandbox Environment Trace</div>
                <div>Sandbox status: Standby (Awaiting dispatch)</div>
                <div>Configured limits: Set by project operational budget</div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
