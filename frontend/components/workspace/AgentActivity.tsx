'use client';

import React, { useEffect, useState } from 'react';
import { PlugZap } from 'lucide-react';

import { Mark } from '@/components/workspace/Mark';
import { mood } from '@/lib/mood';
import { useLabryn } from '@/lib/store';
import type { DeliveryTasksResult } from '@/lib/api';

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
    trainingProgress = null,
    messages = [],
  } = useLabryn();

  const steps = activeProject?.steps ?? [];
  const running = activeProject?.status === 'analyzing';
  const current = steps[steps.length - 1];
  const troubled = streamStatus.state === 'reconnecting' || streamStatus.state === 'lost';
  const [delivery, setDelivery] = useState<{
    projectId: string;
    result: DeliveryTasksResult;
  } | null>(null);
  const [deliveryError, setDeliveryError] = useState(false);
  useEffect(() => {
    const projectId = activeProject?.id;
    if (!projectId) {
      setDelivery(null);
      setDeliveryError(false);
      return;
    }
    setDeliveryError(false);
    let cancelled = false;
    import('@/lib/api').then(({ fetchDeliveryTasksAPI }) => fetchDeliveryTasksAPI(projectId))
      .then((result) => {
        if (!cancelled) {
          setDelivery({ projectId, result });
          setDeliveryError(false);
        }
      })
      .catch(() => {
        if (!cancelled) setDeliveryError(true);
      });
    return () => { cancelled = true; };
  }, [activeProject?.id, activeProject?.status, messages.length, steps.length]);
  const visibleDelivery = delivery && delivery.projectId === activeProject?.id
    ? delivery.result : null;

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

      <div className="min-h-0 flex-1 overflow-y-auto">
        {!!activeProject && (visibleDelivery?.tasks.length || deliveryError) && (
          <section className="border-b border-[var(--line-faint)] px-4 py-3" aria-label="Delivery tasks">
            <p className="t-2xs uppercase tracking-wide text-[var(--text-faint)]">
              Delivery · {deliveryError ? 'unavailable' : `${visibleDelivery?.open.length ?? 0} open · ${visibleDelivery?.delivered.length ?? 0} verified`}
            </p>
            {!deliveryError && (
              <ul className="mt-2 space-y-2">
                {visibleDelivery?.open.map((task) => (
                  <li key={task.id} className="min-w-0 break-words t-xs text-[var(--text-muted)]" title={task.reason}>
                    <span className="mr-2 text-[var(--caution)]" aria-hidden>○</span>
                    {task.id === visibleDelivery.current?.id ? 'Current · ' : 'Upcoming · '}{task.ask}
                    {!!task.followUps?.length && (
                      <p className="ml-5 mt-1 t-2xs text-[var(--text-faint)]">
                        Latest direction: {task.followUps[task.followUps.length - 1]}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {!deliveryError && !!visibleDelivery?.delivered.length && (
              <details className="mt-3 t-xs text-[var(--text-muted)]">
                <summary className="cursor-pointer">Verified deliveries</summary>
                <ul className="mt-2 space-y-2">
                  {visibleDelivery.delivered.map((task) => (
                    <li key={task.id} className="min-w-0 break-words" title={task.evidenceId || ''}>
                      <span className="mr-2 text-[var(--measured)]" aria-hidden>✓</span>{task.ask}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        )}
        <div className="flex flex-col items-center px-4 py-7 text-center">
          <Mark emote={m.emote} label={m.detail ? `${m.caption} — ${m.detail}` : m.caption} size={112} />
          <p role="status" className="mt-4 t-md font-medium text-[var(--text-primary)]">
            {m.caption}
          </p>
          {m.detail && <p className="mt-1 t-xs text-[var(--text-muted)]">{m.detail}</p>}
        </div>

        {running && trainingProgress && (
          <div className="mx-3 mb-3 rounded-xl border border-[var(--line-faint)] px-3 py-3">
            <p className="t-2xs uppercase tracking-wide text-[var(--text-faint)]">Model evaluation</p>
            <p className="mt-1 t-sm text-[var(--text-primary)]">
              {trainingProgress.candidate || trainingProgress.phase.replaceAll('_', ' ')}
            </p>
            <p className="mt-1 t-xs text-[var(--text-muted)]">
              {[
                trainingProgress.phase.replaceAll('_', ' '),
                trainingProgress.candidateIndex != null && trainingProgress.candidateCount != null
                  ? `${trainingProgress.candidateIndex} of ${trainingProgress.candidateCount} candidates`
                  : null,
                trainingProgress.iteration != null && trainingProgress.iterationTotal != null
                  ? `${trainingProgress.iteration} of ${trainingProgress.iterationTotal} iterations`
                  : trainingProgress.folds != null
                    ? `${trainingProgress.folds} folds; position unavailable`
                    : null,
              ].filter(Boolean).join(' · ')}
            </p>
          </div>
        )}

        {steps.length > 0 && (
          <div className="border-t border-[var(--line-faint)] px-4 py-3">
            <p className="t-2xs uppercase tracking-wide text-[var(--text-faint)]">
              Recent steps · {steps.length} recorded
            </p>
            <ol className="mt-2 space-y-2">
              {steps.slice(-3).map((step) => (
                <li key={step.id} className="flex min-w-0 items-start gap-2 t-xs text-[var(--text-muted)]">
                  <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--measured)]" aria-hidden />
                  <span className="min-w-0 break-words">{step.title || step.type}</span>
                </li>
              ))}
            </ol>
          </div>
        )}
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
