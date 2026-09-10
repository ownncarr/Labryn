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
    framingSaveState,
    framingStatus,
  } = useLabryn();

  const [customInputs, setCustomInputs] = useState<Record<string, string>>({});
  // The store owns this now. Local `loading` only knew about a refresh started
  // from THIS button, so the request the workspace fires when it opens the
  // modal was invisible here and the failure of one was unrepresentable.
  const loading = framingStatus?.state === 'loading';

  const showModal = isOpen !== undefined ? isOpen : isSocraticModalOpen;
  const handleClose = () => {
    if (onClose) onClose();
    else setIsSocraticModalOpen(false);
  };

  if (!showModal) return null;

  const handleRefresh = () => void runSocraticFraming();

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
      // Pass the objective explicitly: `applyFramingToProject` has just queued
      // it into state that React has not committed, so the store would still
      // read the previous one.
      startInvestigation(socraticFraming?.objective);
    }
  };

  const questions = socraticFraming?.questions || [];

  return (
    <div className="fixed inset-0 scrim flex items-center justify-center z-50 p-4">
      <div className="w-full max-w-3xl max-h-[90vh] bg-[var(--surface-1)] border border-[var(--line)] rounded-[var(--radius-xl)] shadow-[var(--shadow-float)] flex flex-col overflow-hidden animate-fade-in text-[var(--text-secondary)] select-text">
        {/* Modal Header */}
        <div className="pane-header p-4 flex items-center justify-between shrink-0">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              {/* The badge here read "JARVIS THINKING PARTNER" — a different
                  product's name, on the demo path. */}
              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-[var(--surface-3)] border border-[var(--line)] text-[var(--text-secondary)] font-mono text-[10px] font-semibold tracking-wide uppercase">
                <FlaskConical className="w-3 h-3 text-[var(--text-muted)]" />
                Framing
              </span>
              <span className="text-[11px] text-[var(--text-muted)] font-mono">
                {activeProject?.name || 'This workspace'}
              </span>
            </div>
            <h2 className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
              Frame the question before you spend a run on it
            </h2>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={handleRefresh}
              disabled={loading}
              className="p-1.5 rounded hover:bg-[rgba(255,255,255,0.06)] text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors disabled:opacity-40"
              title="Regenerate Socratic questions"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            </button>
            <button
              onClick={handleClose}
              className="p-1.5 rounded hover:bg-[rgba(255,255,255,0.06)] text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Objective & Strategic Context Banner */}
          <div className="p-3.5 bg-[var(--surface-2)] border border-[var(--line-faint)] rounded-lg space-y-2">
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-0.5">
                <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-muted)] font-semibold">
                  Underlying Research Objective:
                </div>
                {/* The fallback here was 'Investigate primary drivers of
                    variance', rendered in QUOTATION MARKS under "Underlying
                    Research Objective" — a sentence the user never wrote,
                    typeset as though they had. Quotes go around a quote only. */}
                {socraticFraming?.objective || activeProject?.objective ? (
                  <div className="text-xs font-medium text-[var(--text-primary)] italic">
                    &ldquo;{socraticFraming?.objective || activeProject?.objective}&rdquo;
                  </div>
                ) : (
                  <div className="text-xs font-medium text-[var(--text-muted)]">
                    Not set yet — the questions are generated from it.
                  </div>
                )}
              </div>
            </div>

            {socraticFraming?.recommended_focus && (
              <div className="flex items-start gap-2 pt-2 border-t border-[var(--line-faint)] text-[11px] text-[var(--text-secondary)]">
                <Lightbulb className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0 mt-0.5" />
                <p className="leading-relaxed font-sans">{socraticFraming.recommended_focus}</p>
              </div>
            )}
          </div>

          {/* Socratic Questions List */}
          <div className="space-y-4">
            <div className="flex items-center justify-between text-[11px] text-[var(--text-muted)]">
              <span className="font-semibold text-[var(--text-secondary)] uppercase tracking-wider text-[10px]">
                Framing questions ({questions.length})
              </span>
              {/* This line used to be a claim with nothing behind it:
                  `saveFramingAnswer` was `setState` only, so the most explicit
                  capture of the user's thinking died on reload. It is persisted
                  now, and this says which of the three states it is in —
                  never a silent failure. */}
              {framingSaveState?.state === 'error' ? (
                <span
                  className="flex items-center gap-1 text-[10px]"
                  style={{ color: 'var(--caution)' }}
                >
                  <AlertTriangle className="w-3 h-3" />
                  Not saved — {framingSaveState.message}
                </span>
              ) : framingSaveState?.state === 'saving' ? (
                <span className="flex items-center gap-1 text-[10px] text-[var(--text-muted)]">
                  <RefreshCw className="w-3 h-3 animate-spin" />
                  Saving your answers…
                </span>
              ) : framingSaveState?.state === 'saved' ? (
                <span className="flex items-center gap-1 text-[10px] text-[var(--text-muted)]">
                  <CheckCircle2 className="w-3 h-3" />
                  Saved to this workspace
                </span>
              ) : (
                /* This said "Your answers are kept with this workspace" while
                   the save endpoint answers 405 — a claim sitting directly
                   above its own contradiction. Revert this line the day
                   POST /api/projects/{id}/socratic/{kind} exists. */
                <span className="text-[10px] italic">
                  Answers stay on screen for this session
                </span>
              )}
            </div>

            {/* THREE reasons there are no questions, and a spinner can only
                honestly mean one of them.

                This rendered "Working out the questions…" with a spinner for
                ANY empty list, on the reasoning that a failure could not
                produce one — the store invented four questions instead. Both
                halves of that were wrong: the fabrication is gone, and the
                saved-framing endpoint answers 200 with a Python repr string
                whose `.questions` reads as `[]`, so the modal sat there
                asserting that work was in progress with nothing running. */}
            {questions.length === 0 &&
              (framingStatus?.state === 'error' ? (
                <div className="empty-state">
                  <AlertTriangle className="w-4 h-4" style={{ color: 'var(--caution)' }} />
                  <span className="empty-state-title">No questions — the harness did not answer</span>
                  <p className="empty-state-body">
                    {framingStatus.message}
                    <br />
                    Nothing has been generated, and nothing is running. Retry with the
                    refresh button above.
                  </p>
                </div>
              ) : loading ? (
                <div className="empty-state">
                  <RefreshCw className="w-4 h-4 animate-spin text-[var(--text-faint)]" />
                  <span className="empty-state-title">Working out the questions…</span>
                  <p className="empty-state-body">
                    Reading your objective and the dataset profile to ask about this
                    investigation rather than research in general.
                  </p>
                </div>
              ) : (
                <div className="empty-state">
                  <HelpCircle className="w-4 h-4 text-[var(--text-faint)]" />
                  <span className="empty-state-title">No framing questions yet</span>
                  <p className="empty-state-body">
                    None have been generated for this workspace. Use the refresh button
                    above to ask the harness for a set.
                  </p>
                </div>
              ))}

            {questions.map((q, idx) => {
              const isSelected = !!q.user_selected_option;

              return (
                <div
                  key={q.id}
                  className="p-4 bg-[var(--surface-1)] border border-[var(--line-faint)] rounded-lg space-y-3 transition-colors hover:border-[var(--line)]"
                >
                  {/* Question Header */}
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="w-5 h-5 rounded bg-[var(--surface-3)] text-[var(--text-secondary)] font-mono text-[10px] flex items-center justify-center shrink-0 font-bold border border-[var(--line)]">
                        {idx + 1}
                      </span>
                      <span className="font-semibold text-[var(--text-primary)] text-xs">{q.question}</span>
                    </div>
                    <p className="text-[11px] text-[var(--text-muted)] pl-7 leading-relaxed font-sans">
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
                                ? 'bg-[rgba(255,255,255,0.12)] border-[var(--line-strong)] text-[var(--text-primary)] font-medium shadow-xs'
                                : 'bg-[var(--surface-2)] border-[var(--line-faint)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-[var(--line)]'
                            }`}
                          >
                            {active && <CheckCircle2 className="w-3 h-3 text-[var(--text-primary)] shrink-0" />}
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
                        className="w-full bg-[var(--bg-sunken)] border border-[var(--line-faint)] focus:border-[var(--line-strong)] rounded px-2.5 py-1 text-[var(--text-secondary)] text-[11px] outline-hidden placeholder:text-[var(--text-faint)] font-sans"
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Modal Footer Actions */}
        <div className="pane-header p-3.5 border-b-0 border-t border-t-[var(--line-faint)] flex items-center justify-between shrink-0 text-xs">
          <div className="flex items-center gap-1.5 text-[10px] text-[var(--text-faint)] font-mono">
            <Cpu className="w-3 h-3 text-[var(--text-faint)]" />
            <span>You frame the question. Labrynn runs it.</span>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleClose}
              className="px-3 py-1.5 rounded hover:bg-[rgba(255,255,255,0.06)] text-[var(--text-muted)] hover:text-[var(--text-secondary)] transition-colors"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={applyFramingToProject}
              className="px-3.5 py-1.5 rounded raised text-[var(--text-secondary)] font-medium flex items-center gap-1.5 transition-colors"
            >
              <span>Keep these answers</span>
            </button>
            <button
              type="button"
              onClick={handleApplyAndLaunch}
              className="px-4 py-1.5 btn-primary rounded flex items-center gap-1.5 transition-colors shadow-md"
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Start the investigation</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
