'use client';

import React, { useEffect, useRef } from 'react';
import { PlugZap } from 'lucide-react';

import { MindScreen, type Phase } from '@/components/workspace/MindScreen';
import { useLabryn } from '@/lib/store';



export const AgentActivity: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => {
  const {
    activeProject,
    streamStatus = { state: 'idle' as const },
    // A CHAT TURN IS WORK TOO. `status === 'analyzing'` is set by an agent RUN
    // and by nothing else, so while the transcript sat on "Thinking" this panel
    // said "Ready when you are" — the screen calling the harness idle while the
    // harness was answering. These two are how a chat turn reports itself.
    messagesLoading = false,
    thinking = null,
  } = useLabryn();
  const scrollRef = useRef<HTMLDivElement>(null);

  const steps = activeProject?.steps ?? [];
  const running = activeProject?.status === 'analyzing';
  const current = steps[steps.length - 1];
  // The spinner must never be the whole story. When the transport is in
  // trouble it says so here too, because this is the panel the eye is on.
  const troubled = streamStatus.state === 'reconnecting' || streamStatus.state === 'lost';

  /** WHICH SCENE THE SCREEN SHOWS. Read off the live step's own `type` and
   *  nothing else, so a phase can never be shown that the run did not report.
   *  Not running is `idle`, including while a run is in trouble — a screen
   *  animating through a broken connection would be inventing progress, and
   *  the header above already says the transport is the problem. */
  const phase: Phase = running
    ? ((current?.type as Phase) ?? 'thinking')
    : messagesLoading
      // `thinking` is the harness's reading of the turn, and it arrives partway
      // through: before it, the turn is being READ; after it, the work is being
      // chosen. Two real states, and the screen shows which.
      ? (thinking ? 'thinking' : 'reading')
      : 'idle';

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [steps.length]);

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* State, then the tab strip. The mark itself lives in the top bar; a
          second copy of it here labelled "Labrynn" was telling the reader whose
          product they are in rather than what the run is doing. */}
      {/* THE STRIP FIRST, THE STATE SECOND. The header used to put a status
          word on the left and the tab strip on the right with `ml-auto`; in a
          21rem rail the three tabs took the width and the status was crushed
          to `1 st…`, which read as a layout fault — because it was one. The
          tabs are the header's content; the state is a dot and a word, and
          it is allowed to disappear before the tabs are. */}
      <div className="pane-header flex shrink-0 items-center gap-2">
        {tabs}
        {troubled ? (
          <span
            className="ml-auto flex min-w-0 shrink items-center gap-1 t-2xs"
            style={{ color: 'var(--caution)' }}
            title={streamStatus.state === 'reconnecting' ? 'The connection dropped and is being retried.' : 'Nothing is arriving from this run.'}
          >
            <PlugZap className="h-3 w-3 shrink-0" />
            <span className="truncate">
              {streamStatus.state === 'reconnecting'
                ? `retry ${streamStatus.attempt}/${streamStatus.max}`
                : 'not receiving'}
            </span>
          </span>
        ) : running ? (
          <span className="ml-auto flex shrink-0 items-center gap-1" title="A run is in flight.">
            <span className="state-dot state-dot-projected" aria-hidden />
          </span>
        ) : null}
      </div>

      {/* THE WHOLE PANEL IS THE AGENT.

          Everything that used to sit below this was text about the same thing
          the picture already shows: a headline sentence, a step count, and a
          scrolling log of narrated steps. The narration belongs in the
          transcript — it IS a conversation and it is already there — and what a
          run concluded belongs in Brief. This tab is the one place that shows
          the work happening rather than describing it, so it shows only that.

          The single exception is a dropped connection: that is not a phase, the
          screen cannot depict it, and it asks the reader to do something. */}
      <div className="flex min-h-0 flex-1 flex-col px-3 pb-3 pt-3">
        <MindScreen phase={phase} fill />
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
