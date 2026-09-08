'use client';

import React, { useState, useRef, useEffect } from 'react';
import { useLabryn } from '@/lib/store';
import {
  Terminal,
  Maximize2,
  Minimize2,
  ChevronDown,
  ChevronRight,
  Code2,
  Sparkles,
  Send,
  CheckCircle2,
  HelpCircle,
  BarChart2,
  Cpu,
  ArrowRight,
  Layers,
  FlaskConical,
  Scale,
} from 'lucide-react';
import { DynamicActionOption, InvestigationStep, StepType } from '@/types/labryn';
import { SocraticFramingModal } from '@/components/socratic/SocraticFramingModal';

export const AgentStream: React.FC = () => {
  const {
    activeProject,
    isStreamMaximized,
    toggleStreamMaximize,
    executeNextAction,
    submitCustomPrompt,
    setIsSocraticModalOpen,
    runSocraticFraming,
    runHypothesisChallenge,
    setActiveCanvasTab,
  } = useLabryn();

  const [inputPrompt, setInputPrompt] = useState('');
  const [expandedSteps, setExpandedSteps] = useState<Record<string, boolean>>({});
  const scrollRef = useRef<HTMLDivElement>(null);

  // Auto-scroll when new steps arrive
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [activeProject?.steps]);

  // Default expand executions
  useEffect(() => {
    if (activeProject?.steps) {
      const initialExpanded: Record<string, boolean> = {};
      activeProject.steps.forEach((s) => {
        if (s.type === 'EXECUTION' || s.type === 'FINDING') {
          initialExpanded[s.id] = true;
        }
      });
      setExpandedSteps(initialExpanded);
    }
  }, [activeProject?.steps.length]);

  const toggleStep = (id: string) => {
    setExpandedSteps((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const handleSend = (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputPrompt.trim()) return;
    submitCustomPrompt(inputPrompt.trim());
    setInputPrompt('');
  };

  const getStepBadge = (type: StepType) => {
    switch (type) {
      case 'PROFILE':
        return (
          <span className="px-1.5 py-0.5 rounded bg-indigo-950/70 border border-indigo-800/60 text-indigo-300 font-mono text-[10px] flex items-center gap-1">
            <Layers className="w-2.5 h-2.5" />
            <span>PROFILE</span>
          </span>
        );
      case 'HYPOTHESIS':
        return (
          <span className="px-1.5 py-0.5 rounded bg-amber-950/70 border border-amber-800/60 text-amber-300 font-mono text-[10px] flex items-center gap-1">
            <HelpCircle className="w-2.5 h-2.5" />
            <span>HYPOTHESIS</span>
          </span>
        );
      case 'EXECUTION':
        return (
          <span className="px-1.5 py-0.5 rounded bg-slate-800/90 border border-slate-700/60 text-slate-300 font-mono text-[10px] flex items-center gap-1">
            <Code2 className="w-2.5 h-2.5" />
            <span>SANDBOX</span>
          </span>
        );
      case 'FINDING':
        return (
          <span className="px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-800/60 text-emerald-300 font-mono text-[10px] flex items-center gap-1">
            <CheckCircle2 className="w-2.5 h-2.5" />
            <span>FINDING</span>
          </span>
        );
      case 'OBSERVATION':
      default:
        return (
          <span className="px-1.5 py-0.5 rounded bg-sky-950/70 border border-sky-800/60 text-sky-300 font-mono text-[10px] flex items-center gap-1">
            <BarChart2 className="w-2.5 h-2.5" />
            <span>OBSERVE</span>
          </span>
        );
    }
  };

  return (
    <div className="h-full flex flex-col bg-[#0f1115] border-r border-[#222532] overflow-hidden select-text text-xs">
      {/* Stream Pane Header */}
      <div className="h-9 px-3 border-b border-[#222532] bg-[#12141a] flex items-center justify-between shrink-0 select-none">
        <div className="flex items-center gap-2">
          <Terminal className="w-3.5 h-3.5 text-slate-400" />
          <span className="font-semibold text-slate-200 tracking-tight text-xs">
            Agent Activity Stream
          </span>
          <span className="text-[10px] px-1.5 py-0.2 rounded bg-[#1c202a] text-slate-400 font-mono">
            {activeProject?.steps.length || 0} steps
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            onClick={async () => {
              await runSocraticFraming();
              setIsSocraticModalOpen(true);
            }}
            className="px-2 py-0.5 rounded bg-violet-950/70 hover:bg-violet-900/70 border border-violet-700/60 text-violet-300 font-mono text-[10px] flex items-center gap-1 transition-colors"
            title="Open Jarvis Socratic Thinking Partner"
          >
            <FlaskConical className="w-3 h-3 text-violet-400" />
            <span>Jarvis Framing</span>
          </button>
          <button
            onClick={toggleStreamMaximize}
            className="p-1 text-slate-400 hover:text-slate-200 hover:bg-[#1a1d27] rounded transition-colors"
            title={isStreamMaximized ? 'Restore View' : 'Maximize Stream'}
          >
            {isStreamMaximized ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>
        </div>
      </div>

      {/* Steps List */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto p-3 space-y-3">
        {activeProject?.steps.map((step) => {
          const isExpanded = !!expandedSteps[step.id];
          return (
            <div
              key={step.id}
              className="p-3 bg-[#13151b] border border-[#232634] hover:border-[#2f3344] rounded-lg transition-colors space-y-2 animate-fade-in"
            >
              {/* Step Header */}
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2">
                  {getStepBadge(step.type)}
                  <span className="font-medium text-slate-200 text-xs">{step.title}</span>
                </div>
                <span className="text-[10px] font-mono text-slate-500 shrink-0">{step.timestamp}</span>
              </div>

              {/* Step Description */}
              <p className="text-[11px] text-slate-300 leading-relaxed font-sans">{step.description}</p>

              {/* If step is hypothesis, offer immediate Jarvis Challenge */}
              {step.type === 'HYPOTHESIS' && (
                <div className="pt-1.5 pb-0.5 flex items-center justify-between border-t border-[#1e222d]">
                  <span className="text-[10px] text-slate-400 italic">
                    Uncover confounders &amp; competing mechanisms
                  </span>
                  <button
                    onClick={async () => {
                      await runHypothesisChallenge(step.title);
                      setActiveCanvasTab('hypotheses');
                    }}
                    className="px-2 py-0.5 rounded bg-[#1c1f2d] hover:bg-violet-950/80 border border-[#2b3145] hover:border-violet-700 text-slate-300 hover:text-violet-200 text-[10px] font-mono flex items-center gap-1 transition-all"
                  >
                    <Scale className="w-3 h-3 text-violet-400" />
                    <span>Challenge with Jarvis</span>
                  </button>
                </div>
              )}

              {/* Collapsible Sandbox Code & Stdout */}
              {step.codeSnippet && (
                <div className="border border-[#222532] rounded overflow-hidden mt-1.5 bg-[#0b0c0f]">
                  <button
                    onClick={() => toggleStep(step.id)}
                    className="w-full px-2.5 py-1 bg-[#101217] flex items-center justify-between text-[10px] font-mono text-slate-400 hover:text-slate-200 select-none"
                  >
                    <div className="flex items-center gap-1.5">
                      {isExpanded ? <ChevronDown className="w-3 h-3" /> : <ChevronRight className="w-3 h-3" />}
                      <span>sandbox_execution.py</span>
                    </div>
                    {step.durationSec && <span>{step.durationSec}s</span>}
                  </button>

                  {isExpanded && (
                    <div className="p-2.5 font-mono text-[11px] space-y-2 overflow-x-auto">
                      <pre className="text-slate-300 whitespace-pre-wrap leading-tight">
                        {step.codeSnippet}
                      </pre>
                      {step.stdout && (
                        <div className="pt-2 border-t border-[#1e212b] text-[10px] text-slate-400 leading-tight">
                          <span className="text-slate-500 block mb-0.5"># stdout</span>
                          <pre className="text-emerald-400/90 whitespace-pre-wrap">{step.stdout}</pre>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Step Telemetry Footprint */}
              <div className="flex items-center gap-3 pt-1 border-t border-[#1c1f2b] text-[10px] font-mono text-slate-500">
                {step.peakRamMb && (
                  <span className="flex items-center gap-1">
                    <Cpu className="w-2.5 h-2.5" />
                    <span>Peak RSS: {step.peakRamMb} MB</span>
                  </span>
                )}
                {step.durationSec && <span>Duration: {step.durationSec}s</span>}
              </div>
            </div>
          );
        })}

        {/* Dynamic Analysis-Based Options Bar */}
        {activeProject?.nextActionOptions && activeProject.nextActionOptions.length > 0 && (
          <div className="p-3 bg-[#12141a] border border-[#2b3042] rounded-lg space-y-2.5 animate-fade-in mt-3">
            <div className="flex items-center gap-1.5 text-slate-300 font-medium text-[11px]">
              <Sparkles className="w-3.5 h-3.5 text-amber-400" />
              <span>Evidence-Driven Next Pathways:</span>
            </div>

            <div className="space-y-1.5">
              {activeProject.nextActionOptions.map((opt) => (
                <div
                  key={opt.id}
                  className="p-2 bg-[#171922] hover:bg-[#1e212d] border border-[#262938] hover:border-[#3a4055] rounded flex items-center justify-between gap-3 transition-colors cursor-pointer group"
                  onClick={() => executeNextAction(opt.id)}
                >
                  <div className="space-y-0.5 min-w-0">
                    <div className="font-medium text-slate-200 text-xs truncate group-hover:text-white">
                      {opt.title}
                    </div>
                    <p className="text-[10px] text-slate-400 line-clamp-1">{opt.rationale}</p>
                    <div className="text-[9px] font-mono text-slate-500">
                      Est. {opt.estimatedRamMb} MB RAM • ~{opt.estimatedTimeSec}s
                    </div>
                  </div>

                  <button
                    className="px-2.5 py-1 rounded bg-[#252936] group-hover:bg-slate-200 text-slate-300 group-hover:text-slate-900 font-medium text-[10px] flex items-center gap-1 shrink-0 transition-colors"
                  >
                    <span>Execute</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Steerability Input Bar */}
      <form onSubmit={handleSend} className="p-2 border-t border-[#222532] bg-[#121419] flex items-center gap-2 shrink-0">
        <input
          type="text"
          value={inputPrompt}
          onChange={(e) => setInputPrompt(e.target.value)}
          placeholder="Steer agent or formulate next hypothesis..."
          className="flex-1 bg-[#161821] border border-[#272b3a] focus:border-slate-400 rounded px-2.5 py-1.5 text-slate-200 text-xs outline-hidden placeholder:text-slate-500 font-sans"
        />
        <button
          type="submit"
          disabled={!inputPrompt.trim()}
          className="p-1.5 rounded bg-slate-300 hover:bg-white text-slate-900 disabled:opacity-40 transition-colors"
          title="Send Instruction"
        >
          <Send className="w-3.5 h-3.5" />
        </button>
      </form>

      {/* Socratic Framing Thinking Partner Modal */}
      <SocraticFramingModal />
    </div>
  );
};
