'use client';

import React, { useEffect, useState } from 'react';
import { PlugZap } from 'lucide-react';

import { Mark } from '@/components/workspace/Mark';
import { mood } from '@/lib/mood';
import { useLabryn } from '@/lib/store';

/**
 * The agent, and nothing else.
 *
 * The mark's state IS the panel: `lib/mood.ts` picks it from what the harness
 * reported, `Mark` draws it, and no sentence sits under it — the user's own
 * direction, after a draft with a caption and a step list read as a status
 * readout rather than a presence. Everything the words said has to be legible
 * from the mark itself, which is the bar the emotes are designed to.
 *
 * What ran is not lost: the step list lives in the Report tab (every step
 * with its tool, duration and whether it came back), and the conversation's
 * header carries the live count and the clock while a run is in flight. The
 * one thing still written here is a dropped connection — not a phase, the
 * mark can only show it as trouble, and it asks the reader to do something.
 */
export const AgentActivity: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => {
  const {
    activeProject,
    activePlan = null,
    streamStatus = { state: 'idle' as const },
    messagesLoading = false,
    thinking = null,
    pendingClarify = null,
    lastFrameAt = null,
    runStartedAt = null,
    runPhase = null,
  } = useLabryn();

  const steps = activeProject?.steps ?? [];
  const running = activeProject?.status === 'analyzing';
  const current = steps[steps.length - 1];
  const troubled = streamStatus.state === 'reconnecting' || streamStatus.state === 'lost';

  // A one-second tick only while a run is in flight — the clock is the only
  // input that changes without a frame. At rest nothing ticks.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);
  const sinceFrame = running
    ? lastFrameAt
      ? (now - lastFrameAt) / 1000
      : runStartedAt
        ? (now - runStartedAt) / 1000
        : null
    : null;

  const m = mood({
    running,
    stepType: running ? (current?.type ?? null) : null,
    stepTitle: current?.title ?? null,
    stepCount: steps.length,
    plannedSteps: activePlan?.steps?.length ?? 0,
    turnInFlight: messagesLoading,
    understood: !!thinking,
    streamState: streamStatus.state,
    lastOutcome: activeProject?.lastOutcome?.runStatus ?? null,
    pendingQuestion: !!pendingClarify,
    sinceFrameSec: sinceFrame,
    phase: runPhase,
  });

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-2">
        {tabs}
        {troubled ? (
          <span
            className="ml-auto flex min-w-0 shrink items-center gap-1 t-2xs"
            style={{ color: 'var(--caution)' }}
          >
            <PlugZap className="h-3 w-3 shrink-0" />
            <span className="truncate">
              {streamStatus.state === 'reconnecting'
                ? `retry ${streamStatus.attempt}/${streamStatus.max}`
                : 'not receiving'}
            </span>
          </span>
        ) : running ? (
          <span className="ml-auto flex shrink-0 items-center" title="A run is in flight.">
            <span className="state-dot state-dot-projected" aria-hidden />
          </span>
        ) : null}
      </div>

      {/* The mark, centred, with the facts in its `aria-label` and nowhere
          else. The caption and the detail are carried on `title` so a pointer
          can still ask what the state means without the panel printing it. */}
      <div
        className="flex min-h-0 flex-1 items-center justify-center p-3"
        title={m.detail ? `${m.caption} — ${m.detail}` : m.caption}
      >
        <Mark emote={m.emote} label={m.detail ? `${m.caption} — ${m.detail}` : m.caption} />
      </div>

      {troubled && (
        <div className="shrink-0 border-t border-[var(--line-faint)] px-3 py-2">
          <div className="t-sm" style={{ color: 'var(--caution)' }}>
            {streamStatus.state === 'reconnecting'
              ? `Lost the connection — retrying (${streamStatus.attempt}/${streamStatus.max})`
              : streamStatus.state === 'lost' && streamStatus.headline
                ? 'That run is no longer on the server — ask again to start over.'
                : 'Not receiving anything from this run.'}
          </div>
        </div>
      )}
    </div>
  );
};
