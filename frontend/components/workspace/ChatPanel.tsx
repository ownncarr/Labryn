'use client';

import React, { useEffect, useRef, useState } from 'react';
import { ArrowUp, Loader2, User, Check, X as XIcon } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import type { InvestigationStep } from '@/types/labryn';

type ChatEntry =
  | { kind: 'user'; id: string; text: string; at: string }
  | { kind: 'agent'; id: string; step: InvestigationStep };

/** Steps that read as conversation rather than machinery. Raw execution and
 *  observation frames belong in the activity panel, not the transcript. */
const CONVERSATIONAL: InvestigationStep['type'][] = ['HYPOTHESIS', 'FINDING', 'PROFILE'];

export const ChatPanel: React.FC = () => {
  const { activeProject, submitCustomPrompt, executeNextAction } = useLabryn();
  const [input, setInput] = useState('');
  const [sent, setSent] = useState<ChatEntry[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const running = activeProject?.status === 'analyzing';
  const steps = activeProject?.steps ?? [];

  // Interleave what the user asked with what the agent reported.
  const transcript: ChatEntry[] = [
    ...sent,
    ...steps
      .filter((s) => CONVERSATIONAL.includes(s.type))
      .map((s) => ({ kind: 'agent' as const, id: s.id, step: s })),
  ];

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [transcript.length, running]);

  const send = () => {
    const text = input.trim();
    if (!text || running) return;
    setSent((prev) => [
      ...prev,
      { kind: 'user', id: `u-${Date.now()}`, text, at: new Date().toTimeString().slice(0, 5) },
    ]);
    setInput('');
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
    submitCustomPrompt(text);
  };

  const objective = activeProject?.objective;

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex h-11 shrink-0 items-center gap-2 px-4">
        <span className="text-[12px] font-medium text-[var(--text-secondary)]">Conversation</span>
        {running && (
          <span className="flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
            <Loader2 className="h-3 w-3 animate-spin" />
            working
          </span>
        )}
      </div>

      <div ref={scrollRef} className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-5">
        {objective && (
          <div className="flex justify-end">
            <div className="bubble-user max-w-[85%] px-3.5 py-2.5 text-[13.5px] leading-relaxed text-[var(--text-primary)]">
              {objective}
            </div>
          </div>
        )}

        {transcript.length === 0 && !objective && (
          <p className="pt-8 text-center text-[13px] text-[var(--text-muted)]">
            Ask a question to begin. Labrynn will profile your data and test it.
          </p>
        )}

        {transcript.map((entry) =>
          entry.kind === 'user' ? (
            <div key={entry.id} className="flex justify-end">
              <div className="bubble-user max-w-[85%] px-3.5 py-2.5 text-[13.5px] leading-relaxed text-[var(--text-primary)]">
                {entry.text}
              </div>
            </div>
          ) : (
            <AgentMessage key={entry.id} step={entry.step} />
          )
        )}

        {/* Next directions the agent derived from the evidence. */}
        {(activeProject?.nextActionOptions?.length ?? 0) > 0 && (
          <div className="space-y-1.5 pt-1">
            <div className="text-[11px] font-medium uppercase tracking-[0.07em] text-[var(--text-muted)]">
              Suggested next
            </div>
            {activeProject!.nextActionOptions.map((a) => (
              <button
                key={a.id}
                onClick={() => executeNextAction(a.id)}
                disabled={running}
                className="raised w-full rounded-xl px-3.5 py-2.5 text-left disabled:opacity-40"
              >
                <div className="text-[13px] text-[var(--text-primary)]">{a.title}</div>
                <div className="mt-0.5 line-clamp-2 text-[12px] leading-snug text-[var(--text-muted)]">
                  {a.rationale}
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="shrink-0 border-t border-[var(--line-faint)] p-3">
        <div className="composer-raised">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              const el = e.currentTarget;
              el.style.height = 'auto';
              el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            rows={1}
            placeholder={running ? 'Investigation running…' : 'Ask a follow-up…'}
            className="max-h-40 w-full resize-none bg-transparent px-3.5 py-3 text-[13.5px] leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
          <div className="flex items-center justify-end px-2.5 pb-2.5">
            <button
              onClick={send}
              disabled={!input.trim() || running}
              aria-label="Send"
              className={`flex h-7 w-7 items-center justify-center rounded-lg transition-colors ${
                input.trim() && !running
                  ? 'btn-primary'
                  : 'cursor-not-allowed bg-[var(--surface-4)] text-[var(--text-faint)]'
              }`}
            >
              <ArrowUp className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

const AgentMessage: React.FC<{ step: InvestigationStep }> = ({ step }) => {
  // A finding carries a verdict; surface it rather than making every result
  // look like a confirmation.
  const isFinding = step.type === 'FINDING';
  const notSupported = /not supported|inconclusive/i.test(step.title);

  return (
    <div className="flex gap-2.5">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/logo.png" alt="" className="mt-0.5 h-5 w-5 shrink-0 opacity-80" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-[13px] font-medium text-[var(--text-primary)]">{step.title}</span>
          {isFinding && (
            <span
              className={`flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
                notSupported
                  ? 'bg-slate-800/70 text-[var(--text-secondary)]'
                  : 'bg-emerald-950/50 text-emerald-300/90'
              }`}
            >
              {notSupported ? <XIcon className="h-2.5 w-2.5" /> : <Check className="h-2.5 w-2.5" />}
              {notSupported ? 'not supported' : 'supported'}
            </span>
          )}
        </div>
        <p className="mt-1 text-[13px] leading-relaxed text-[var(--text-secondary)]">{step.description}</p>
      </div>
    </div>
  );
};
