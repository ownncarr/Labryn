/**
 * THE RUN'S DELIVERABLE, read once.
 *
 * `GET /api/workflows/{id}/state` is the only route that serves what the agent
 * loop left behind: the answer, how the run ended, the gate's verdict on the
 * answer, and — since `LoopResult.to_dict` grew the key — the `partial` report
 * `engines/partial_report.build` writes on EVERY door with no model in the loop
 * (WHAT WAS ESTABLISHED / WHAT REMAINS OPEN / WHY IT STOPPED / NEXT ACTION).
 *
 * Measured before this file existed: the report was composed on every run and
 * no screen fetched the route that carries it. The transcript never receives a
 * row from a run, so the answer reached the user only as the first 120
 * characters of a finding title in the Brief. This module is the one reader;
 * `RunReport` and `RunOutcomeView` render it.
 *
 * Every interface mirrors its payload key for key (`PartialReport.to_dict`,
 * `LoopResult.to_dict`). Nothing here invents a sentence the harness did not
 * send: `outcomeWords` chooses a reader's phrase for a STATUS, and the reason
 * is always the harness's own `stoppedExplanation`.
 */

import { BACKEND } from '@/lib/api';
import { cleanDeep } from '@/lib/redact';
import type { GateResult } from '@/types/labryn';

/** One line of the report, and which part of the harness recorded it. */
export interface ReportItem {
  text: string;
  /** `agent_loop._abandonment_reason via run_graph.obligations` and the like —
   *  engine names, for the tooltip. `sourceWords` is what the reader sees. */
  source: string;
  /** Run-graph node ids the line was read from. */
  refs: string[];
}

export interface ReportStop {
  reason: string;
  explanation: string;
  source: string;
}

/** `PartialReport.to_dict()`, key for key. */
export interface PartialReport {
  projectId: string;
  runId: string;
  established: ReportItem[];
  open: ReportItem[];
  stop: ReportStop;
  /** null is a real answer: nothing could be derived from the filed plan. */
  nextAction: ReportItem | null;
  /** Routes the harness enumerated for a refused call and the run did not
   *  take. Disclosed, never recommended — see the engine's own comment. */
  routesNotTaken: string[];
  links: string[];
  /** SLOT ONE in the AGENT's words, or '' when the agent never wrote an
   *  answer. Empty is also what a HARNESS-written answer leaves here, which is
   *  a different fact - `answerIsTheAgentS` tells the two apart. */
  answer: string;
  /** False when the loop's own `answer` field holds the harness's write-up
   *  rather than the agent's conclusion: `run_status === 'partial'`, which is
   *  true exactly when `agent_loop._finish_partial` wrote it. 38 of the 134
   *  answers in the store, median 4,257 characters against 102. */
  answerIsTheAgentS: boolean;
  /** How many claims in that answer the real gate held back. A count, never
   *  the verdict text - the reasons are in `open`. */
  answerBlockedClaims: number;
  narrative: string;
}

/** One step as `/state` serialises it — the loop's own record, not the
 *  `InvestigationStep` the SSE sends. `args` can run to thousands of
 *  characters, so only its keys are rendered. */
export interface StateStep {
  index: number;
  thought: string;
  tool: string;
  observation: string;
  ok: boolean;
  durationSec: number | null;
  errorClass: string | null;
  args: Record<string, unknown>;
}

/** The latest run, as the harness persisted it. Absent fields are absent
 *  because the run predates them or never reached them — never defaulted. */
export interface RunState {
  answer: string | null;
  runStatus: string | null;
  stoppedReason: string | null;
  stoppedExplanation: string | null;
  gate: GateResult | null;
  gateRefusals: number | null;
  pipelineId: string | null;
  pipelineNote: string | null;
  partial: PartialReport | null;
  steps: StateStep[];
  objective: string | null;
  /** True when the route answered 404: the workspace has never run. */
  noRun: boolean;
}

const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v : null);
const num = (v: unknown) => (typeof v === 'number' && isFinite(v) ? v : null);
const obj = (v: unknown) => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null);
const list = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);

const item = (v: unknown): ReportItem | null => {
  const o = obj(v);
  if (!o || typeof o.text !== 'string') return null;
  return { text: o.text, source: String(o.source ?? ''), refs: list<string>(o.refs) };
};

/** Shape the wire payload into `RunState`. Exported so the check can run it on
 *  the real bodies without a server. */
export function runStateFrom(raw: unknown, noRun = false): RunState {
  const s = obj(raw) ?? {};
  const p = obj(s.partial);
  const partial: PartialReport | null = p
    ? {
        projectId: String(p.projectId ?? ''),
        runId: String(p.runId ?? ''),
        established: list(p.established).map(item).filter((x): x is ReportItem => !!x),
        open: list(p.open).map(item).filter((x): x is ReportItem => !!x),
        stop: {
          reason: String(obj(p.stop)?.reason ?? ''),
          explanation: String(obj(p.stop)?.explanation ?? ''),
          source: String(obj(p.stop)?.source ?? ''),
        },
        nextAction: item(p.nextAction),
        routesNotTaken: list<string>(p.routesNotTaken),
        links: list<string>(p.links),
        answer: String(p.answer ?? ''),
        answerIsTheAgentS: p.answerIsTheAgentS === true,
        answerBlockedClaims: num(p.answerBlockedClaims) ?? 0,
        narrative: String(p.narrative ?? ''),
      }
    : null;
  return {
    answer: str(s.answer),
    runStatus: str(s.runStatus),
    stoppedReason: str(s.stoppedReason),
    stoppedExplanation: str(s.stoppedExplanation),
    gate: (obj(s.gate) as GateResult | null) ?? null,
    gateRefusals: num(s.gateRefusals),
    pipelineId: str(s.pipelineId),
    pipelineNote: str(s.pipelineNote),
    partial,
    steps: list<Record<string, unknown>>(s.steps)
      .filter((st) => obj(st))
      .map((st, i) => ({
        index: num(st.index) ?? i,
        thought: String(st.thought ?? ''),
        tool: String(st.tool ?? ''),
        observation: String(st.observation ?? ''),
        ok: st.ok !== false,
        durationSec: num(st.durationSec),
        errorClass: str(st.errorClass),
        args: obj(st.args) ?? {},
      })),
    objective: str(s.objective),
    noRun,
  };
}

/** The latest run's state. A 404 is "this workspace has never run", which is
 *  a fact to render and not an error to throw. */
export async function fetchRunStateAPI(projectId: string): Promise<RunState> {
  const res = await fetch(`${BACKEND}/api/workflows/${projectId}/state`, {
    signal: AbortSignal.timeout(15000),
  });
  if (res.status === 404) return runStateFrom({}, true);
  if (!res.ok) throw new Error(`the harness answered HTTP ${res.status}`);
  // The state blob carries every step's observation, which can hold a
  // traceback — the same boundary every other fetch goes through.
  return runStateFrom(cleanDeep(await res.json()));
}

/* ─────────────────────────────────────────────────────────────────────────
   WORDS. The screen says what a status means for the reader's trust, never
   the field value. `max_steps_partial` is a door name; "stopped early" is
   what happened to the answer.
   ───────────────────────────────────────────────────────────────────────── */

export type OutcomeTone = 'measured' | 'projected' | 'withheld' | 'plain';

export interface OutcomeWords {
  /** Two or three words for a chip. */
  label: string;
  /** One sentence for the reader, with no field names in it. */
  sentence: string;
  /** Which `.tag-*` class carries it. */
  tone: OutcomeTone;
}

/**
 * `runs.status` has three values and the loop's door names refine them. Only
 * the status is translated here; the reason stays the harness's own
 * `stoppedExplanation`, shown beside it, because a sentence invented here for
 * each of 25 doors would be a second copy that drifts.
 */
export function outcomeWords(runStatus: string | null, running = false): OutcomeWords {
  if (running) {
    return { label: 'running', sentence: 'The run is still going.', tone: 'projected' };
  }
  switch (runStatus) {
    case 'complete':
      return {
        label: 'answered',
        sentence: 'The run reached its conclusion under its own power.',
        tone: 'measured',
      };
    case 'partial':
      return {
        label: 'stopped early',
        sentence:
          'The run stopped before it concluded. What it measured stands; no conclusion was reached.',
        tone: 'projected',
      };
    case 'failed':
      return {
        label: 'did not answer',
        sentence: 'The run ended without an answer.',
        tone: 'withheld',
      };
    case 'interrupted':
      return {
        label: 'interrupted',
        sentence: 'The harness was stopped while this run was in flight, so it did not finish.',
        tone: 'withheld',
      };
    default:
      return {
        label: 'outcome not recorded',
        sentence: 'This run predates the record of how runs end, so its outcome was not filed.',
        tone: 'plain',
      };
  }
}

/** The part of the harness a report line names, in words. The raw string goes
 *  in a tooltip; a reader should never have to parse `antihallucination.
 *  ClaimVerdict via run_graph.record_result` to know who is talking. */
export function sourceWords(source: string): string {
  const s = source.toLowerCase();
  if (s.includes('claimverdict') || s.includes('antihallucination')) return 'the figure check';
  if (s.includes('obligation') || s.includes('abandonment')) return 'the plan ledger';
  if (s.includes('conclude') || s.includes('adjudicat')) return 'the adjudicator';
  if (s.includes('unattested') || s.includes('attest')) return 'the file ledger';
  if (s.includes('failure') || s.includes('errorclass')) return 'the sandbox';
  if (s.includes('stop') || s.includes('classify')) return 'the run itself';
  if (s.includes('grounding') || s.includes('evidence')) return 'the evidence ledger';
  return 'the harness';
}

/* ─────────────────────────────────────────────────────────────────────────
   THE FOUR SLOTS. Measured: 1 of 133 answers presents answer → evidence →
   caveat → next step in its prose. The presentation carries the structure
   whether or not the prose does — every slot is a field the harness filed,
   and an empty slot says so rather than disappearing.
   ───────────────────────────────────────────────────────────────────────── */

export interface AnswerSlots {
  /** The harness's answer text, or null when none was composed. */
  answer: string | null;
  /** What the answer rests on: steps that ran, and the gate's count. */
  evidence: string;
  /** Why the reader should hold back, or null when nothing was recorded. */
  caveat: string | null;
  /** What to do next, in the harness's words — or that it had none. */
  next: string;
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`;

export function answerSlots(s: RunState, gateLine: string | null): AnswerSlots {
  const ran = s.steps.filter((st) => st.ok).length;
  const failed = s.steps.length - ran;
  const evidenceParts = [
    s.steps.length
      ? `${plural(ran, 'step')} ran${failed ? `, ${failed} failed` : ''}`
      : 'no step ran',
  ];
  if (gateLine) evidenceParts.push(gateLine);
  if (s.gateRefusals) evidenceParts.push(`${plural(s.gateRefusals, 'figure')} refused by the gate`);

  const caveats: string[] = [];
  if (s.runStatus && s.runStatus !== 'complete' && s.stoppedExplanation)
    caveats.push(s.stoppedExplanation);
  const open = s.partial?.open.length ?? 0;
  if (open) caveats.push(`${plural(open, 'item')} left open — see the report.`);

  const p = s.partial;
  const next = p?.nextAction?.text
    ? p.nextAction.text
    : p && p.routesNotTaken.length
      ? `The harness enumerated ${plural(p.routesNotTaken.length, 'route')} it refused to take; they are listed in the report.`
      : p
        ? 'The harness could derive no next action from this run.'
        : s.pipelineNote ?? 'No next action was recorded.';

  return {
    // THE AGENT'S WORDS OR NOTHING. `s.answer` is the loop's answer FIELD, and
    // on a `partial` run the harness wrote it: a document-scale write-up of
    // the measurements, which is what the report below already renders. Slot
    // one takes the agent's own answer when there is one and says so when
    // there is not, rather than putting a 4,257-character record where a
    // sentence goes. Measured: 38 of 134 runs, median 4,257 chars against 102.
    answer: p && !p.answerIsTheAgentS ? null : (p?.answer || s.answer),
    evidence: evidenceParts.join(' · '),
    caveat: caveats.length ? caveats.join(' ') : null,
    next,
  };
}
