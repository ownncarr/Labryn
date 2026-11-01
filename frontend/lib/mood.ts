/**
 * WHAT THE AGENT IS DOING, as one readable state.
 *
 * The mascot is a status indicator, not decoration: its expression is chosen
 * here from facts the harness reported and from nothing else. There is no
 * timer-driven mood and no "looks busy" default — a face that emotes while the
 * harness is idle is a picture of work that is not happening, which is the
 * fabrication this product exists to refuse.
 *
 * Inputs, in the order they win:
 *   1. the transport (reconnecting / lost)        — the reader must act
 *   2. a question the harness is waiting on       — the reader must act
 *   3. a run in flight: the backend-reported phase if one arrived, else the
 *      type of the step it last emitted
 *   4. a chat turn being read / planned
 *   5. how the last run ended (answered / stopped / failed)
 *   6. idle
 *
 * The caption states the fact; `detail` carries the specific (the tool name,
 * the seconds since the harness last spoke). Both are rendered beside the
 * face, because an expression on its own is a guess the reader has to make.
 */

import type { StepType } from '@/types/labryn';

export type Emote =
  | 'idle'
  | 'reading'
  | 'thinking'
  | 'working'
  | 'checking'
  | 'writing'
  | 'asking'
  | 'done'
  | 'stopped'
  | 'trouble';

export interface Mood {
  emote: Emote;
  /** The fact, in a few words. */
  caption: string;
  /** The specific — a tool name, a clock — or null. */
  detail: string | null;
  tone: 'measured' | 'projected' | 'caution' | 'plain';
}

export interface MoodInput {
  running: boolean;
  /** `step_created` is the only per-step event; its `type` is the phase. */
  stepType: StepType | null;
  /** The step's title — the tool name on the agent loop. */
  stepTitle: string | null;
  stepCount: number;
  plannedSteps: number;
  /** A chat turn in flight, and whether the harness has said what it read. */
  turnInFlight: boolean;
  understood: boolean;
  streamState: 'idle' | 'live' | 'reconnecting' | 'lost';
  /** `runs.status` of the last run: complete | partial | failed | … */
  lastOutcome: string | null;
  pendingQuestion: boolean;
  /** Seconds since the last SSE frame, or null before the first one. */
  sinceFrameSec: number | null;
  /** A phase the backend named explicitly (`run_phase` event), if one arrived. */
  phase: string | null;
}

const PHASE_EMOTE: Record<string, [Emote, string]> = {
  planning: ['thinking', 'Planning the next step'],
  deciding: ['thinking', 'Choosing the next action'],
  tool: ['working', 'Running a tool'],
  grounding: ['checking', 'Checking figures against the evidence'],
  gate: ['checking', 'Checking the answer against the evidence'],
  composing: ['writing', 'Writing the answer'],
  concluding: ['writing', 'Writing the conclusion'],
  report: ['writing', 'Writing the report'],
};

const STEP_EMOTE: Record<StepType, [Emote, string]> = {
  PROFILE: ['reading', 'Reading the dataset'],
  HYPOTHESIS: ['thinking', 'Forming a hypothesis'],
  EXECUTION: ['working', 'Running a step'],
  OBSERVATION: ['working', 'Reading what came back'],
  FINDING: ['checking', 'Checking the conclusion against the evidence'],
};

const clock = (s: number | null) =>
  s === null ? null : s < 2 ? 'just now' : `${Math.round(s)}s since the harness last spoke`;

export function mood(i: MoodInput): Mood {
  if (i.streamState === 'reconnecting')
    return { emote: 'trouble', caption: 'Lost the connection — retrying', detail: null, tone: 'caution' };
  if (i.streamState === 'lost')
    return { emote: 'trouble', caption: 'Not receiving from this run', detail: null, tone: 'caution' };
  if (i.pendingQuestion)
    return { emote: 'asking', caption: 'Waiting on your answer', detail: null, tone: 'projected' };

  if (i.running) {
    if (i.streamState === 'idle' && !i.phase && !i.stepType) {
      return { emote: 'reading', caption: 'Starting the investigation', detail: 'Waiting for the harness to confirm the run', tone: 'projected' };
    }
    const planned = i.plannedSteps > 0 ? ` · step ${Math.min(i.stepCount + 1, i.plannedSteps)} of ${i.plannedSteps}` : '';
    const named = i.phase ? PHASE_EMOTE[i.phase] : null;
    if (named) {
      return { emote: named[0], caption: named[1], detail: (clock(i.sinceFrameSec) ?? '') + planned || null, tone: 'projected' };
    }
    if (!i.stepType) {
      return { emote: 'thinking', caption: 'Planning the first step', detail: clock(i.sinceFrameSec), tone: 'projected' };
    }
    const [emote, caption] = STEP_EMOTE[i.stepType] ?? ['working', 'Working'];
    const tool = i.stepTitle && i.stepType === 'EXECUTION' ? `ran ${i.stepTitle}` : null;
    const detail = [tool, clock(i.sinceFrameSec)].filter(Boolean).join(' · ') + planned;
    return { emote, caption, detail: detail || null, tone: 'projected' };
  }

  if (i.turnInFlight) {
    return i.understood
      ? { emote: 'thinking', caption: 'Working out what to do', detail: null, tone: 'projected' }
      : { emote: 'reading', caption: 'Reading what you asked', detail: null, tone: 'projected' };
  }

  switch (i.lastOutcome) {
    case 'complete':
      return { emote: 'done', caption: 'Answered', detail: 'the last run reached its conclusion', tone: 'measured' };
    case 'partial':
      return { emote: 'stopped', caption: 'Stopped early', detail: 'measurements stand, no conclusion', tone: 'caution' };
    case 'failed':
    case 'interrupted':
      return { emote: 'stopped', caption: 'Did not answer', detail: 'the last run ended without one', tone: 'caution' };
  }
  return { emote: 'idle', caption: 'Nothing running', detail: i.stepCount ? `${i.stepCount} step${i.stepCount === 1 ? '' : 's'} on record` : null, tone: 'plain' };
}
