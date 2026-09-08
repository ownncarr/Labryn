'use client';

import React, { useState, useEffect } from 'react';
import Link from 'next/link';
import { useLabryn } from '@/lib/store';
import { AgentStream } from '@/components/stream/AgentStream';
import { EvidenceCanvas } from '@/components/canvas/EvidenceCanvas';
import { SocraticFramingModal } from '@/components/socratic/SocraticFramingModal';
import {
  Sparkles,
  FlaskConical,
  Play,
  Scale,
  Database,
  Layers,
  ArrowRight,
  Sliders,
  CheckCircle2,
  RefreshCw,
} from 'lucide-react';
import { AutonomyMode } from '@/types/labryn';

export default function AnalysisPage() {
  const {
    activeProject,
    updateObjective,
    updateAutonomyMode,
    startInvestigation,
    isStreamMaximized,
    isCanvasMaximized,
    runSocraticFraming,
    setIsSocraticModalOpen,
  } = useLabryn();

  const [objectiveInput, setObjectiveInput] = useState(
    activeProject?.objective || 'Investigate primary drivers of churn and evaluate feasible baseline models under 1GB RAM.'
  );

  useEffect(() => {
    if (activeProject?.objective) {
      setObjectiveInput(activeProject.objective);
    }
  }, [activeProject?.objective]);

  const handleObjectiveSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!objectiveInput.trim()) return;
    updateObjective(objectiveInput.trim());
    startInvestigation();
  };

  const handleOpenJarvisFraming = async () => {
    if (objectiveInput.trim()) {
      updateObjective(objectiveInput.trim());
    }
    await runSocraticFraming(objectiveInput.trim());
    setIsSocraticModalOpen(true);
  };

  const isRunning = activeProject?.status === 'analyzing';

  return (
    <div className="h-full w-full flex flex-col bg-[#0c0d10] select-text text-xs overflow-hidden">
      {/* Top Objective Bar & Jarvis Thinking Partner Toolbar */}
      <div className="h-12 px-4 border-b border-[#222532] bg-[#12141a] flex items-center justify-between gap-3 shrink-0 select-none">
        <form onSubmit={handleObjectiveSubmit} className="flex items-center gap-2 flex-1 max-w-3xl">
          <span className="font-semibold text-slate-300 text-xs shrink-0">Objective:</span>
          <input
            type="text"
            value={objectiveInput}
            onChange={(e) => setObjectiveInput(e.target.value)}
            onBlur={() => updateObjective(objectiveInput.trim())}
            placeholder="Formulate your analytical objective or technical question..."
            className="flex-1 bg-[#161821] border border-[#272b38] focus:border-violet-400 rounded px-3 py-1.5 text-slate-200 text-xs outline-hidden placeholder:text-slate-500 font-sans"
          />
        </form>

        <div className="flex items-center gap-2 shrink-0">
          {/* Socratic Framing Button */}
          <button
            type="button"
            onClick={handleOpenJarvisFraming}
            className="px-3 py-1.5 rounded bg-violet-950/70 hover:bg-violet-900/70 border border-violet-700/60 text-violet-200 font-medium text-xs flex items-center gap-1.5 transition-colors shadow-xs"
            title="Socratic Inquiry • What are you trying to discover? What would count as a discovery? Falsification criteria."
          >
            <FlaskConical className="w-3.5 h-3.5 text-violet-400" />
            <span>Jarvis Framing</span>
          </button>

          {/* Autonomy Selector */}
          <select
            value={activeProject?.autonomyMode || 'autonomous'}
            onChange={(e) => updateAutonomyMode(e.target.value as AutonomyMode)}
            className="bg-[#161822] border border-[#272b38] rounded px-2.5 py-1.5 text-[11px] text-slate-300 outline-hidden font-mono"
          >
            <option value="autonomous">Autonomous Loop</option>
            <option value="supervised">Supervised Steerable</option>
            <option value="step-by-step">Step-by-Step Approval</option>
          </select>

          {/* Launch / Running Action */}
          <button
            type="button"
            onClick={startInvestigation}
            disabled={isRunning}
            className="px-4 py-1.5 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 disabled:opacity-50 transition-colors shadow"
          >
            {isRunning ? (
              <>
                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                <span>Investigating...</span>
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5" />
                <span>Launch Investigation</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Dual-Surface Investigation Room */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Pane: Agent Activity & Telemetry Stream */}
        {!isCanvasMaximized && (
          <div
            className={`${
              isStreamMaximized ? 'w-full' : 'w-[45%]'
            } h-full overflow-hidden transition-all`}
          >
            <AgentStream />
          </div>
        )}

        {/* Right Pane: Evidence Canvas & Hypothesis Matrix */}
        {!isStreamMaximized && (
          <div
            className={`${
              isCanvasMaximized ? 'w-full' : 'flex-1'
            } h-full overflow-hidden transition-all`}
          >
            <EvidenceCanvas />
          </div>
        )}
      </div>

      {/* Socratic Framing Thinking Partner Modal */}
      <SocraticFramingModal />
    </div>
  );
}
