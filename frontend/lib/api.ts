import { cleanDeep, cleanStep, isStatement, scrubPaths } from '@/lib/redact';
import type { BarChartData } from '@/components/workspace/BarChart';
import type {
  DatasetLineageReport,
  DatasetProfile,
  DynamicActionOption,
  Finding,
  InvestigationStep,
  HypothesisChallenge,
  GateResult,
  ModelExperiment,
  OperationalConstraints,
  Project,
  ResearchProgramState,
  ContextUsage,
  ResearchSynthesis,
  RunOutcome,
  SocraticFraming,
} from '@/types/labryn';

/** Where the harness lives. One constant, so the app can be served from
 *  somewhere other than a developer laptop. Two unused aliases used to sit here
 *  while every call hardcoded the host. */
export const BACKEND =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, '') || 'http://localhost:8000';

/**
 * FastAPI's `detail`, as a SENTENCE.
 *
 * Two shapes come out of the same field and only one of them is a string: a
 * hand-raised `HTTPException` sends `detail: "message is required"`, while a
 * validation failure sends a LIST of objects —
 *   {"detail":[{"type":"string_type","loc":["body","message"],"msg":"Input should be a valid string"}]}
 * (observed on `POST /api/projects/{id}/chat` with `{"message":123}`).
 * `body.detail || ...` therefore passed an ARRAY to `new Error`, which
 * stringifies it as "[object Object]" — seen on screen as "The harness rejected
 * or could not receive this action: [object Object]". Every caller in this file
 * had its own copy of that expression; there is now one.
 *
 * Returns '' when there is nothing readable, which is the signal to fall back to
 * the caller's own sentence rather than print machine text.
 */
function detailText(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === 'string') return detail.trim();
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        const e = d as { loc?: unknown[]; msg?: unknown };
        const field = Array.isArray(e?.loc)
          ? e.loc.filter((p) => p !== 'body' && p !== 'query').join('.')
          : '';
        const msg = typeof e?.msg === 'string' ? e.msg : '';
        return [field, msg].filter(Boolean).join(': ');
      })
      .filter(Boolean)
      .join('; ');
  }
  return '';
}

/**
 * One Error for every non-2xx answer in this file.
 *
 * NEVER `res.text()`. A raw body is machine text — `{"detail":[{"type":...}]}`,
 * or a traceback — and this codebase kept writing it straight into the
 * transcript, which is the product's primary surface. The server's own SENTENCE
 * is used when it sent one; otherwise the caller's plain-English `what`, plus
 * the status so the reader can tell a refusal from an outage.
 *
 * `status` is set on the Error because callers act on it: SourcesPanel appends
 * "is the backend running?" only when there is none, and the transcript says
 * "the harness rejected this" rather than "could not reach" when there is one.
 */
async function failure(res: Response, what: string): Promise<Error & { status?: number }> {
  const body = await res.json().catch(() => null);
  const detail = detailText(body);
  const err: Error & { status?: number } = new Error(
    `${detail || what} (HTTP ${res.status})`
  );
  err.status = res.status;
  return err;
}

export interface SynthesizeDatasetResult {
  profile: DatasetProfile;
  lineage: DatasetLineageReport;
  csvFilePath: string;
  lineageFilePath: string;
}

/**
 * Autonomously synthesizes a dataset from world sources based on natural language objective.
 */
export async function synthesizeDatasetAPI(
  objective: string,
  projectId?: string,
  requirements?: unknown
): Promise<SynthesizeDatasetResult> {
  const res = await fetch(`${BACKEND}/api/datasets/synthesize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ objective, projectId, requirements }),
  });

  if (!res.ok) throw await failure(res, 'The dataset could not be synthesized');

  // NOT cleanDeep. A dataset profile is DATA — `previewRows` is the user's own
  // file — and `csvFilePath`/`filePath` are paths the pipeline runner needs
  // verbatim; `scrubPaths` would reduce them to a basename that resolves to
  // nothing. Same reasoning as `fetchProjectSourcesListing`, which also carries
  // a real `path`. The prose that comes off this pipeline (the lineage report)
  // is cleaned at its own endpoint, where nothing reads a path back out.
  return res.json();
}

/**
 * Profile a file that is ALREADY in the workspace — `GET /api/datasets/profile`.
 *
 * `path` is the `path` field of the sources listing, passed through opaque: the
 * route resolves it inside the project and it is path-sensitive (`data\x.csv`
 * answers; the display name `x.csv` 404s). On the live store the persisted
 * profile on a workspace row can be all zeros for a file that is 374 bytes and
 * eight columns, because the row was written before the file was read; this is
 * how the panel reads the real figures instead of rendering the zeros.
 */
export async function fetchDatasetProfileAPI(
  projectId: string,
  path: string
): Promise<DatasetProfile> {
  const res = await fetch(
    `${BACKEND}/api/datasets/profile?projectId=${encodeURIComponent(projectId)}&path=${encodeURIComponent(path)}`,
    { signal: AbortSignal.timeout(15000) }
  );
  if (!res.ok) throw await failure(res, 'The file could not be profiled');
  // Not cleanDeep: a profile is the user's own data, same as the upload path.
  return res.json();
}

/**
 * Fetches the provenance lineage markdown report for a synthesized dataset.
 */
export async function fetchDatasetLineageAPI(projectId: string): Promise<{ projectId: string; content: string }> {
  const res = await fetch(`${BACKEND}/api/datasets/${projectId}/lineage`);
  if (!res.ok) throw await failure(res, 'The lineage report could not be read');
  return cleanDeep(await res.json());
}

/* `checkBackendHealth()` used to live here: a 1.5s liveness ping returning a
 * bare boolean. Its only caller was `startInvestigation`, which now reads
 * `fetchSystemStatusAPI` instead — same request, but it also carries `limits`,
 * which is what the run must be started with. The 1.5s budget was a second bug
 * on its own: `/health` has been measured at 6.37s while the single uvicorn
 * worker is busy, so pressing Start during a run reported the harness as
 * unreachable when it was merely working. */

/**
 * Uploads a raw dataset file to the backend and receives full column profiling.
 */
export async function uploadDatasetToBackend(file: File, projectId?: string): Promise<DatasetProfile & { referenceOnly?: boolean }> {
  const formData = new FormData();
  formData.append('file', file);
  if (projectId) {
    formData.append('projectId', projectId);
  }

  const res = await fetch(`${BACKEND}/api/datasets/upload`, {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    // The server ANSWERED. Its `detail` is a written sentence ("Expected 3
    // fields in line 3, saw 6") and the caller must be able to tell that from a
    // connection failure: the panel used to append "is the backend running?" to
    // a clean HTTP 400, sending the user to restart a backend that had just
    // diagnosed their file for them.
    throw await failure(res, 'The file could not be profiled');
  }

  return res.json();
}

/**
 * Starts a new LangGraph research workflow.
 */
export async function startWorkflowAPI(params: {
  projectId?: string;
  objective: string;
  dataset?: DatasetProfile | null;
  constraints: OperationalConstraints;
  autonomyMode: string;
}): Promise<{ projectId: string; streamUrl: string }> {
  const res = await fetch(`${BACKEND}/api/workflows/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!res.ok) throw await failure(res, 'The research workflow could not be started');

  return res.json();
}

/**
 * Starts the model-driven agent loop for a project.
 *
 * It sits ALONGSIDE `startWorkflowAPI`, which runs the deterministic LangGraph
 * pipeline: the graph needs no model and is the auditable baseline, while this
 * one refuses honestly (`stoppedReason: "no_model"` on the error event) when no
 * provider is configured. Both stream over the SAME SSE endpoint, so
 * `connectWorkflowSSE` needs no change to follow either.
 *
 * Pass `planId` to execute a plan already filed by chat — otherwise the loop
 * files a fresh one. Running an unfiled plan under a filed plan's id would void
 * the pre-registration, so an unknown id is refused rather than substituted.
 */
export async function startAgentRunAPI(
  projectId: string,
  params: { objective?: string; datasetPath?: string; maxSteps?: number; planId?: string } = {}
): Promise<{ projectId: string; runId: string; engine: string; streamUrl: string }> {
  const res = await fetch(`${BACKEND}/api/workflows/${projectId}/agent`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) throw await failure(res, 'The agent run could not be started');
  return res.json();
}

/**
 * The live run stream, with a connection that recovers.
 *
 * `onerror` used to close the socket and call NOTHING. A backend restart, a
 * laptop sleep or a proxy timeout therefore left the workspace pinned at
 * `analyzing` with a locked composer and a spinner that never stopped — and a
 * reload did not rescue it, because the persisted row still said `analyzing`.
 * The recovery handler existed but was wired to the application-level `error`
 * EVENT, which a dropped transport never fires.
 *
 * So: reconnect with backoff, say so while it is happening, and when the
 * attempts are exhausted call `onLost` — which is what unlocks the composer and
 * puts a reason on screen. A spinner is never the whole story.
 */
const SSE_MAX_ATTEMPTS = 4;
/**
 * How long a connection must LAST before it earns a fresh retry budget.
 *
 * `onopen` used to do `attempt = 0` unconditionally, which made the exhaustion
 * branch below unreachable for the failure this product actually has: a
 * connection that OPENS and then drops — a proxy idle timeout, a uvicorn
 * reload, a laptop waking up. Every reconnect re-armed the ladder, so
 * `streamStatus` never reached `lost`, the composer stayed locked forever, and
 * each new socket replayed the whole backlog and re-fired `synthesis_ready`
 * again, indefinitely.
 *
 * A socket that survives longer than the entire backoff ladder (~9s) was a
 * working connection, and a later drop is a NEW incident that deserves its own
 * four attempts. One that dies sooner is a flap, and flaps accumulate.
 */
const SSE_STABLE_MS = 15000;

export interface TrainingProgress {
  phase: string;
  candidate?: string;
  candidateIndex?: number;
  candidateCount?: number;
  folds?: number;
  iteration?: number | null;
  iterationTotal?: number | null;
  status?: string;
}

export function connectWorkflowSSE(
  projectId: string,
  callbacks: {
    onStep?: (step: InvestigationStep) => void;
    onFinding?: (finding: Finding) => void;
    onActionOptions?: (options: DynamicActionOption[], models: ModelExperiment[]) => void;
    onSynthesis?: (synthesis: ResearchSynthesis) => void;
    onResearchState?: (state: ResearchProgramState) => void;
    /** Where the window went on the call just assembled. Emitted once per step
     *  as `context_usage_updated` — frames the client used to drop, because the
     *  handler chain never mentioned the event. */
    onContextUsage?: (usage: ContextUsage) => void;
    /** The harness naming the phase it is in between steps — `run_phase`.
     *  The mark falls back to the last step's type if no phase arrived. */
    onPhase?: (phase: string) => void;
    onTrainingProgress?: (progress: TrainingProgress) => void;
    /** The run ENDED, and how. The outcome is passed because dropping it made
     *  a failed run look like a finished one: this handler set the workspace to
     *  `ready` whatever had happened, so `ungrounded`, `uncertified` and
     *  `max_steps` all rendered as success. */
    onComplete?: (outcome: RunOutcome) => void;
    /** The backend reported a problem with the RUN. */
    onError?: (err: unknown) => void;
    /** The transport dropped and we are retrying. */
    onReconnecting?: (attempt: number, max: number) => void;
    /** The transport is up (first connect, or a successful retry). */
    onLive?: () => void;
    /** Recovery is over and it failed. The run is no longer observable. */
    onLost?: (reason: string) => void;
    /** EVERY parsed frame, before it is dispatched — including kinds this
     *  client does not otherwise read. The one honest input to a clock: the
     *  harness emits nothing during its finishing turns, so "last heard from
     *  N s ago" is the only thing a screen can truthfully say about them. */
    onFrame?: (eventType: string) => void;
  }
): () => void {
  let source: EventSource | null = null;
  let attempt = 0;
  /** When the current socket opened. 0 while it has never opened. */
  let openedAt = 0;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  /** Set when the caller disposes, or when the run has legitimately ended —
   *  a finished stream closes normally, which looks identical to a drop. */
  let done = false;

  const open = () => {
    if (done) return;
    source = new EventSource(`${BACKEND}/api/workflows/${projectId}/stream`);

    source.onopen = () => {
      // NOT `attempt = 0`. Opening is not the same as working — see
      // SSE_STABLE_MS. The ladder is reset in `onerror`, and only for a
      // connection that lasted.
      openedAt = Date.now();
      callbacks.onLive?.();
    };

    source.onmessage = (event) => {
      try {
        // CLEAN THE FRAME, NOT THE EVENT.
        //
        // `cleanDeep` guarded the fetch boundary only, and this handler cleaned
        // exactly one of its five events. `synthesis_ready`,
        // `research_state_updated` and `finding_added` went through raw — and
        // `Brief` prefers the streamed copy over the fetched one, so a RELOADED
        // brief was clean while the LIVE one printed the sandbox sentinel and a
        // traceback out of `evidence_traces[].raw_snippet`. Reproduced in a real
        // browser against the real `GET /api/projects/{id}/synthesis` body.
        //
        // Enumerating the events by hand is what produced that, so nothing is
        // enumerated: the whole frame is cleaned before it is read. An event
        // added next week is covered because it never had to be listed. The
        // dispatch below only decides WHERE an already-clean payload goes.
        const payload = cleanDeep(JSON.parse(event.data));
        const eventType = payload?.event;
        const data = (payload?.data ?? {}) as Record<string, unknown>;
        callbacks.onFrame?.(String(eventType ?? ''));

        // A MALFORMED FRAME MUST DELIVER NOTHING.
        //
        // The catch below only sees a frame that THROWS, and a missing field
        // never throws: `data.step === undefined` reached `cleanStep`, which
        // returned `{title:'', description:''}` with `id: undefined`. The store
        // dedupes with `steps.filter(x => x.id !== step.id)`, so that one frame
        // deleted every step already carrying an undefined id AND appended a
        // phantom blank row that renders as live work. One bad frame destroyed
        // real rows and invented a fake one, silently.
        //
        // So each dispatch below states what the frame must actually CARRY.
        const obj = (v: unknown): Record<string, unknown> | null =>
          v && typeof v === 'object' && !Array.isArray(v) ? v as Record<string, unknown> : null;
        const drop = (why: string) => console.error(`SSE ${String(eventType)}: ${why}; frame dropped`);

        if (eventType === 'step_created' && callbacks.onStep) {
          // Still cleanStep on top: `cleanDeep` closes the door on the SHAPE of
          // a value, `cleanStep` is an allow-list that closes it on the NAME, so
          // `codeSnippet` cannot reach a component even by name.
          const step = cleanStep(data.step);
          if (step?.id) callbacks.onStep(step);
          else drop('no step id');
        } else if (eventType === 'finding_added' && callbacks.onFinding) {
          // Same dedupe-by-id in the store, same consequence.
          const finding = data.finding as Finding | undefined;
          if (finding?.id) callbacks.onFinding(finding);
          else drop('no finding id');
        } else if (eventType === 'action_options_ready' && callbacks.onActionOptions) {
          if (Array.isArray(data.actionOptions)) {
            callbacks.onActionOptions(
              data.actionOptions as DynamicActionOption[],
              Array.isArray(data.models) ? (data.models as ModelExperiment[]) : []
            );
          } else drop('actionOptions was not a list');
        } else if (eventType === 'synthesis_ready' && callbacks.onSynthesis) {
          // A null here blanks a Brief that had a real synthesis in it.
          if (obj(data.synthesis)) callbacks.onSynthesis(data.synthesis as ResearchSynthesis);
          else drop('no synthesis object');
        } else if (eventType === 'context_usage_updated' && callbacks.onContextUsage) {
          // The backend emits this on every step. Guarded the same way as the
          // other payload events: a frame without the object would blank a
          // panel that currently holds a real reading.
          if (obj(data.contextUsage)) callbacks.onContextUsage(data.contextUsage as ContextUsage);
          else drop('no contextUsage object');
        } else if (eventType === 'run_phase' && callbacks.onPhase) {
          if (typeof data.phase === 'string' && data.phase) callbacks.onPhase(data.phase);
          else drop('no phase');
        } else if (eventType === 'training_progress' && callbacks.onTrainingProgress) {
          const progress = obj(data.trainingProgress);
          if (progress && typeof progress.phase === 'string' && progress.phase) {
            const text = (value: unknown) => typeof value === 'string' ? value : undefined;
            const count = (value: unknown) => typeof value === 'number' && Number.isFinite(value) ? value : undefined;
            callbacks.onTrainingProgress({
              phase: progress.phase,
              candidate: text(progress.candidate),
              candidateIndex: count(progress.candidateIndex),
              candidateCount: count(progress.candidateCount),
              folds: count(progress.folds),
              iteration: count(progress.iteration),
              iterationTotal: count(progress.iterationTotal),
              status: text(progress.status),
            });
          } else drop('no training phase');
        } else if (eventType === 'research_state_updated' && callbacks.onResearchState) {
          if (obj(data.researchProgramState))
            callbacks.onResearchState(data.researchProgramState as ResearchProgramState);
          else drop('no researchProgramState object');
        } else if (eventType === 'workflow_completed') {
          // The run ended. Stop before `onerror` fires on the closing socket
          // and reports a completed investigation as a lost connection.
          done = true;
          source?.close();
          // READ THE PAYLOAD. The harness ships how the run ended — the door it
          // left by, the status, and a written explanation — and this used to
          // discard all of it and report `ready`.
          const str = (v: unknown) => (typeof v === 'string' && v.trim() ? v : null);
          const num = (v: unknown) => (typeof v === 'number' && isFinite(v) ? v : null);
          callbacks.onComplete?.({
            runStatus: str(data.runStatus),
            stoppedReason: str(data.stoppedReason),
            stoppedExplanation: str(data.stoppedExplanation),
            stepCount: num(data.finalStepsCount),
            findingCount: num(data.findingsCount),
            pipelineId: str(data.pipelineId),
            pipelineNote: str(data.pipelineNote),
          });
          // The FINAL shape of the window, for a client that joined late or
          // reloaded — otherwise the panel it just rendered goes stale at the
          // most interesting moment.
          if (obj(data.contextUsage) && callbacks.onContextUsage)
            callbacks.onContextUsage(data.contextUsage as ContextUsage);
        } else if (eventType === 'error' && callbacks.onError) {
          // A sentence, or nothing. The store renders this with `String(err)`,
          // so an object arriving here reached the transcript as
          // "[object Object]".
          callbacks.onError(
            typeof data.message === 'string' && data.message.trim() ? data.message : null
          );
        }
      } catch (e) {
        console.error('Failed to parse SSE event:', e);
      }
    };

    source.onerror = () => {
      source?.close();
      if (done) return;
      // A connection that RAN and then dropped starts a fresh incident. A
      // connection that opened and died immediately is a flap, and its attempt
      // stays on the count — which is what makes the exhaustion branch below
      // reachable at all.
      if (openedAt && Date.now() - openedAt >= SSE_STABLE_MS) attempt = 0;
      openedAt = 0;
      if (attempt >= SSE_MAX_ATTEMPTS) {
        callbacks.onLost?.(
          `the connection to the harness dropped and did not come back after ${SSE_MAX_ATTEMPTS} attempts`
        );
        done = true;
        return;
      }
      attempt += 1;
      callbacks.onReconnecting?.(attempt, SSE_MAX_ATTEMPTS);
      // 0.6s, 1.2s, 2.4s, 4.8s — about nine seconds in total. Long enough to
      // ride out a blip, short enough that a workflow the server has forgotten
      // (a restart 404s this endpoint) releases the composer while the user is
      // still looking at it.
      retryTimer = setTimeout(open, Math.min(600 * 2 ** (attempt - 1), 8000));
    };
  };

  open();

  return () => {
    done = true;
    if (retryTimer) clearTimeout(retryTimer);
    source?.close();
  };
}

/**
 * Is the run this workspace is waiting on still THERE?
 *
 * A workspace row can say `analyzing` long after the process that was doing the
 * analysing has gone: the harness keeps its live runs in memory, so a restart
 * loses them while the persisted row keeps claiming a run is in flight. An
 * EventSource cannot read a status code — every failure looks like a dropped
 * transport — so reconnecting four times was the only thing the client could
 * do, and it settled into "retrying" for a run that no longer exists.
 *
 * One HEAD-shaped GET answers it: the stream endpoint 404s precisely when the
 * harness has no such run. The body is never read — the request is aborted the
 * moment the status line arrives, which drops the server-side queue too.
 */
export async function probeRunAlive(
  projectId: string
): Promise<'live' | 'gone' | 'unreachable'> {
  const ac = new AbortController();
  const bail = setTimeout(() => ac.abort(), 4000);
  try {
    const res = await fetch(`${BACKEND}/api/workflows/${projectId}/stream`, {
      signal: ac.signal,
    });
    // THREE answers, not two. `res.status !== 404` reported a 500 — and a 502
    // from a proxy, and a 503 from a restarting worker — as 'live', so the
    // caller opened an EventSource onto an endpoint that had just failed and
    // sat in the retry ladder. Only a 2xx is evidence the run is there; only a
    // 404 is evidence it is not; everything else is us not knowing, which is
    // what 'unreachable' already means to the caller.
    if (res.ok) return 'live';
    return res.status === 404 ? 'gone' : 'unreachable';
  } catch {
    return 'unreachable';
  } finally {
    clearTimeout(bail);
    ac.abort();
  }
}

/** A plan as it was filed, plus where execution departed from it. */
export interface PlanRow {
  id: string;
  projectId: string;
  /** Null until a run executes it — which is exactly "still awaiting approval". */
  runId: string | null;
  plan: AgentPlan;
  divergence: unknown[];
  createdAt: string;
}

/**
 * Plans filed for this workspace, newest first.
 *
 * The plan card was React-only, so the one thing standing between a question
 * and a sandbox run vanished on reload — while the agent's own persisted
 * message still read "hit Run on the card". The backend had it the whole time.
 */
export async function fetchProjectPlansAPI(projectId: string): Promise<PlanRow[]> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/plans`, {
    signal: AbortSignal.timeout(10000),
  });
  if (!res.ok) throw await failure(res, 'The filed plans could not be read');
  return cleanDeep(await res.json());
}

/**
 * Dispatches a user-selected data-driven next action into the backend research harness.
 */
export async function dispatchWorkflowAction(
  projectId: string,
  actionId: string
): Promise<Record<string, unknown>> {
  const res = await fetch(`${BACKEND}/api/workflows/${projectId}/action`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ actionId }),
  });
  // A 404 (no live workflow — the usual case after a backend restart) and a 400
  // (unknown action) both parse as JSON, so without this check every rejection
  // was reported to the user as "accepted by the harness".
  if (!res.ok) throw await failure(res, 'The harness rejected that action');
  return cleanDeep(await res.json());
}


export interface SystemStatus {
  status: string;
  /** e.g. "labrynn-backend". Present on every live /health body. */
  service?: string;
  version?: string;
  workspace?: string;
  grpcPort?: number;
  grpcStatus?: string;
  limits?: { maxRamMb: number; maxTimeMin: number; sandboxTimeoutSec: number };
  /** Measured from the machine this backend runs on. Keys are ABSENT rather
   *  than zero when psutil could not read them — a resource readout that
   *  invents a number is worse than one that shows nothing. */
  host?: {
    totalRamMb?: number;
    availableRamMb?: number;
    ramPercent?: number;
    cpuCount?: number;
    cpuPhysical?: number;
    cpuPercent?: number;
    processRamMb?: number;
  };
  model?: {
    provider: string;
    model: string | null;
    configured: boolean;
    source: string;
    reason: string;
    mockFallback: boolean;
    /** The POLICY is `mockFallback`; this is whether a turn has ACTUALLY been
     *  answered by the canned mock. Warn on this one — see mock_has_fired(). */
    isMock?: boolean;
    /** Outcome of the LAST completed turn. `answered: null` means no turn has
     *  run yet — a third state, NOT the same as a failed turn. Recorded in
     *  llm.client.complete, the single entry point, so it covers the dead-key
     *  case where the client CONSTRUCTS fine and only fails at invoke.
     *
     *  OPTIONAL, and it must stay optional: measured against the backend
     *  running on this machine (2026-09-10), `/health.model` carries exactly
     *  provider/model/configured/source/reason/mockFallback/isMock and NO
     *  `lastTurn`. An older harness therefore leaves this undefined, which
     *  means UNKNOWN — never "the last turn failed" and never "it worked". */
    lastTurn?: { answered: boolean | null; source: string; reason: string };
  };
}

/**
 * Reports what the harness is actually configured with. Provider keys and
 * sandbox limits come from backend/.env; the UI reads them, never sets them.
 */
export async function fetchSystemStatusAPI(): Promise<SystemStatus> {
  let res: Response;
  try {
    // 15s, not 4s — the same reasoning `listProjectsAPI` already carries, never
    // applied here. `/health` was MEASURED at 6.37s while the single uvicorn
    // worker was busy, so a 4s budget dropped the reading precisely during a
    // run: the "mock fallback armed" chip vanished exactly when the mock is
    // most likely to fire, and `/settings` said "Backend unreachable" while its
    // own top bar showed live RAM from this same endpoint.
    res = await fetch(`${BACKEND}/health`, { signal: AbortSignal.timeout(15000) });
  } catch (e) {
    // A timeout and a refused connection are different facts and the callers
    // word them differently. `AbortSignal.timeout` rejects with a raw
    // DOMException whose message — "signal timed out" — was being shown to the
    // user as UI copy.
    throw new Error(
      e instanceof DOMException && e.name === 'TimeoutError'
        ? 'The harness did not answer within 15s. It is busy, not necessarily down.'
        : `Could not reach the harness at ${BACKEND}.`
    );
  }
  if (!res.ok) throw new Error(`The harness answered HTTP ${res.status} on /health.`);
  return res.json();
}

/**
 * Generates intelligent Socratic inquiry questions to assist scientist in framing research intent.
 */
export async function fetchSocraticFramingAPI(params: {
  /** Required for the backend to persist the questions it generates. Omitting
   *  it meant the framing was regenerated from scratch on every open. */
  projectId?: string;
  objective: string;
  dataset?: DatasetProfile | null;
  scientistIntuition?: string;
}): Promise<SocraticFraming> {
  const res = await fetch(`${BACKEND}/api/workflows/socratic/framing`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!res.ok) throw await failure(res, 'The framing questions could not be generated');

  return cleanDeep(await res.json());
}

/**
 * Challenges a causal hypothesis by identifying confounders and generating competing explanations.
 */
export async function challengeHypothesisAPI(params: {
  hypothesis: string;
  dataset?: DatasetProfile | null;
}): Promise<HypothesisChallenge> {
  const res = await fetch(`${BACKEND}/api/workflows/socratic/challenge`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!res.ok) throw await failure(res, 'The hypothesis could not be challenged');

  return cleanDeep(await res.json());
}

/**
 * Fetches the living computational research program state for a project workspace.
 */
export async function fetchResearchStateAPI(projectId: string): Promise<ResearchProgramState> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/research-state`);
  // Named status, always: "could not read" and "nothing here" are two different
  // facts and the Brief renders them differently.
  if (!res.ok) throw new Error(`The research state could not be read (HTTP ${res.status}).`);
  return cleanDeep<ResearchProgramState>(await res.json());
}

/**
 * Fetches the 5-Part Research Synthesis Standard for a project workspace.
 */
export async function fetchResearchSynthesisAPI(projectId: string): Promise<ResearchSynthesis> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/synthesis`);
  if (!res.ok) throw new Error(`The synthesis could not be read (HTTP ${res.status}).`);
  // `verifiable_stdout_summary` is raw sandbox output: it carries the machine
  // sentinel and, on a failed run, a traceback. It goes through the same door
  // everything else does.
  return cleanDeep<ResearchSynthesis>(await res.json());
}



/** One anti-hallucination verdict as the backend persisted it. */
export interface GateResultRow {
  id: string;
  findingId: string | null;
  gate: GateResult;
  createdAt: string;
}

/**
 * Verdicts the anti-hallucination gate recorded for this workspace.
 * The run streams them live; this is how the UI can still explain a withheld
 * claim after a reload. Empty list is a legitimate answer (gate never fired).
 */
export async function fetchGateResults(projectId: string): Promise<GateResultRow[]> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/gate-results`);
  if (!res.ok) throw await failure(res, 'The gate verdicts could not be read');
  return cleanDeep(await res.json());
}

// ---------------------------------------------------------------------------
// THE RUN INSPECTOR — persistence, as something a person can open
//
// Everything a run leaves behind was already written durably by an engine, and
// the browser could read exactly two shapes of it: a list of run ids, and
// whichever ONE run `store.latest_run` resolved to. These are the first
// callers `GET /api/runs/inspect` and `GET /api/capabilities` have ever had —
// `grep -rn "api/capabilities" frontend/` found nothing before this, which is
// `BUILD_REACH.md`'s own gap 10: "both routers are JSON with no client".
//
// Every interface below mirrors its payload KEY FOR KEY, and
// `tests/test_a_finished_run_can_be_inspected.py` asserts that against the
// live response rather than against a copy of it.
// ---------------------------------------------------------------------------

/** One node of the run graph, as `graph.Node.to_dict()` emits it. */
export interface RunGraphNode {
  id: string;
  kind: string;
  label: string;
  attrs: Record<string, unknown>;
  first_seen: string | null;
  observations: number;
}

/** One edge. `basis` is what OBSERVED the arrow and is never empty. */
export interface RunGraphEdge {
  source: string;
  target: string;
  kind: string;
  basis: string;
  weight: number | null;
  directed: boolean;
  attrs: Record<string, unknown>;
  caveat: string;
}

/** `run_graph.attest`, plus the two fields that keep it honest on a screen. */
export interface Attestation {
  path: string;
  verdict: string;
  sha256: string | null;
  knownVersions: number;
  recoverable?: boolean;
  nodeId?: string;
  type?: string;
  typeBasis?: string;
  /** ALWAYS false today, and rendered. A sha256 is 64 characters and the
   *  verification gate's identifier pattern stops at 48, so an attestation
   *  passes that gate by being invisible to it. A badge meaning "nothing
   *  looked at this" must not look like one meaning "checked". */
  checkedByGate: boolean;
  checkedByGateNote: string;
}

export interface RunArtifact {
  nodeId: string;
  path: string;
  sha256: string | null;
  bytes: number | null;
  type: string;
  typeBasis: string;
  preserved: boolean;
  preserveSkipped: string;
  current: Attestation;
}

/** What this run said it would measure and did not, with the harness's own
 *  reason. `reason: "unexplained"` is the only one that is the RUN's fault. */
export interface RunObligation {
  planStep: number | null;
  action: string | null;
  reason: string | null;
  purpose: string;
  detail: string;
}

export interface RunReplayStep {
  tool: string;
  capability: string;
  replayable: boolean;
  reason: string;
}

export interface RunReplay {
  pipelineId: string;
  pipelineRunUrl: string;
  pipelineNote: string;
  restoreUrl: string;
  steps: RunReplayStep[];
  note: string;
}

/** The run row, WITHOUT its state blob — that field carries every step's
 *  generated source and the route does not serve it. */
export interface RunRow {
  id: string;
  projectId: string;
  status: string;
  objective: string;
  error: string | null;
  startedAt: string | null;
  finishedAt: string | null;
}

export interface RunGraph {
  nodes: RunGraphNode[];
  edges: RunGraphEdge[];
  nodeCount: number;
  edgeCount: number;
  truncated: boolean;
  /** The LEGEND, from `run_graph`'s own frozensets. A hand-written list in the
   *  client is a second copy that goes stale on a thirteenth node kind. */
  nodeKinds: string[];
  edgeKinds: string[];
}

/** What the anti-hallucination ledger admitted a step's output AS. */
export interface RunEvidenceRow {
  nodeId: string;
  step: number | null;
  tool: string | null;
  kind: string;
}

export interface RunFailedStep {
  nodeId: string;
  step: number | null;
  tool: string | null;
  errorClass: string;
}

/** A file this run touched whose bytes no longer match what it recorded. */
export interface RunUnattested {
  path: string;
  verdict: string;
  recoverable: boolean;
}

export interface RunFailures {
  steps: RunFailedStep[];
  blockedBy: unknown[];
  runError: string | null;
  stoppedReason: string;
  unattested: RunUnattested[];
}

/** WHAT THE ASK COMMITTED TO, filed BEFORE any tool ran.
 *
 *  `objective.ObjectiveContract.to_dict()`. `parsed: false` is not an error: it
 *  is a run with no provider for the extraction, and the single UNCHECKED row
 *  that follows from it is the honest reading, not a pass. */
export interface ObjectiveConstraint {
  field: string;
  op: string;
  value: string;
  /** `filter` | `exclusion` | `timeframe`. */
  kind: string;
}

export interface ObjectiveContract {
  question: string;
  answerType: string;
  subjects: string[];
  aggregation: string;
  /** How the answer is picked out of the column: `min` | `max` | `none`.
   *  Paired with `measure`, and the pair is what makes group-then-select
   *  decidable -- "lowest fee" is select=min/measure=none and a minimum is an
   *  ELEMENT of its column, while "lowest AVERAGE fee" is select=min with
   *  measure=mean and is not. */
  select: string;
  /** The per-group measure the question fixed, or `none` if it fixed one
   *  explicitly. `none` and absent are DIFFERENT facts and the contract keeps
   *  them apart, the same way it keeps two UNCHECKED kinds apart. */
  measure: string;
  unit: string;
  outputFormat: string;
  constraints: ObjectiveConstraint[];
  grouping: string[];
  parsed: boolean;
  notes: string[];
}

/** One slot, and what the harness could say about it.
 *
 *  `status` is `satisfied` | `violated` | `unchecked`, and the third is
 *  FIRST-CLASS — it is never folded into the first. A contract reporting seven
 *  greens on three real checks would look better and say less. */
export interface ObjectiveSlotCheck {
  slot: string;
  status: string;
  detail: string;
}

/** ONE CITE, AND THE THREE TIERS OF TRUST IN IT, WHICH ARE NOT THE SAME CLAIM.
 *
 *    grounded      the HARNESS re-read the cited observation and the value is in it
 *    slotDeclared  the MODEL says this value answers this slot
 *    slotVerified  a stronger matcher confirms it — **always null today**
 *
 *  They must not be rendered as one badge. A real, traceable, gate-certified
 *  figure that answered a different question is what this exists to make
 *  visible; collapsing the second into the third is how that happened. */
export interface DeclaredBinding {
  slot: string;
  ref: string;
  value: string;
  refResolved: boolean;
  evidenceKind: string | null;
  grounded: boolean;
  slotDeclared: boolean;
  slotVerified: boolean | null;
  /** Whether the contract names a field this slot reaches. A DIAGNOSTIC with a
   *  known false negative — the covering rule needs words of a few characters
   *  and a short field name reads as absent. `checkNote` carries the floor,
   *  read from the engine. Never rendered as "the answer is wrong". */
  slotInContract: boolean | null;
  notes: string[];
}

export interface DeclaredBindings {
  cites: DeclaredBinding[];
  unansweredSlots: string[];
  /** Contract fields no cite reached. `null` where no contract was filed —
   *  "nothing was uncited" and "nothing was checkable" are different answers. */
  uncitedContractFields: string[] | null;
  groundedCount: number;
  citeCount: number;
}

/** Does this answer the QUESTION — as distinct from "is this number real",
 *  which `claims` already answers. Wave 4 items 2, 3 and 16. */
export interface RunRelevance {
  /** WHICH RECORD ANSWERED: `"state"`, `"output-node"`, or `""` for neither.
   *
   *  Two carriers hold this fact and they do not cover the same runs.
   *  `state.objectiveContract` is written only by `api/workflows.py`, so it
   *  exists for API-driven runs; the run-graph output node is written on every
   *  path, which is the only reason a BENCHMARK run has a contract to show at
   *  all — measured, every one of them filed `state.objective` as a plain
   *  string and this panel saw nothing.
   *
   *  Published rather than inferred, because "absent everywhere", "filed by
   *  the API" and "filed by the graph" are three different facts and a reader
   *  that cannot tell them apart reads a benchmark run's silence as the run
   *  having filed nothing. */
  filedBy: string;
  contract: ObjectiveContract | null;
  checks: ObjectiveSlotCheck[];
  violations: string[];
  bindings: DeclaredBindings | null;
  /** Tiers no binding in this run carries a value for, with the reason —
   *  derived from the rows, exactly like `unwrittenNodeKinds`, so it stops
   *  being sent the moment anything writes one. */
  unverifiedTiers: Record<string, string>;
  /** Why a violated slot is a FINDING and not a verdict. */
  checkNote: string;
  /** Why this section is empty, when it is. */
  note: string;
}

export interface RunInspection {
  run: RunRow;
  answer: string;
  status: string;
  graph: RunGraph;
  steps: InvestigationStep[];
  artifacts: RunArtifact[];
  evidence: RunEvidenceRow[];
  /** Why the list above can be empty on a run that grounded every step. The
   *  loop writes the graph node before it assigns the grounding kind and node
   *  attrs are written once — so the kind lands in the steps table and not in
   *  the graph. Reported rather than repaired from the second table. */
  evidenceNote: string;
  claims: GateResultRow[];
  claimNodes: RunGraphNode[];
  evidenceNodes: RunGraphNode[];
  unwrittenNodeKinds: Record<string, string>;
  obligations: RunObligation[];
  relevance: RunRelevance;
  failures: RunFailures;
  replay: RunReplay;
}

/** One finished run, opened. */
export async function fetchRunInspection(
  projectId: string,
  runId: string
): Promise<RunInspection> {
  const url = `${BACKEND}/api/runs/inspect?projectId=${encodeURIComponent(
    projectId
  )}&runId=${encodeURIComponent(runId)}`;
  const res = await fetch(url);
  if (!res.ok) throw await failure(res, 'That run could not be opened');
  // Through the same door everything else goes through: a step's observation
  // is raw tool output and can carry a traceback.
  return cleanDeep<RunInspection>(await res.json());
}

/** Runs this workspace has had, newest first. Ids and counts only — the state
 *  blob is deliberately not served by that route. */
export interface RunSummary {
  id: string;
  projectId: string;
  status: string;
  objective: string;
  error: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  stepCount: number;
  findingCount: number;
}

export async function fetchRuns(projectId: string): Promise<RunSummary[]> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/runs`);
  if (!res.ok) throw await failure(res, 'The run list could not be read');
  return cleanDeep(await res.json());
}

// -- item 11: the reachability audit, live ---------------------------------

export interface CapabilityRow {
  id: string;
  summary: string;
  useWhen: string;
  avoidWhen: string;
  evidence: string;
  grounds: string[];
  outputType: string;
  replayable: boolean;
  /** Can the ENVIRONMENT run it. */
  available: boolean;
  reason: string;
  /** Can a RUN reach it. A different question, and the one that was never
   *  asked: a capability with a fine environment and no route reads
   *  `available: true` and is unreachable in the product. */
  agentTool: string;
  reachable: boolean;
  unreachableBecause: string;
  unreachableReason: string;
  [extra: string]: unknown;
}

/** UNREACHABLE ENGINES, counted over the whole registry and never over the
 *  page — a shortlist reporting "0 unreachable" out of five rows would answer
 *  a question about the system with a fact about the page. */
export interface CapabilityReachability {
  reachable: number;
  unreachable: number;
  unreachableDetail: Record<string, unknown>[];
  byReason: Record<string, string[]>;
  asOf: string;
  /** The limit of the answer, ON the answer. This is computed outside a live
   *  turn, so it reads two of the three reachability sources and therefore
   *  UNDER-states reachability rather than over-stating it. */
  ceiling: string;
}

export interface CapabilityReport {
  selectedFor: string;
  ranked: boolean;
  selectedNext: string;
  total: number;
  returned: number;
  capabilities: CapabilityRow[];
  reachability: CapabilityReachability;
  moat: Record<string, unknown>;
  environment: Record<string, unknown>;
}

/**
 * What Labrynn can do, and what it cannot get to — from the registry, not from
 * a prompt. `goal` turns the list into the deterministic shortlist for it and
 * names the selection; no model is involved on either path.
 */
export async function fetchCapabilities(opts?: {
  goal?: string;
  projectId?: string;
  datasetPath?: string;
}): Promise<CapabilityReport> {
  const q = new URLSearchParams();
  if (opts?.goal) q.set('goal', opts.goal);
  if (opts?.projectId) q.set('projectId', opts.projectId);
  if (opts?.datasetPath) q.set('datasetPath', opts.datasetPath);
  const res = await fetch(`${BACKEND}/api/capabilities${q.size ? `?${q}` : ''}`);
  if (!res.ok) throw await failure(res, 'The capability registry could not be read');
  return cleanDeep(await res.json());
}

/** A signal in ANOTHER workspace that reads one of this workspace's signals. */
export interface SignalDependent {
  slug: string;
  dependsOn: string;
  projectId: string;
}

/**
 * What deleting this workspace would break ELSEWHERE.
 *
 * `GET /api/projects/{id}/signals/dependents` has existed with ZERO callers, so
 * `store.delete_project` retracted downstream signals in other workspaces with
 * no forewarning at all. The delete rule is absolute — a workspace takes its
 * pipelines, models and signals with it — but doing it silently is not.
 *
 * Never throws: this is a warning on a confirmation dialog, and a dialog that
 * cannot open because a warning lookup failed is worse than one that says so.
 * `warning: null` means WE DO NOT KNOW, which the dialog says out loud rather
 * than rendering as "nothing depends on this".
 */
export async function fetchSignalDependentsAPI(
  projectId: string
): Promise<{ dependents: SignalDependent[]; warning: string | null }> {
  try {
    const res = await fetch(`${BACKEND}/api/projects/${projectId}/signals/dependents`, {
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) return { dependents: [], warning: null };
    const body = await res.json();
    return { dependents: body.dependents ?? [], warning: body.warning ?? '' };
  } catch {
    return { dependents: [], warning: null };
  }
}

/**
 * Permanently deletes a workspace and everything persisted under it.
 */
export async function deleteProjectAPI(projectId: string): Promise<void> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}`, {
    method: 'DELETE',
  });
  // 404 means it was never persisted server-side (local-only workspace) — that
  // is not an error for the caller, who just wants it gone.
  if (!res.ok && res.status !== 404) {
    throw await failure(res, 'The workspace could not be deleted');
  }
}

/** One persisted transcript row. The SQLite `messages` table is the single
 *  source of truth for the conversation — React state is a cache of it. */
export interface ChatMessage {
  id: string;
  projectId: string;
  role: 'user' | 'agent' | 'system';
  content: string;
  stepId: string | null;
  createdAt: string;
  /** The gate verdict for an agent reply. Absent when the gate could not run,
   *  which is never a pass -- render no badge rather than a green one. */
  gate?: GateResult | null;
  /** Source candidates offered with this reply. NOT sent today: the chat
   *  response carries `offered` and the messages table has no column for it, so
   *  the client caches them instead. Read here so the moment the backend does
   *  persist them, the server's copy wins with no further change. */
  offered?: SourceCandidate[] | null;
  /** Whether THIS answer could be verified: `measured` | `unverified` |
   *  `not_attempted`, decided server-side by `converse.conclusion` from what
   *  the run recorded.
   *
   *  ABSENT IS NOT A VERDICT. `null` on a turn written before the column
   *  existed, and it must render as NO badge -- "nothing recorded" and "not
   *  verified" are the two facts this field exists to keep apart, which is the
   *  whole point of it. */
  conclusion?: string | null;
}

export async function listProjectsAPI(): Promise<Project[]> {
  // 15s, not 4s. While a run holds the single uvicorn worker this endpoint has
  // been measured at 6-19s, and a timeout here is indistinguishable on screen
  // from "you have no workspaces" — the exact confusion this codebase keeps
  // producing. Waiting is the honest answer; a blank product is not.
  const res = await fetch(`${BACKEND}/api/projects`, {
    signal: AbortSignal.timeout(15000),
  });
  // The status is part of the message: a 500 here escapes CORSMiddleware, so
  // the console blames CORS and the reader hunts a phantom. Saying "HTTP 500"
  // on screen is what points them at the real fault.
  if (!res.ok) throw new Error(`the harness answered HTTP ${res.status}`);
  return res.json();
}

export async function listMessagesAPI(projectId: string): Promise<ChatMessage[]> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/messages`);
  if (!res.ok) return [];
  return cleanDeep(await res.json());
}

export async function appendMessageAPI(
  projectId: string,
  role: ChatMessage['role'],
  content: string,
  stepId?: string
): Promise<ChatMessage | null> {
  try {
    const res = await fetch(`${BACKEND}/api/projects/${projectId}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ role, content, stepId: stepId ?? null }),
    });
    return res.ok ? cleanDeep(await res.json()) : null;
  } catch {
    // A failed transcript write must not block the investigation itself.
    return null;
  }
}

/** Creates a workspace server-side so it is persisted and deletable. */
export async function createProjectAPI(name: string, objective = ''): Promise<Project> {
  const res = await fetch(`${BACKEND}/api/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, description: '', objective }),
  });
  if (!res.ok) throw await failure(res, 'The workspace could not be created');
  return res.json();
}

/** What the understanding engine decided about one turn.
 *
 * Audited field-by-field against a live `POST /chat` body. `reply` used to be
 * declared here and the server has never sent it inside `understanding` — it is
 * top-level — while nine fields it DOES send were undeclared, `degradedNote`
 * among them. That one is the reason this type mattered: it is the harness
 * saying "I could not reach my model for this turn", and with no declaration
 * nothing could read it, so a degraded answer looked exactly like a real one. */
export interface Understanding {
  restatement: string;
  userGoal: string;
  responseKind: 'converse' | 'advise' | 'inspect' | 'analyse' | 'operate' | 'clarify' | string;
  reasoning: string;
  needsDataset: boolean;
  topics: string[];
  clarifyingQuestion: string | null;
  /** Null on a healthy turn. A SENTENCE when the model was unreachable and the
   *  turn was answered without it — the one thing that must never be silent. */
  degradedNote?: string | null;
  intents?: { kind: string; ask: string }[];
  durableFacts?: unknown[];
  isSmallTalk?: boolean;
  asksToExportPipeline?: boolean;
  asksToFetchData?: boolean;
  needsTimeDimension?: boolean;
  protectedAttributeUse?: string;
  usesProtectedAttribute?: boolean;
  /** Null when nothing was measured; `method: 'unavailable'` travels with it. */
  confidence: number | null;
  method: 'model' | 'heuristic' | 'unavailable' | string;
  needsAnalysis: boolean;
}

/** A refusal with a named rule, or permission. Both `boundary` (what Labrynn
 *  will not do) and `ethics` (what it will not do with these columns) use it.
 *  The backend also copies the refusal into `reply`, which is why this went
 *  unnoticed: the sentence rendered, the fact that it was a RULED refusal did
 *  not. */
export interface Refusal {
  allowed: boolean;
  rule: string | null;
  message: string | null;
  /** Ethics only: the question as asked, and the protected columns it named. */
  question?: string | null;
  columns?: string[];
}

export interface PlanStep {
  action: string;
  purpose: string;
  detail: string;
}

export interface AgentPlan {
  objective: string;
  approach: string;
  steps: PlanStep[];
  hypotheses: { claim: string; falsifier: string }[];
  rivalExplanations: string[];
  risks: string[];
  successCriteria: string;
  method: 'model' | 'deterministic';
}

/** A question the user answers by CHOOSING, when a turn was too
 *  underdetermined to act on. Validated server-side by `engines/clarify`
 *  before it is sent: 2-4 options that lead to genuinely different work, and a
 *  stated reason the harness could not decide alone.
 *
 *  `allowsOther` is always true and is sent explicitly rather than assumed, so
 *  a client cannot omit the free-text box by not knowing about it. A fixed
 *  option list is a claim that the options are exhaustive, and it never is. */
export interface ClarifyQuestion {
  id: string;
  question: string;
  /** A 1-2 word tag for the chip beside the question. */
  header: string;
  /** What the harness could not determine on its own. Rendered: without it the
   *  user cannot tell whether answering will change anything. */
  because: string;
  multiSelect: boolean;
  options: { label: string; description: string }[];
  allowsOther: boolean;
}

/** A table the HARNESS derived from measured output — never written by the
 *  model. `engines/artifacts` reads the `<<<LABRYNN_RESULT>>>` blocks a sandbox
 *  script printed, which is the channel the harness already re-derives from the
 *  raw file independently, so a number here has been measured twice by
 *  construction.
 *
 *  Drive the render entirely off `columns`. There are two varieties today — a
 *  coefficient table and an association table — and they differ only in their
 *  columns, so special-casing the title would make a third variety a code
 *  change instead of a data change.
 *
 *  Any row value may be null. Null is "not measured" and renders as an em dash,
 *  never as 0. */
/** Where a reply's figures go.
 *
 *  The reference design interleaves them: prose, then the coefficient table,
 *  then the paragraph that reads it, then the chart, then the caveat. Rendering
 *  every artefact in a heap after the reply loses that — the sentence that
 *  explains a figure ends up above all of them, pointing at nothing in
 *  particular.
 *
 *  So a reply may place a figure with `[[figure 1]]`, one-based, in derivation
 *  order. Four rules, and each one is a claim about honesty rather than layout:
 *
 *  - A marker naming a figure that does not exist renders NOTHING, and the
 *    marker text never reaches the page. The model can ask for a figure it did
 *    not measure; it cannot thereby put a gap, a placeholder, or a raw
 *    `[[figure 4]]` in front of the reader.
 *  - A figure nobody referenced is appended after the prose. A measurement the
 *    harness derived is never hidden by the model forgetting to mention it —
 *    which would let a reply quietly drop the evidence that disagrees with it.
 *  - A figure referenced twice is drawn once, at the first mention. The same
 *    measurement appearing twice reads as two measurements.
 *  - Markers are stripped from the prose either way, so a reply that predates
 *    this convention, or one that over-marks, still reads correctly.
 */
export type FigureSegment = { kind: 'text'; text: string } | { kind: 'figure'; index: number };

const FIGURE_MARKER = /\[\[\s*(?:figure|fig)\s*:?\s*(\d+)\s*\]\]/gi;

export function splitFigures(text: string, available: number): FigureSegment[] {
  const out: FigureSegment[] = [];
  const placed = new Set<number>();
  let cursor = 0;

  // `matchAll` rather than a stateful `exec` loop: FIGURE_MARKER is a module
  // constant with the `g` flag, and `lastIndex` on a shared regex is how the
  // second call to a function like this silently starts halfway through.
  for (const m of (text || '').matchAll(FIGURE_MARKER)) {
    const at = m.index ?? 0;
    const one = Number(m[1]);
    const idx = one - 1;
    const before = (text || '').slice(cursor, at);
    cursor = at + m[0].length;

    if (before) out.push({ kind: 'text', text: before });
    // Out of range, or already drawn: the marker is consumed and nothing is
    // emitted for it.
    if (idx >= 0 && idx < available && !placed.has(idx)) {
      placed.add(idx);
      out.push({ kind: 'figure', index: idx });
    }
  }

  const tail = (text || '').slice(cursor);
  if (tail) out.push({ kind: 'text', text: tail });

  for (let i = 0; i < available; i += 1) {
    if (!placed.has(i)) out.push({ kind: 'figure', index: i });
  }
  return out;
}

/** A chart artefact, and the union the wire actually carries.
 *
 *  `artifacts` was typed `ResultArtifact[]`, and `ResultArtifact.kind` is the
 *  literal `'table'` — so the wire type asserted that every artefact is a
 *  table while the server was free to send a chart. `ChatPanel` widened it
 *  again locally, which made the union TWO enumerations that were already
 *  disagreeing: nothing in the type system connected them, and `tsc` passed
 *  because the narrower one was never contradicted on this side.
 *
 *  `BarChartData` is imported rather than restated. The import is type-only
 *  and erased, so it costs no runtime coupling, and it means the renderer's
 *  contract and the wire's contract cannot drift — which is the whole reason
 *  the chart could not be sent in the first place. */
export type ChartArtifact = {
  kind: 'chart';
  /** Persisted step that produced this figure. The matching transcript row
   *  carries the same `stepId`, so a reload can put the chart back under the
   *  answer that delivered it instead of under whichever answer is newest. */
  sourceStepId?: string;
} & BarChartData;

export type Artefact = ResultArtifact | ChartArtifact;

export interface ResultArtifact {
  kind: 'table';
  title: string;
  /** True when a run produced these figures. On the artefact rather than
   *  implied by its existence, because a projected figure is a real case and
   *  the two are coloured differently. */
  measured: boolean;
  columns: {
    key: string;
    label: string;
    align: 'left' | 'right';
    kind: 'text' | 'number' | 'effect';
  }[];
  rows: Record<string, string | number | null>[];
  /** What full bar width MEANS: the largest absolute value in this table.
   *  Published rather than left to the renderer, because a bar scaled to
   *  something the reader cannot see is a magnitude they cannot check. */
  effectScale: number;
  footer: { label: string; value: string }[];
}

export interface ChatResult {
  projectId: string;
  understanding: Understanding;
  plan: AgentPlan | null;
  planId: string | null;
  /** GateResult for `reply`. null means the gate could not run: not a pass. */
  gate: GateResult | null;
  reply: string | null;
  messages: ChatMessage[];
  shouldInvestigate: boolean;
  /** Tables this project's MEASURED output supports. Empty on most turns and
   *  empty is the common case — 2 of 182 live projects support one — so
   *  rendering nothing must be the natural path rather than an edge case. */
  artifacts?: Artefact[];
  /** What each reference resolved to, and which resolved to NOTHING.
   *
   *  `missing` is a result, not an error: a reply about a different model
   *  reads exactly like a reply about the one the user named, so an
   *  unresolved reference has to be visible. */
  resources?: {
    found: ResourceRow[];
    missing: { kind: string; ref: string }[];
  };
  /** Null on most turns, and null means NOTHING BLOCKED the turn -- not "no
   *  question". The prose form is already inside `reply`, so a client that
   *  ignores this loses the buttons and not the question. */
  clarify?: ClarifyQuestion | null;
  /** Set when the model offered a choice and the server REFUSED it: an option
   *  naming a column the data lacks, no stated blocker, an "Other" it wrote
   *  itself. Surfaced so a model repeatedly failing the contract is visible. */
  clarifyRefused?: string | null;
  /** Sources Labrynn PROBED but has not downloaded. The user decides. Null on
   *  every turn that was not an acquisition turn. */
  offered: SourceCandidate[] | null;
  /** Labrynn declined the request itself. `rule` names which rule. */
  boundary?: Refusal | null;
  /** Labrynn declined this USE of these columns. `columns` names them. */
  ethics?: Refusal | null;
  /** What the dataset scan found before the turn ran. */
  screening?: {
    profiled: boolean;
    protected: string[];
    identifiers: string[];
    unknownColumns: number;
    anySensitive: boolean;
  } | null;
  /** The reply, already split into the parts it was assembled from. */
  parts?: { kind: string; text: string }[];
  /** Declared so a reader of this file knows they exist and are deliberately
   *  not rendered: `style` is the tone sampler, `memory` the durable-fact
   *  ledger, `context` the prompt-budget accounting, `sources` the @-reference
   *  resolution. All four are instrumentation, none is an answer. */
  style?: Record<string, number | boolean>;
  memory?: { projectId: string; facts: unknown[]; live: number; retracted: unknown[] };
  context?: Record<string, number | boolean>;
  sources?: { resolved: unknown[]; unresolved: unknown[] };
}

export async function fetchMessagesAPI(projectId: string): Promise<ChatMessage[]> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/messages`);
  if (!res.ok) throw await failure(res, 'The transcript could not be loaded');
  return cleanDeep(await res.json());
}

/** Measured figures for the transcript, including earlier chart turns. */
export async function fetchArtifactsAPI(projectId: string): Promise<Artefact[]> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/artifacts/history`);
  if (!res.ok) throw await failure(res, 'The workspace figures could not be loaded');
  return cleanDeep(await res.json()).artifacts ?? [];
}

/** One thing the composer's `/` picker attached to a turn.
 *
 *  Structured rather than parsed out of the prose. `@name` works for a
 *  filename because a filename has an extension to match on; a model id has
 *  nothing distinguishing it from an ordinary word, so a regex over the
 *  message would either miss it or claim words that are not references. */
export interface ResourceRef {
  kind: 'dataset' | 'model' | 'pipeline';
  ref: string;
}

/** Switch a workspace between build and execute.
 *
 *  Server-side state, not a UI flag. Execute mode's promise is that the agent
 *  does not take part, and the refusal lives at the route — the one other
 *  guarantee of this shape in the product, the composer disabled during a
 *  run, is enforced by client state alone and the server accepts a mid-run
 *  POST quite happily. */
export async function setProjectModeAPI(
  projectId: string,
  mode: 'build' | 'execute'
): Promise<void> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/mode`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode }),
  });
  if (!res.ok) throw await failure(res, 'The mode could not be changed');
}

/** What this ONE turn is for. Per turn, not per workspace -- the real shape is
 *  "talk this one through, then run the next one", and a sticky switch makes
 *  forgetting to flip it back a silent behaviour change.
 *
 *  NOT `setProjectModeAPI`'s 'build' | 'execute'. That is a different field at
 *  a different scope, and there 'execute' means THE AGENT DOES NOT TAKE PART --
 *  the opposite of what the word suggests here. Two scopes, two vocabularies,
 *  and the collision is why no 'execute' turn mode exists.
 *
 *  Omit it for today's behaviour. */
export type ChatTurnMode = 'discuss' | 'plan';

export async function sendChatAPI(
  projectId: string,
  message: string,
  resources: ResourceRef[] = [],
  mode?: ChatTurnMode,
  /** The clarify question this message answers, when it answers one.
   *
   *  The client is the only party that knows this for a FREE-TEXT answer: an
   *  "Other" reply is by construction not one of the offered labels, so the
   *  server cannot tell it from a new ask and refuses to resume on it. The id
   *  is what makes it tellable. A clicked option needs none of this — it
   *  already matches a label — so omitting the argument keeps today's bytes. */
  answersClarify?: string
): Promise<ChatResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // The conditionals are load-bearing: an unset field must put the SAME BYTES
    // on the wire as before it existed, which is what the default-path test on
    // the server asserts.
    body: JSON.stringify({
      message,
      resources,
      ...(mode ? { mode } : {}),
      ...(answersClarify ? { answersClarify } : {}),
    }),
  });
  if (!res.ok) throw await failure(res, 'The harness could not answer that message');
  // The transcript is the product's primary surface and was the one boundary in
  // this file with no `cleanDeep` on it, so a plain-prose traceback in `reply`
  // — no fence, no backticks, `df = pd.read_csv(path)` and the host temp path
  // included — rendered verbatim in the conversation.
  return cleanDeep(await res.json());
}


/** Where a fetched file came from. Recorded at download, never remembered. */
export interface Provenance {
  url: string;
  fetchedAt: string;
  sizeBytes: number;
  sha256: string;
  contentType: string;
  /** Empty means UNKNOWN, never permissive. Populated only if the publisher
   *  sent a licence header — most do not. */
  licence?: string | null;
  /** The two facts kept apart: `licence: ""` with `licenceKnown: false` is
   *  "nobody said", which is not the same as "no restrictions". */
  licenceKnown?: boolean;
}

/** A source Labrynn found and probed. Not a source until it is fetched. */
export interface SourceCandidate {
  url: string;
  title: string;
  why: string;
  /** Sent as `false` on every candidate in every live response measured,
   *  including ones whose probe plainly succeeded — the backend never sets it.
   *  The REAL probe result is `error`: empty means the link answered. Nothing
   *  reads this field, deliberately, because a boolean that is always false
   *  cannot be told apart from a boolean that means "not verified". */
  verified: boolean;
  /** Non-empty when the probe failed. This candidate cannot be approved. */
  error: string;
  provenance: Provenance | null;
  profile: Record<string, unknown>;
}

export interface FetchSourcesResult {
  attached: SourceCandidate[];
  failed: SourceCandidate[];
  resumePrompt?: string;
}

export interface DeliveryTask {
  id: string;
  ask: string;
  proof: string;
  status: 'open' | 'delivered';
  evidenceId: string | null;
  reason: string;
  requestMessageId: string;
  followUps: string[];
}

export interface DeliveryTasksResult {
  tasks: DeliveryTask[];
  open: DeliveryTask[];
  delivered: DeliveryTask[];
  current: DeliveryTask | null;
  upcoming: DeliveryTask[];
}

export async function fetchDeliveryTasksAPI(projectId: string): Promise<DeliveryTasksResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/deliverables`);
  if (!res.ok) throw await failure(res, 'The delivery task list could not be loaded');
  return cleanDeep(await res.json());
}

/**
 * Download, parse and attach the links the USER approved.
 *
 * Also the path for a link the user pasted themselves — the endpoint does not
 * distinguish, and neither should the UI: both mean "fetch exactly this".
 */
export async function fetchApprovedSourcesAPI(
  projectId: string,
  urls: string[]
): Promise<FetchSourcesResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/sources/fetch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ urls }),
  });
  if (!res.ok) throw await failure(res, 'Those links could not be fetched');
  return cleanDeep(await res.json());
}

export interface SavedPipeline {
  pipelineId: string;
  version: number;
  projectId: string;
  projectName: string | null;
  name: string;
  /** `bindings` is on the wire and was not declared. It names which argument
   *  the dataset is bound to, and the FIRST live pipeline has `args: {}` with
   *  `bindings: ["DATASET"]` — so the only meaningful fact about that step was
   *  the undeclared one. */
  steps: {
    capability?: string;
    args?: Record<string, unknown>;
    label?: string;
    bindings?: string[];
    nodeId?: string | null;
    nodeKind?: string | null;
    needs?: string[];
  }[];
  createdAt: string;
}

/** One model experiment as `GET /api/models` actually returns it.
 *
 * The home panel read `cvScore`, which the API has never sent — so every saved
 * model rendered with its score missing and a status word in its place. These
 * names are taken from the live response, not from the old guess. */
export interface SavedModel {
  id: string;
  name: string;
  algorithm: string;
  featuresUsed?: number;
  actualRamMb?: number;
  actualTimeSec?: number;
  /** e.g. "D2 log-loss skill vs. class prior (5-fold StratifiedKFold CV)" —
   *  the metric is part of the number and is never shown without it. */
  metricName?: string;
  metricScore?: number | null;
  isFeasible?: boolean;
  rejectionReason?: string | null;
  status?: string;
  estimatedRamMb?: number;
  estimatedTimeSec?: number;
  projectId: string;
  projectName: string | null;
  // THE FIVE REPRODUCIBILITY FACTS. The comment here previously said they were
  // "NOT SENT, so no longer declared … the keys are exactly the fifteen above",
  // citing a diff against a live response. That was wrong, and being wrong in a
  // comment that cites its own measurement is the worst version of it: the next
  // reader has no reason to re-check.
  //
  // Measured against a live `GET /api/models` (50 rows): all five are present
  // on 30 of them — `seed: 42`, `splitter: "StratifiedKFold"`,
  // `sklearnVersion: "1.9.0"`, `targetColumn` ("churned"/"churn"/"returned"),
  // `scoreable` (bool). `cleanDeep` passes them through; only this interface
  // dropped them, so five facts the server was sending were unreachable by
  // every component.
  //
  // Optional because 30 of 50, not 50 of 50 — the older rows predate them.
  // Absent means "this run did not record it", which is a different fact from
  // "the harness does not know it", and the models page renders the two
  // differently.
  /** The RNG seed the fit used. Absent on runs that did not record one. */
  seed?: number | null;
  /** The cross-validation splitter by name, e.g. "StratifiedKFold". */
  splitter?: string | null;
  /** The scikit-learn version that produced the score. */
  sklearnVersion?: string | null;
  /** The column that was predicted. Names the column only, not its balance. */
  targetColumn?: string | null;
  /** Whether the persisted artefact can score new data. */
  scoreable?: boolean | null;

  /** WHAT THE MODEL TAKES AND WHAT IT GIVES BACK — the contract.
   *
   *  Optional for the same reason the five reproducibility facts above are:
   *  only a row with a persisted artefact carries them, and absent means "this
   *  run did not record it", which the page renders differently from "the
   *  harness does not know it".
   *
   *  Declared here because they were ALREADY crossing the API and being
   *  dropped at this boundary — the identical defect the comment above
   *  describes fixing for `seed`/`splitter`/`sklearnVersion`/`targetColumn`/
   *  `scoreable`: five fields the server sent and the client discarded because
   *  nothing here named them. It then happened again, immediately, to the next
   *  five. `test_model_contract.py` pins the two lists against each other so
   *  there cannot be a third time. */
  featureOrder?: string[] | null;
  numericFeatures?: string[] | null;
  categoricalFeatures?: string[] | null;
  /** Label -> encoded value, for a classifier. Absent for a regressor. */
  classEncoding?: Record<string, unknown> | null;
  /** What a prediction IS: dtype, label order, and whether probabilities are
   *  available. `task` plus `classEncoding` was the ENTIRE output contract
   *  before this, which is not enough to call a model with. */
  outputShape?: Record<string, unknown> | null;
  //
  // DELIBERATELY NOT DECLARED, though `GET /api/models` has been seen sending
  // them: `code`, `trainingScript`, `note`, `trace`, `artifactPath`. They are
  // generated source, a traceback and a host path. Naming them here is the
  // first step to rendering them; the same allow-list discipline `cleanStep`
  // applies to steps applies to this type. (The leak is on the SERVER side and
  // is reported as such — this side simply refuses to have a name for it.)
}

/**
 * A list that can distinguish "nothing saved" from "could not ask".
 *
 * These two used to `catch { return [] }`, so a 500 and an empty table rendered
 * the same encouraging empty state. That is the recurring bug in this codebase:
 * one message for two facts the user would act on differently.
 */
export interface Listing<T> {
  rows: T[];
  error: string | null;
}

async function listing<T>(url: string, what: string): Promise<Listing<T>> {
  try {
    // 10s: on a cold start 4s raced the dev compile and reported two lists that
    // answered in 0.22s as "did not answer in time".
    const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) return { rows: [], error: `${what} could not be read (HTTP ${res.status}).` };
    return { rows: await res.json(), error: null };
  } catch (e) {
    return {
      rows: [],
      error:
        e instanceof Error && e.name === 'TimeoutError'
          ? `${what} did not answer in time.`
          : `${what} could not be reached — is the backend running on ${BACKEND}?`,
    };
  }
}

/** One thing an investigation left behind, as `GET /api/resources` returns it.
 *
 *  An investigation is a conversation that PRODUCES resources: a dataset it
 *  wrote or fetched, a model it trained, a pipeline it saved. Before this
 *  there was nothing for a later conversation to point at — a dataset was a
 *  path, a model was a row you could not score with, a pipeline was bound to
 *  one file.
 *
 *  `origin` is the one judgement the server makes, and it makes it from
 *  recorded facts: `written` (a step named this file as its output),
 *  `fetched` (`acquire` recorded a URL and the licence the publisher
 *  declared), or `uploaded` (neither — the user put it here). A file whose
 *  record cannot be read comes back `uploaded`, which under-claims on
 *  purpose: the alternative is telling a researcher Labrynn produced a file it
 *  merely found on disk. */
export interface ResourceRow {
  kind: 'dataset' | 'model' | 'pipeline';
  /** What a reference RESOLVES TO — workspace-relative for a dataset, the
   *  stored id for a model or pipeline. Never an absolute path. */
  ref: string;
  name: string;
  projectId: string;
  projectName: string;
  createdAt: string;
  origin: '' | 'written' | 'fetched' | 'uploaded';
  /** Empty `origin` on a dataset means "not classified", which is different
   *  from "uploaded" and must not render the same. */
  originKnown: boolean;
  producedByRunId: string;
  produced: boolean;
  detail: Record<string, unknown>;
}

export interface ResourceIndex {
  rows: ResourceRow[];
  /** The kinds THIS build serves. Read rather than hardcoded, so a picker
   *  cannot offer a kind the engine has dropped. */
  kinds: string[];
  counts: Record<string, number>;
  error: string | null;
}

export async function fetchResourcesAPI(opts?: {
  kinds?: string[];
  projectId?: string;
  /** Datasets only. `false` returns uploads too, labelled. */
  produced?: boolean;
}): Promise<ResourceIndex> {
  const q = new URLSearchParams();
  if (opts?.kinds?.length) q.set('kind', opts.kinds.join(','));
  if (opts?.projectId) q.set('projectId', opts.projectId);
  if (opts?.produced === false) q.set('produced', 'false');
  const url = `${BACKEND}/api/resources${q.size ? `?${q}` : ''}`;
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) {
      return {
        rows: [],
        kinds: [],
        counts: {},
        error: `What Labrynn has made could not be read (HTTP ${res.status}).`,
      };
    }
    // Same redaction as every other read. The index carries no generated
    // source, but it inherits the boundary rather than being exempt from it.
    return { ...cleanDeep(await res.json()), error: null };
  } catch (e) {
    return {
      rows: [],
      kinds: [],
      counts: {},
      error:
        e instanceof Error && e.name === 'TimeoutError'
          ? 'What Labrynn has made did not answer in time.'
          : `What Labrynn has made could not be reached — is the backend running on ${BACKEND}?`,
    };
  }
}

/**
 * Saved pipelines across every workspace. Latest version of each.
 *
 * `cleanDeep` is the door. A pipeline step carries `args`, and a run carries the
 * sandbox's own error text — free-form fields that have already put a stack
 * frame and a source line on screen once. Cleaning at the boundary means no
 * component on this route can render source even if it tries.
 */
export const fetchAllPipelinesAPI = async () =>
  cleanDeep(await listing<SavedPipeline>(`${BACKEND}/api/projects/pipelines/all`, 'Saved pipelines'));

export async function fetchProjectPipelinesAPI(projectId: string): Promise<Listing<SavedPipeline>> {
  const listed = await listing<SavedPipeline>(
    `${BACKEND}/api/projects/${encodeURIComponent(projectId)}/pipelines`, 'Saved pipelines'
  );
  if (listed.error) return listed;
  const resolved = await Promise.all(listed.rows.map(async (row) => {
    if (Array.isArray(row.steps)) return row;
    try {
      const response = await fetch(
        `${BACKEND}/api/pipelines/${encodeURIComponent(row.pipelineId)}`,
        { signal: AbortSignal.timeout(10000) }
      );
      if (!response.ok) return null;
      const detail = cleanDeep<SavedPipeline>(await response.json());
      return detail.projectId === projectId && Array.isArray(detail.steps) ? detail : null;
    } catch {
      return null;
    }
  }));
  const rows = resolved.filter((row): row is SavedPipeline => row !== null);
  return {
    rows: cleanDeep(rows),
    error: rows.length === listed.rows.length ? null : 'Some saved pipelines could not be loaded in full.',
  };
}

/** Model experiments across every workspace.
 *
 * Cleaned for the same reason pipelines are, and it was the asymmetry: the
 * server has been seen sending `code`, `trainingScript`, `trace` and
 * `artifactPath` on these rows. The type refuses to NAME them; this refuses to
 * let one through by shape. No path on a model row is read back
 * programmatically, so scrubbing costs nothing here. */
export const fetchAllModelsAPI = async () =>
  cleanDeep(await listing<SavedModel>(`${BACKEND}/api/models`, 'Saved models'));

/** One step of one pipeline run, as `PipelineEngine.run` actually writes it.
 *
 * `error`, `errorClass` and `remediation` are only present on the step that
 * failed — and `remediation` is the sentence the user acts on. */
export interface PipelineStepResult {
  index: number;
  capability?: string;
  label?: string;
  ok: boolean;
  error?: string | null;
  errorClass?: string | null;
  remediation?: string | null;
  durationSec?: number;
  output?: unknown;
  artifacts?: string[];
  resultKeys?: { key: string; kind: 'number' | 'text' }[];
  resultValues?: Record<string, number | string>;
}

/** One execution of a saved pipeline. No model is in this path.
 *
 * VERIFIED against a live `GET /api/pipelines/{id}/runs` body. The previous
 * shape (`steps[]` plus a top-level `error`) matched no field the backend has
 * ever sent, so a failed run rendered as the bare word "failed" while its own
 * error and remediation sat unread in the payload. `steps`/`error` are kept
 * only as optional fall-backs so a build that sends them still renders. */
export interface PipelineRun {
  runId: string;
  pipelineId: string;
  version?: number;
  projectId?: string;
  status: 'running' | 'complete' | 'failed' | string;
  answerStatus?: 'not_declared' | 'not_produced' | 'produced';
  datasetPath?: string;
  /** Provenance of the file this ran on, so two runs on "the same data" are
   *  distinguishable from two runs on a file that changed underneath. */
  datasetSha256?: string;
  datasetRowCount?: number;
  failedAtStep?: number | null;
  stepsRun?: number;
  stepsTotal?: number;
  durationSec?: number;
  results?: PipelineStepResult[];
  /** ISO-8601, both sent on every run row (verified against a live
   *  `GET /api/pipelines/{id}/runs`). The old comment here claimed the row
   *  carried no timestamp at all, so nothing read them and nine runs of the
   *  same pipeline rendered as nine identical lines. */
  startedAt?: string;
  finishedAt?: string | null;
  error?: string | null;
  steps?: PipelineStepResult[];
}

export async function startPipelineAPI(
  pipelineId: string,
  params: { datasetPath?: string; projectId: string; version?: number; inputs?: Record<string, string> }
): Promise<PipelineRun> {
  const res = await fetch(`${BACKEND}/api/pipelines/${encodeURIComponent(pipelineId)}/start`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(params),
  });
  if (!res.ok) throw await failure(res, 'The pipeline could not start');
  return cleanDeep<PipelineRun>(await res.json());
}

export async function controlPipelineAPI(
  pipelineId: string, runId: string, action: 'pause' | 'resume' | 'stop'
): Promise<void> {
  const res = await fetch(`${BACKEND}/api/pipelines/${encodeURIComponent(pipelineId)}/runs/${encodeURIComponent(runId)}/control`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action }),
  });
  if (!res.ok) throw await failure(res, `Could not ${action} the pipeline`);
}

/** The steps of a run, whichever field carried them. */
export const pipelineResults = (run: PipelineRun): PipelineStepResult[] =>
  run.results ?? run.steps ?? [];

/** Why a run failed, in the user's terms. The backend puts the message on the
 *  step that failed, never at the top level, so reading only `run.error` threw
 *  away every reason this product has ever produced. */
export function pipelineFailure(
  run: PipelineRun
): { error: string; errorClass?: string | null; remediation?: string | null; label?: string } | null {
  if (run.error) return { error: run.error };
  const bad = pipelineResults(run).find((s) => !s.ok && s.error);
  return bad
    ? { error: bad.error!, errorClass: bad.errorClass, remediation: bad.remediation, label: bad.label }
    : null;
}

/** What a step will do, as FACTS rather than as a call.
 *
 *  This replaced `operationLine` in `app/pipelines/page.tsx`, which built
 *  `dataset_profile(file_path=${DATASET}) — binds DATASET` and typeset it in a
 *  `<code>` block on every step of every pipeline. Nothing on the wire is
 *  shaped that way: the backend sends `capability`, `args`, `label` and
 *  `bindings` as separate fields, and the parentheses, the `k=v` joining and
 *  the bare `${DATASET}` were all synthesised in the page. It walked past
 *  three redaction layers, each missing it for a different reason —
 *  `scrubPaths` only rewrites filesystem paths, `cleanOutput` only strips
 *  tracebacks and the result sentinel, and `isStatement`, the product's own
 *  "does this read as code" test, WOULD have flagged it on two separate rules
 *  and was never called on it.
 *
 *  Same fields, no syntax. `${DATASET}` becomes what it means — the file you
 *  pick at run time — because a placeholder is an implementation detail of the
 *  binder, not a thing to show someone.
 *
 *  It lives here rather than in the page because `lib/pipeline.check.ts`
 *  already runs against this module, and a derivation nobody can test is how
 *  the last one drifted.
 */
export type StepFact = { label: string; value: string; withheld?: boolean };

/** `max_signals` -> `max signals`. Argument names stay the registry's own, so
 *  they cannot drift from a second vocabulary maintained here. */
export function humanKey(key: string): string {
  return key.replace(/_/g, ' ');
}

export function argValue(v: unknown): string {
  if (typeof v === 'string') {
    // The binder's token, said in words.
    if (v.includes('${DATASET}')) return 'the file you pick';
    const clean = scrubPaths(v);
    return clean.length > 60 ? `${clean.slice(0, 59)}…` : clean;
  }
  if (typeof v === 'number' || typeof v === 'boolean') return String(v);
  // A list of transform ops or a settings object is a COUNT, not a dump. The
  // old line ran these through `JSON.stringify`, which is how a nested arg
  // arrived on screen as source.
  if (Array.isArray(v)) return v.length === 1 ? '1 operation' : `${v.length} operations`;
  if (v && typeof v === 'object') {
    const n = Object.keys(v as object).length;
    return n === 1 ? '1 setting' : `${n} settings`;
  }
  return '—';
}

export function stepFacts(step: SavedPipeline['steps'][number]): StepFact[] {
  const facts: StepFact[] = [];
  for (const [k, v] of Object.entries(step.args || {})) {
    const value = argValue(v);
    // The backstop the old line never had. `args` is free-form and reaches the
    // screen from the harness, so a value that reads as a statement is
    // withheld rather than printed — a false positive costs one chip, a false
    // negative is generated source on the pipeline screen.
    facts.push(
      isStatement(value)
        ? { label: humanKey(k), value: 'withheld', withheld: true }
        : { label: humanKey(k), value }
    );
  }
  if (step.bindings?.length && !facts.some((f) => f.value === 'the file you pick')) {
    facts.push({ label: 'runs on', value: 'the file you pick' });
  }
  return facts;
}

/**
 * Re-run a saved pipeline on a chosen dataset. THE product promise: design
 * once, keep using — with no chat turn involved.
 */
export async function runPipelineAPI(
  pipelineId: string,
  params: { datasetPath?: string; projectId?: string; version?: number; inputs?: Record<string, string> }
): Promise<PipelineRun> {
  const res = await fetch(`${BACKEND}/api/pipelines/${pipelineId}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    throw await failure(
      res,
      res.status === 404
        ? 'This build of the harness has no pipeline re-run endpoint yet.'
        : 'The pipeline could not be started'
    );
  }
  return cleanDeep<PipelineRun>(await res.json());
}

/** Past executions of one pipeline, newest first. Cleaned at the boundary. */
export const fetchPipelineRunsAPI = async (pipelineId: string) =>
  cleanDeep(await listing<PipelineRun>(`${BACKEND}/api/pipelines/${pipelineId}/runs`, 'Pipeline runs'));

/** A file in the workspace that a message can reference with @name. */
export interface ProjectSource {
  name: string;
  path: string;
  sizeBytes: number;
  rowCount: number | null;
  columnCount: number | null;
  /** True for the profiled dataset currently attached to the project. */
  attached: boolean;
  /** Origin, when the file was fetched rather than uploaded. Absent on an
   *  upload, which is a different fact from "origin unknown". */
  url?: string | null;
  fetchedAt?: string | null;
  licence?: string | null;
  /** False means NOBODY SAID, which is not the same as "no restrictions".
   *  Present on the live response; it was missing from this type, so the panel
   *  could only render a blank where the distinction belongs. */
  licenceKnown?: boolean;
  origin?: string | null;
  sha256?: string | null;
}

export async function fetchProjectSourcesListing(
  projectId: string
): Promise<Listing<ProjectSource>> {
  const result = await listing<ProjectSource>(
    `${BACKEND}/api/projects/${projectId}/sources`,
    'Sources'
  );
  // `data/.provenance.json` is bookkeeping the fetcher writes beside a source.
  // It is not something the user can analyse, reference with @, or run a
  // pipeline on, so it does not belong in a list of sources.
  // ponytail: filtered here because the server still lists it; drop this line
  // when `sources.list_sources` skips dot-files itself.
  return { ...result, rows: result.rows.filter((r) => !r.name.startsWith('.')) };
}

export async function fetchProjectSourcesAPI(projectId: string): Promise<ProjectSource[]> {
  return (await fetchProjectSourcesListing(projectId)).rows;
}

/** The user's own answers to the framing questions, persisted.
 *
 * `POST /api/workflows/socratic/framing` persists the GENERATED questions when
 * given a projectId; nothing persisted the ANSWERS, so the most explicit
 * capture of the scientist's thinking in the product died on reload. */
export async function saveSocraticAPI(
  projectId: string,
  kind: 'framing' | 'challenge',
  payload: unknown
): Promise<void> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/socratic/${kind}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    throw new Error(
      res.status === 404 || res.status === 405
        ? 'This build of the harness cannot save framing answers yet.'
        : `Could not save your answers (HTTP ${res.status}).`
    );
  }
}

/** The latest persisted framing (questions AND answers) for a workspace. */
export async function fetchSocraticAPI(
  projectId: string,
  kind: 'framing' | 'challenge'
): Promise<Record<string, unknown> | null> {
  try {
    const res = await fetch(`${BACKEND}/api/projects/${projectId}/socratic/${kind}`, {
      signal: AbortSignal.timeout(4000),
    });
    if (!res.ok) return null;
    const body = await res.json();
    // VALIDATE THE SHAPE, NOT THE TRUTHINESS.
    //
    // This was `body && Object.keys(body).length ? body : null`, and the live
    // endpoint answers 200 with a JSON **string** — a Pydantic `__str__`,
    // measured on GET /api/projects/proj-e65a318f/socratic/framing:
    //   "session_id='soc-e5aa5a' objective='...' questions=[SocraticQuestion(...)]"
    // `Object.keys` on a string returns its CHARACTER INDICES, so a 660-key
    // "object" sailed through the guard, the store cast it to SocraticFraming,
    // and the modal read `.questions` as `[]` — rendering "Working out the
    // questions…" with a spinner permanently, asserting work in progress when
    // nothing was running.
    //
    // A repr is not data. Nothing can parse it back without guessing, so it is
    // refused here rather than half-read downstream. (Backend bug, reported.)
    if (!body || typeof body !== 'object' || Array.isArray(body)) return null;
    const row = body as Record<string, unknown>;
    if (!Object.keys(row).length) return null;
    // A framing without a question LIST is not a framing.
    if (kind === 'framing' && !Array.isArray(row.questions)) return null;
    return cleanDeep(row);
  } catch {
    return null;
  }
}

/** Rename a workspace. The name is a label; nothing keys off it. */
export async function renameProjectAPI(projectId: string, name: string): Promise<void> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    throw await failure(res, 'The workspace could not be renamed');
  }
}

/* ---------------------------------------------------------------------------
 * What Labrynn has read from the world.
 * ------------------------------------------------------------------------ */

/** A claim fit to be used as context, LABELLED with how strongly it is held.
 *
 * `independentSources` is part of the fact, not decoration. A claim rendered
 * without it reads exactly like a measurement, and it is not one: it is
 * something websites say. Note what this type does NOT have — no `isTrue`.
 * The backend derives `verdict` from the evidence on every read and stores no
 * such flag, so there is nothing here to go stale against it. */
export interface KnowledgeClaim {
  claimId: string;
  text: string;
  verdict: string;
  independentSources: number;
  /** Domains, and only domains. Legitimately longer than `independentSources`
   *  — one paper on two mirrors is two domains and one source. */
  sourceDomains: string[];
  lastCheckedAt: string | null;
  ageDays: number | null;
}

/** A claim the context filter REFUSED, with the reason and both sides of it.
 *
 * This half is the point. A screen that showed only the usable claims would
 * present a shorter list than the one that exists and call it the knowledge
 * base — the silent drop the backend's `withheld()` was written to prevent. */
export interface WithheldClaim {
  claimId: string;
  text: string;
  verdict: string;
  reason: string;
  quotes: { stance: 'for' | 'against'; url: string; quote: string; staleAt: string | null }[];
}

export interface KnowledgeBase {
  claims: KnowledgeClaim[];
  withheld: WithheldClaim[];
  /** The vocabulary THIS build derives. Read, never hardcoded here, so a new
   *  verdict renders as itself rather than as a blank chip. */
  verdicts: string[];
  contextSafe: string[];
  error: string | null;
}

const NO_KNOWLEDGE = { claims: [], withheld: [], verdicts: [], contextSafe: [] };

/** Claims read from the world for one workspace, and the ones being withheld.
 *
 * Both halves in one read, because they are one answer: "3 usable" means
 * something completely different beside "0 withheld" than beside "9 withheld".
 */
export async function fetchKnowledgeAPI(projectId: string): Promise<KnowledgeBase> {
  const url = `${BACKEND}/api/knowledge?projectId=${encodeURIComponent(projectId)}`;
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) {
      return { ...NO_KNOWLEDGE, error: `What Labrynn has read could not be loaded (HTTP ${res.status}).` };
    }
    // A claim carries a QUOTE from a fetched page — free-form text off the open
    // web, which is the one thing on this client that nobody wrote. It goes
    // through the same boundary as every other read.
    return { ...cleanDeep(await res.json()), error: null };
  } catch (e) {
    return {
      ...NO_KNOWLEDGE,
      error:
        e instanceof Error && e.name === 'TimeoutError'
          ? 'What Labrynn has read did not answer in time.'
          : `What Labrynn has read could not be reached — is the backend running on ${BACKEND}?`,
    };
  }
}

// ---------------------------------------------------------------------------
// The workspace as files.
// ---------------------------------------------------------------------------

/** One file in a project workspace. */
export interface WorkspaceFile {
  name: string;
  path: string;
  size: number;
  /** Present only on `.labrynn` files: which piece of research state this is. */
  kind?: string;
  written?: string | null;
  run?: string | null;
  requestMessageId?: string | null;
  exportable?: boolean;
}

/**
 * One folder of a project workspace.
 *
 * `exportable` is stated BY THE SERVER, never inferred here from the folder
 * name or the file suffix. Which files may leave Labrynn is a product rule
 * enforced in `boundaries.export_lane`, and a client that re-derives it is a
 * second copy of that rule that will eventually disagree with the first — and
 * the way it disagrees is a download button that 403s.
 */
export interface WorkspaceFolder {
  folder: string;
  files: WorkspaceFile[];
  exportable: boolean;
}

/** The file tree of a project workspace: research state first, then artifacts. */
export async function fetchWorkspaceFilesAPI(projectId: string): Promise<WorkspaceFolder[]> {
  const res = await fetch(`${BACKEND}/api/workspace/${projectId}/files`);
  if (!res.ok) throw new Error(`The workspace files could not be read (HTTP ${res.status}).`);
  return cleanDeep<WorkspaceFolder[]>(await res.json());
}

/** The text of one workspace file, for preview. */
export async function fetchWorkspaceFileAPI(
  projectId: string,
  path: string,
): Promise<{ filename: string; path: string; content: string; sizeBytes: number; truncated: boolean; agentAuthored: boolean }> {
  const res = await fetch(
    `${BACKEND}/api/workspace/${projectId}/file?path=${encodeURIComponent(path)}`,
  );
  if (res.status === 415) throw new Error('This file is not previewable as text.');
  if (!res.ok) {
    // THE SERVER'S OWN SENTENCE, WHEN IT WROTE ONE. A 403 here is a DECISION —
    // "that folder holds Labrynn's pipeline internals and is not exportable.
    // Your data, results, figures and reports are." — and this threw away the
    // sentence and reported the number instead, so a deliberate boundary read
    // on screen as "That file could not be read (HTTP 403)": a product that
    // looks broken rather than one that is holding a line.
    const said = await res
      .json()
      .then((b) => (b && typeof b.detail === 'string' ? b.detail : null))
      .catch(() => null);
    throw new Error(said ?? `That file could not be read (HTTP ${res.status}).`);
  }
  return cleanDeep(await res.json());
}

/** The credit, the spend, and what one token costs — as `GET /api/usage` sends it.
 *
 * EVERY TOKEN FIGURE IS NULLABLE, and that is the point. A token count is
 * dollars divided by a rate, so it is unknowable whenever either half is
 * missing — an unreachable catalogue, an unpriced model, a provider with no
 * balance endpoint. The backend sends `null` rather than 0 for exactly that
 * case, and a UI that coalesces it to 0 turns "we don't know" into "you have
 * none", which is the failure this shape exists to prevent.
 */
export interface UsageReport {
  model: string;
  provider: string;
  errors: string[];
  credit: {
    totalUsd: number | null;
    spentUsd: number | null;
    remainingUsd: number | null;
    /** 'provider' = the provider's own balance. 'stated' = the operator's. */
    source: 'provider' | 'stated' | 'unknown';
    totalTokens: number | null;
    remainingTokens: number | null;
    allInputTokens: number | null;
    allOutputTokens: number | null;
  };
  used: {
    inputTokens: number;
    outputTokens: number;
    totalTokens: number;
    cacheReadTokens: number;
    cacheHitRate: number | null;
    calls: number;
    /** False means a chars/4 estimate is in the total; render it with a '~'. */
    measured: boolean;
    sinceBackendStart: boolean;
    /** Account-wide, derived from the provider's dollar spend over the blended
     *  rate. Always an estimate — the account API reports money, not tokens. */
    accountTokens: number | null;
    accountTokensEstimated: boolean;
  };
  pricing: {
    inputPerMillionUsd: number | null;
    outputPerMillionUsd: number | null;
    blendedPerMillionUsd: number | null;
    inputShare: number;
    /** 'measured' = this backend's own traffic. 'assumed' = a stated constant. */
    blendSource: 'measured' | 'assumed';
    priced: boolean;
  };
}

/** 15s: the first call reaches two upstream APIs (catalogue + balance) before
 *  either is cached, and the measured cold path is ~2.8s on a good line. */
export async function fetchUsageAPI(): Promise<UsageReport> {
  const res = await fetch(`${BACKEND}/api/usage`, { signal: AbortSignal.timeout(15000) });
  if (!res.ok) throw new Error(`Usage could not be read (HTTP ${res.status}).`);
  return cleanDeep(await res.json());
}

// ---------------------------------------------------------------------------
// Reproducing a paper.
// ---------------------------------------------------------------------------

/**
 * One figure a paper states, and the procedure the paper says produced it.
 *
 * `method` empty is not missing data — it is the finding that the paper does
 * not state its procedure implementably, and it is what earns the
 * `underspecified` verdict. Rendering it as a blank row would turn a result
 * about the paper into a gap in our own table.
 */
export interface ReproClaim {
  id: string;
  quantity: string;
  claimed: number;
  method: string[];
  tolerance: number;
  unit: string;
  /** "Table 1", "p. 6, Results" — so a reader can check we read it correctly,
   *  which is a separate question from whether it reproduced. */
  source: string;
  /** Another claim's id, when this figure is claimed to beat it. */
  beats: string;
  /** Claim ids whose claimed values must sum to this one. */
  parts: string[];
  registeredAtStep: number | null;
}

/** The harness's verdict. Nothing a model writes reaches here. */
export interface ReproAttempt {
  claimId: string;
  verdict:
    | 'figure_match'
    | 'figure_mismatch'
    | 'derivation_unverified'
    | 'reproduced'
    | 'not_reproduced'
    | 'underspecified'
    | 'not_attempted'
    | 'infeasible'
    | 'artifact_confirmed';
  computed: number | null;
  detail: string;
}

/** A machine-checkable test derived from the claims themselves.
 *  `holds` is THREE-valued: null means it could not be checked, which is not
 *  a pass. */
export interface ReproCheck {
  id: string;
  question: string;
  holds: boolean | null;
  detail: string;
}

export interface ReproductionProtocol {
  methodVerified?: boolean;
  claims: ReproClaim[];
  attempts: Record<string, ReproAttempt>;
  /** Documents in the workspace this reproduction could be reading. */
  documents: string[];
  consistency: ReproCheck[];
  /** claim id -> what became of its "beats" comparison. */
  improvements: Record<string, string>;
  error: string | null;
}

const NO_PROTOCOL = {
  claims: [],
  attempts: {},
  documents: [],
  consistency: [],
  improvements: {},
};

/**
 * The reproduction protocol for one workspace.
 *
 * A 404 is a real answer and not an error: it means this workspace does not
 * exist. An empty protocol on a workspace that DOES exist means no claim has
 * been registered yet, which the panel says in words rather than by drawing
 * an empty table.
 */
export async function fetchReproductionAPI(
  projectId: string,
): Promise<ReproductionProtocol> {
  const url = `${BACKEND}/api/projects/${encodeURIComponent(projectId)}/reproduction`;
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
    if (res.status === 404) {
      return { ...NO_PROTOCOL, error: 'That workspace is not in the harness any more.' };
    }
    if (!res.ok) {
      return {
        ...NO_PROTOCOL,
        error: `The reproduction protocol could not be loaded (HTTP ${res.status}).`,
      };
    }
    // The claims carry text lifted out of somebody else's PDF, which is the
    // one thing on this client nobody here wrote. Same boundary as every
    // other read.
    return { ...cleanDeep(await res.json()), error: null };
  } catch (e) {
    return {
      ...NO_PROTOCOL,
      error:
        e instanceof Error && e.name === 'TimeoutError'
          ? 'The reproduction protocol did not answer in time.'
          : `The reproduction protocol could not be reached — is the backend running on ${BACKEND}?`,
    };
  }
}

/**
 * ONE workspace, in full — steps, findings and the dataset profile.
 *
 * `GET /api/projects` deliberately does not carry these any more: with 560
 * workspaces it shipped 17.7 MB and took 7.3 s, and the client then ran its
 * step redactor over 11 MB of it before the first paint. The list sends counts;
 * the workspace you actually opened is read here.
 */
export async function fetchProjectAPI(projectId: string): Promise<Project | null> {
  try {
    const res = await fetch(`${BACKEND}/api/projects/${encodeURIComponent(projectId)}`, {
      signal: AbortSignal.timeout(15000),
    });
    // A 404 is a real answer — the workspace was deleted under us — and the
    // caller keeps what it has rather than blanking a screen over it.
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

// ---------------------------------------------------------------------------
// Standing signals.
// ---------------------------------------------------------------------------

/** One signal this signal depends on. `exists: false` means the upstream is
 *  GONE — its workspace was deleted — which is a different fact from retracted
 *  and used to differ only in the English of `staleReason`. */
export interface SignalInput {
  slug: string;
  version: number | null;
  state: string;
  exists: boolean;
  note: string | null;
}

/** A withdrawal that stays on the record after a later version publishes.
 *  Without it a republished signal reads exactly like one never withdrawn. */
export interface SignalRetraction {
  version: number | null;
  retractedAt: string | null;
  reason: string | null;
  computedAt: string | null;
  producedByRun: string | null;
}

/**
 * The REFRESH, which is not the value.
 *
 * `lastAttemptAt` is when we last tried; `computedAt` on the envelope is when
 * a value last actually landed. Keeping them apart is why a signal that has
 * not computed in three days has no code path that could report "updated 4
 * minutes ago" — and the UI must not put them back together.
 */
export interface SignalRefresh {
  lastAttemptAt: string | null;
  lastOutcome: string | null;
  consecutiveFailures: number;
  failingSince: string | null;
  lastError: string | null;
  nextDueAt: string | null;
  enabled: boolean;
  intervalSec: number | null;
}

export interface SignalEnvelope {
  slug: string;
  name: string;
  unit: string;
  value: number | string | null;
  version: number | null;
  /** never_computed | not_a_number | retracted | input_lost | input_retracted
   *  | input_stale | failing | stale | current */
  state: string;
  /** Whether the value is fit to act on. NOT the same question as `state`:
   *  `state` is the specific reason, `usable` is the decision. */
  usable: boolean;
  staleReason: string | null;
  /** ALWAYS the value being served — never the last attempt. */
  computedAt: string | null;
  ageSec: number | null;
  staleAfterSec: number;
  confidence: number | null;
  /** agreement | interval | not_computed. `null` confidence is a first-class
   *  answer and this says why there isn't one. */
  confidenceBasis: string;
  confidenceMeaning: string;
  evidenceCount: number;
  producedByRun: string | null;
  retraction: SignalRetraction | null;
  refresh: SignalRefresh;
  inputs: SignalInput[];
}

/**
 * Every standing signal, across every workspace.
 *
 * READ FROM `/v1` DELIBERATELY, which is the external surface. It is the only
 * route that answers "all of them", and all-of-them is the question: staleness
 * propagates ACROSS workspaces, so `business-analysis` is unusable because a
 * DIFFERENT workspace was deleted. A per-project view would hide the one
 * relationship this feature exists to make visible.
 */
export async function fetchSignalsAPI(): Promise<SignalEnvelope[]> {
  const res = await fetch(`${BACKEND}/v1/signals`, { signal: AbortSignal.timeout(10000) });
  if (!res.ok) throw new Error(`Signals could not be read (HTTP ${res.status}).`);
  return cleanDeep(await res.json());
}

/** Force a refresh now. 409 is a real answer and not a fault: one refresh runs
 *  at a time process-wide, refused rather than queued, because 45 concurrent
 *  refreshes once took `/health` from 15 ms to 19 s. */
export async function refreshSignalAPI(slug: string): Promise<SignalEnvelope> {
  const res = await fetch(`${BACKEND}/api/signals/${encodeURIComponent(slug)}/refresh`, {
    method: 'POST',
  });
  if (!res.ok) throw await failure(res, 'That signal could not be refreshed');
  return cleanDeep(await res.json());
}

export async function schedulePipelineAPI(
  projectId: string,
  pipelineId: string,
  params: {
    slug: string;
    intervalSec: number;
    datasetPath?: string;
    outputSpec: { step: number; key: string; kind: 'number' | 'text' };
  }
): Promise<SignalEnvelope> {
  const res = await fetch(
    `${BACKEND}/api/projects/${encodeURIComponent(projectId)}/pipelines/${encodeURIComponent(pipelineId)}/schedule`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(params),
    }
  );
  if (!res.ok) throw await failure(res, 'This pipeline could not be scheduled');
  return cleanDeep(await res.json());
}

/** Re-exported so components can type an open tab without importing the store.
 *  The shape is declared in `lib/store.tsx`, which owns the tab state. */
export type { OpenFile } from '@/lib/store';
