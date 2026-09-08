'use client';

import React, { useEffect, useRef } from 'react';
import { Cpu, Timer, Loader2, Terminal } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import type { InvestigationStep } from '@/types/labryn';

const STEP_LABEL: Record<InvestigationStep['type'], string> = {
  PROFILE: 'Profiling',
  HYPOTHESIS: 'Hypothesising',
  EXECUTION: 'Writing analysis',
  OBSERVATION: 'Executing',
  FINDING: 'Concluding',
};

export const AgentActivity: React.FC = () => {
  const { activeProject } = useLabryn();
  const scrollRef = useRef<HTMLDivElement>(null);

  const steps = activeProject?.steps ?? [];
  const running = activeProject?.status === 'analyzing';
  const current = steps[steps.length - 1];

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [steps.length]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Brand + current activity */}
      <div className="pane-header flex shrink-0 items-center gap-3 px-4 py-3">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/logo.png" alt="Labrynn" className="h-8 w-auto shrink-0" />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-[13px] font-semibold tracking-tight text-[var(--text-primary)]">Labrynn</span>
            {running && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-secondary)]" />}
          </div>
          <div className="truncate text-[12px] text-[var(--text-secondary)]">
            {running && current
              ? `${STEP_LABEL[current.type]} — ${current.title}`
              : steps.length > 0
                ? `Idle — ${steps.length} step${steps.length === 1 ? '' : 's'} this session`
                : 'Idle — no investigation running'}
          </div>
        </div>
      </div>

      {/* Build log */}
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {steps.length === 0 ? (
          <p className="pt-10 text-center text-[12.5px] text-[var(--text-muted)]">
            Agent activity will appear here as it profiles, hypothesises and runs code.
          </p>
        ) : (
          <ol className="space-y-2.5">
            {steps.map((s, i) => (
              <li key={s.id} className="flex gap-3">
                <div className="flex flex-col items-center">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-600" />
                  {i < steps.length - 1 && <span className="mt-1 w-px flex-1 bg-[#212530]" />}
                </div>
                <div className="min-w-0 flex-1 pb-1">
                  <div className="flex items-baseline gap-2">
                    <span className="font-mono text-[10px] uppercase tracking-wide text-[var(--text-muted)]">
                      {STEP_LABEL[s.type]}
                    </span>
                    <span className="font-mono text-[10px] text-[var(--text-faint)]">{s.timestamp}</span>
                  </div>
                  <div className="mt-0.5 truncate text-[12.5px] text-[var(--text-primary)]">{s.title}</div>

                  {s.codeSnippet && (
                    <details className="mt-1.5 group">
                      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-[11px] text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
                        <Terminal className="h-3 w-3" />
                        View generated code
                      </summary>
                      <pre className="inset-well mt-1.5 max-h-52 overflow-auto p-2.5 font-mono text-[10.5px] leading-relaxed text-[var(--text-secondary)]">
                        {s.codeSnippet}
                      </pre>
                    </details>
                  )}

                  {s.stdout && (
                    <details className="mt-1.5">
                      <summary className="cursor-pointer list-none text-[11px] text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
                        View output
                      </summary>
                      <pre className="inset-well mt-1.5 max-h-52 overflow-auto p-2.5 font-mono text-[10.5px] leading-relaxed text-[var(--text-secondary)]">
                        {s.stdout}
                      </pre>
                    </details>
                  )}

                  {/* Only render telemetry the backend actually measured. */}
                  {(s.durationSec != null || s.peakRamMb != null) && (
                    <div className="mt-1.5 flex items-center gap-3 font-mono text-[10px] text-[var(--text-faint)]">
                      {s.durationSec != null && (
                        <span className="flex items-center gap-1">
                          <Timer className="h-3 w-3" />
                          {s.durationSec.toFixed(2)}s
                        </span>
                      )}
                      {s.peakRamMb != null && (
                        <span className="flex items-center gap-1">
                          <Cpu className="h-3 w-3" />
                          {s.peakRamMb.toFixed(1)} MB
                        </span>
                      )}
                    </div>
                  )}
                </div>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
};
