'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import {
  BrainCircuit,
  HardDrive,
  Clock,
  Cpu,
  Activity,
  ArrowRight,
  TrendingDown,
  Layers,
  Sparkles,
} from 'lucide-react';

export default function ModelsPage() {
  const [activeTab, setActiveTab] = useState<'tournament' | 'health'>('tournament');
  const models: any[] = [];

  return (
    <div className="h-full w-full overflow-y-auto p-6 flex flex-col items-center select-text text-xs">
      <div className="w-full max-w-5xl space-y-6 animate-fade-in">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222532] pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Resource-Aware Model Lifecycle
            </h1>
            <p className="text-[11px] text-slate-400">
              Benchmark, select, and monitor machine learning models strictly subject to hardware and latency constraints.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <Link
              href="/workspace"
              className="px-3.5 py-1.5 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 transition-colors shadow"
            >
              <span>View Workspace Code</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        </div>

        {/* Tab Switcher */}
        <div className="flex items-center gap-2 border-b border-[#222532] pb-2">
          <button
            onClick={() => setActiveTab('tournament')}
            className={`px-3 py-1.5 rounded text-xs font-medium transition-colors ${
              activeTab === 'tournament'
                ? 'bg-[#181a24] text-slate-100 border border-[#272b38]'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            Model Tournament &amp; Resource Leaderboard
          </button>
          <button
            onClick={() => setActiveTab('health')}
            className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
              activeTab === 'health'
                ? 'bg-[#181a24] text-slate-100 border border-[#272b38]'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Activity className="w-3.5 h-3.5 text-slate-400" />
            <span>Continuous Model Health &amp; Drift</span>
          </button>
        </div>

        {activeTab === 'tournament' ? (
          <div className="space-y-4 animate-fade-in">
            {/* Model Tournament Table */}
            <div className="border border-[#222532] rounded-lg overflow-hidden bg-[#101217]">
              <table className="w-full text-left border-collapse text-[11px] font-mono">
                <thead>
                  <tr className="bg-[#15171f] border-b border-[#222532] text-slate-400">
                    <th className="p-3">Algorithm</th>
                    <th className="p-3">Feasibility Status</th>
                    <th className="p-3">Est. RAM</th>
                    <th className="p-3">Actual RAM</th>
                    <th className="p-3">Runtime</th>
                    <th className="p-3">Inference Latency</th>
                    <th className="p-3">Target Metric</th>
                  </tr>
                </thead>
                <tbody>
                  {models.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="p-12 text-center text-slate-500">
                        <div className="max-w-sm mx-auto space-y-2">
                          <BrainCircuit className="w-8 h-8 text-slate-600 mx-auto" />
                          <div className="font-medium text-slate-300">No Model Tournaments Executed</div>
                          <p className="text-[11px] text-slate-500">
                            When an autonomous investigation identifies a modeling task, candidate algorithms will be benchmarked subject to your RAM and runtime constraints.
                          </p>
                        </div>
                      </td>
                    </tr>
                  ) : (
                    models.map((m) => null)
                  )}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          /* Continuous Health & Drift View */
          <div className="border border-dashed border-[#262a38] rounded-xl p-12 text-center flex flex-col items-center justify-center space-y-3 bg-[#111319] animate-fade-in">
            <div className="w-12 h-12 rounded-full bg-[#181b25] border border-[#272c3d] flex items-center justify-center text-slate-400">
              <Activity className="w-6 h-6" />
            </div>
            <div className="space-y-1 max-w-sm">
              <div className="font-semibold text-slate-200 text-sm">No Models Under Active Monitoring</div>
              <p className="text-[11px] text-slate-400">
                Models deployed from investigations will stream distribution drift, feature quality degradation, and target shifts here.
              </p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
