'use client';

import React, { useState } from 'react';
import { useLabryn } from '@/lib/store';
import {
  Sparkles,
  X,
  Compass,
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  ArrowRight,
  RefreshCw,
  Lightbulb,
  Cpu,
  Layers,
  FlaskConical,
} from 'lucide-react';
import { SocraticQuestion } from '@/types/labryn';

interface SocraticFramingModalProps {
  isOpen?: boolean;
  onClose?: () => void;
  onLaunchInvestigation?: () => void;
}

export const SocraticFramingModal: React.FC<SocraticFramingModalProps> = ({
  isOpen,
  onClose,
  onLaunchInvestigation,
}) => {
  const {
    activeProject,
    socraticFraming,
    isSocraticModalOpen,
    setIsSocraticModalOpen,
    saveFramingAnswer,
    applyFramingToProject,
    runSocraticFraming,
    startInvestigation,
  } = useLabryn();

  const [loading, setLoading] = useState(false);
  const [customInputs, setCustomInputs] = useState<Record<string, string>>({});

  const showModal = isOpen !== undefined ? isOpen : isSocraticModalOpen;
  const handleClose = () => {
    if (onClose) onClose();
    else setIsSocraticModalOpen(false);
  };

  if (!showModal) return null;

  const handleRefresh = async () => {
    setLoading(true);
    await runSocraticFraming();
    setLoading(false);
  };

  const handleSelectOption = (questionId: string, option: string) => {
    saveFramingAnswer(questionId, option, customInputs[questionId]);
  };

  const handleCustomInputChange = (questionId: string, text: string) => {
    setCustomInputs((prev) => ({ ...prev, [questionId]: text }));
    saveFramingAnswer(questionId, text, text);
  };

  const handleApplyAndLaunch = () => {
    applyFramingToProject();
    handleClose();
    if (onLaunchInvestigation) {
      onLaunchInvestigation();
    } else {
      startInvestigation();
    }
  };

  const questions = socraticFraming?.questions || [];

  return (
    <div className="fixed inset-0 bg-black/80 backdrop-blur-xs flex items-center justify-center z-50 p-4">
      <div className="w-full max-w-3xl max-h-[90vh] bg-[#12141a] border border-[#2b3042] rounded-xl shadow-2xl flex flex-col overflow-hidden animate-fade-in text-slate-200 select-text">
        {/* Modal Header */}
        <div className="p-4 border-b border-[#232737] bg-[#151822] flex items-center justify-between shrink-0">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-violet-950/70 border border-violet-700/60 text-violet-300 font-mono text-[10px] font-semibold tracking-wide uppercase">
                <FlaskConical className="w-3 h-3 text-violet-400" />
                Jarvis Thinking Partner
              </span>
              <span className="text-[11px] text-slate-400 font-mono">
                Socratic Framing Session
              </span>
            </div>
            <h2 className="text-sm font-semibold tracking-tight text-slate-100">
              Human-Directed Autonomous Research • Inquiry Formulation
            </h2>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleRefresh}
              disabled={loading}
              className="p-1.5 rounded hover:bg-[#202534] text-slate-400 hover:text-slate-200 transition-colors disabled:opacity-40"
              title="Regenerate Socratic questions"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              onClick={handleClose}
              className="p-1.5 rounded hover:bg-[#202534] text-slate-400 hover:text-slate-200 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Objective & Strategic Context Banner */}
          <div className="p-3.5 bg-[#171a24] border border-[#282d3e] rounded-lg space-y-2">
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-0.5">
                <div className="text-[10px] font-mono uppercase tracking-wider text-slate-400 font-semibold">
                  Underlying Research Objective:
                </div>
                <div className="text-xs font-medium text-slate-100 italic">
                  &ldquo;{socraticFraming?.objective || activeProject?.objective || 'Investigate primary drivers of variance'}&rdquo;
                </div>
              </div>
            </div>

            {socraticFraming?.recommended_focus && (
              <div className="flex items-start gap-2 pt-2 border-t border-[#232838] text-[11px] text-emerald-300">
                <Lightbulb className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                <p className="leading-relaxed font-sans">{socraticFraming.recommended_focus}</p>
              </div>
            )}
          </div>

          {/* Socratic Questions List */}
          <div className="space-y-4">
            <div className="flex items-center justify-between text-[11px] text-slate-400">
              <span className="font-semibold text-slate-300 uppercase tracking-wider text-[10px]">
                Rigorous Hypothesis Framing Inquiries ({questions.length})
              </span>
              <span className="text-[10px] italic">
                Answers refine the autonomous research harness
              </span>
            </div>

            {questions.map((q, idx) => {
              const isSelected = !!q.user_selected_option;

              return (
                <div
                  key={q.id}
                  className="p-4 bg-[#14161f] border border-[#232737] rounded-lg space-y-3 transition-colors hover:border-[#32384e]"
                >
                  {/* Question Header */}
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="w-5 h-5 rounded bg-[#1e2332] text-slate-300 font-mono text-[10px] flex items-center justify-center shrink-0 font-bold border border-[#2d3448]">
                        {idx + 1}
                      </span>
                      <span className="font-semibold text-slate-100 text-xs">{q.question}</span>
                    </div>
                    <p className="text-[11px] text-slate-400 pl-7 leading-relaxed font-sans">
                      {q.rationale}
                    </p>
                  </div>

                  {/* Suggested Options Chips */}
                  <div className="pl-7 space-y-2">
                    <div className="flex flex-wrap gap-1.5">
                      {q.suggested_options.map((opt) => {
                        const active = q.user_selected_option === opt;
                        return (
                          <button
                            type="button"
                            key={opt}
                            onClick={() => handleSelectOption(q.id, opt)}
                            className={`px-2.5 py-1 rounded text-[11px] font-sans transition-all text-left flex items-center gap-1.5 border ${
                              active
                                ? 'bg-violet-950/80 border-violet-500 text-violet-200 font-medium shadow-xs'
                                : 'bg-[#181b26] border-[#292f42] text-slate-300 hover:text-slate-100 hover:border-slate-500'
                            }`}
                          >
                            {active && <CheckCircle2 className="w-3 h-3 text-violet-400 shrink-0" />}
                            <span>{opt}</span>
                          </button>
                        );
                      })}
                    </div>

                    {/* Custom Write-In Input */}
                    <div className="pt-1">
                      <input
                        type="text"
                        value={customInputs[q.id] || (q.user_notes || '')}
                        onChange={(e) => handleCustomInputChange(q.id, e.target.value)}
                        placeholder="Or customize with your own scientific intuition or constraints..."
                        className="w-full bg-[#181b26] border border-[#262c3e] focus:border-violet-400 rounded px-2.5 py-1 text-slate-200 text-[11px] outline-hidden placeholder:text-slate-600 font-sans"
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Modal Footer Actions */}
        <div className="p-3.5 border-t border-[#232737] bg-[#151822] flex items-center justify-between shrink-0 text-xs">
          <div className="flex items-center gap-1.5 text-[10px] text-slate-500 font-mono">
            <Cpu className="w-3 h-3 text-slate-500" />
            <span>Preserves Scientist Judgment • Executes Tireless Investigation</span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleClose}
              className="px-3 py-1.5 rounded hover:bg-[#1f2432] text-slate-400 hover:text-slate-200 transition-colors"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={applyFramingToProject}
              className="px-3.5 py-1.5 rounded bg-[#202535] hover:bg-[#2b3145] border border-[#333a50] text-slate-200 font-medium flex items-center gap-1.5 transition-colors"
            >
              <span>Save to Research Session</span>
            </button>
            <button
              type="button"
              onClick={handleApplyAndLaunch}
              className="px-4 py-1.5 rounded bg-violet-600 hover:bg-violet-500 text-white font-medium flex items-center gap-1.5 transition-colors shadow-md"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Launch Research Engine</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
