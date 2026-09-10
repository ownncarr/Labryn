import { cleanDeep, cleanStep } from '@/lib/redact';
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
  ResearchProgramState,
  ResearchSynthesis,
  SocraticFraming,
} from '@/types/labryn';

/** Where the harness lives. One constant, so the app can be served from
 *  somewhere other than a developer laptop. Two unused aliases used to sit here
 *  while every call hardcoded the host. */
export const BACKEND =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, '') || 'http://localhost:8000';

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
  requirements?: any
): Promise<SynthesizeDatasetResult> {
  const res = await fetch(`${BACKEND}/api/datasets/synthesize`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ objective, projectId, requirements }),
  });

  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Failed to synthesize dataset: ${err}`);
  }

  return res.json();
}

/**
 * Fetches the provenance lineage markdown report for a synthesized dataset.
 */
export async function fetchDatasetLineageAPI(projectId: string): Promise<{ projectId: string; content: string }> {
  const res = await fetch(`${BACKEND}/api/datasets/${projectId}/lineage`);
  if (!res.ok) {
    throw new Error('Lineage report not found');
  }
  return res.json();
}

/**
 * Checks if the FastAPI backend is running and healthy.
 */
export async function checkBackendHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${BACKEND}/health`, { method: 'GET', signal: AbortSignal.timeout(1500) });
    return res.ok;
  } catch {
    return false;
  }
}

/**
 * Uploads a raw dataset file to the backend and receives full column profiling.
 */
export async function uploadDatasetToBackend(file: File, projectId?: string): Promise<DatasetProfile> {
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
    const body = await res.json().catch(() => null);
    const detail = (body && typeof body.detail === 'string' && body.detail.trim()) || (await res.text().catch(() => ''));
    const err = new Error(`${detail || 'The file could not be profiled.'} (HTTP ${res.status})`);
    (err as Error & { status?: number }).status = res.status;
    throw err;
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

  if (!res.ok) {
    throw new Error('Failed to start research workflow');
  }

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
  if (!res.ok) throw new Error(`Failed to start agent run: ${await res.text()}`);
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

export function connectWorkflowSSE(
  projectId: string,
  callbacks: {
    onStep?: (step: InvestigationStep) => void;
    onFinding?: (finding: Finding) => void;
    onActionOptions?: (options: DynamicActionOption[], models: ModelExperiment[]) => void;
    onSynthesis?: (synthesis: ResearchSynthesis) => void;
    onResearchState?: (state: ResearchProgramState) => void;
    onComplete?: () => void;
    /** The backend reported a problem with the RUN. */
    onError?: (err: unknown) => void;
    /** The transport dropped and we are retrying. */
    onReconnecting?: (attempt: number, max: number) => void;
    /** The transport is up (first connect, or a successful retry). */
    onLive?: () => void;
    /** Recovery is over and it failed. The run is no longer observable. */
    onLost?: (reason: string) => void;
  }
): () => void {
  let source: EventSource | null = null;
  let attempt = 0;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  /** Set when the caller disposes, or when the run has legitimately ended —
   *  a finished stream closes normally, which looks identical to a drop. */
  let done = false;

  const open = () => {
    if (done) return;
    source = new EventSource(`${BACKEND}/api/workflows/${projectId}/stream`);

    source.onopen = () => {
      attempt = 0;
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
        const eventType = payload.event;
        const data = payload.data;

        if (eventType === 'step_created' && callbacks.onStep) {
          // Still cleanStep on top: `cleanDeep` closes the door on the SHAPE of
          // a value, `cleanStep` is an allow-list that closes it on the NAME, so
          // `codeSnippet` cannot reach a component even by name.
          callbacks.onStep(cleanStep(data.step));
        } else if (eventType === 'finding_added' && callbacks.onFinding) {
          callbacks.onFinding(data.finding);
        } else if (eventType === 'action_options_ready' && callbacks.onActionOptions) {
          callbacks.onActionOptions(data.actionOptions, data.models || []);
        } else if (eventType === 'synthesis_ready' && callbacks.onSynthesis) {
          callbacks.onSynthesis(data.synthesis);
        } else if (eventType === 'research_state_updated' && callbacks.onResearchState) {
          callbacks.onResearchState(data.researchProgramState);
        } else if (eventType === 'workflow_completed') {
          // The run ended. Stop before `onerror` fires on the closing socket
          // and reports a completed investigation as a lost connection.
          done = true;
          source?.close();
          callbacks.onComplete?.();
        } else if (eventType === 'error' && callbacks.onError) {
          callbacks.onError(data.message);
        }
      } catch (e) {
        console.error('Failed to parse SSE event:', e);
      }
    };

    source.onerror = () => {
      source?.close();
      if (done) return;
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
    const alive = res.status !== 404;
    return alive ? 'live' : 'gone';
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
  if (!res.ok) throw new Error(`Could not read plans (HTTP ${res.status})`);
  return res.json();
}

/**
 * Dispatches a user-selected data-driven next action into the backend research harness.
 */
export async function dispatchWorkflowAction(projectId: string, actionId: string): Promise<any> {
  const res = await fetch(`${BACKEND}/api/workflows/${projectId}/action`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ actionId }),
  });
  // A 404 (no live workflow — the usual case after a backend restart) and a 400
  // (unknown action) both parse as JSON, so without this check every rejection
  // was reported to the user as "accepted by the harness".
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Action rejected (HTTP ${res.status})`);
  }
  return res.json();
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

  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Failed to generate Socratic framing: ${err}`);
  }

  return res.json();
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

  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Failed to challenge hypothesis: ${err}`);
  }

  return res.json();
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
  if (!res.ok) {
    throw new Error('Failed to fetch gate results');
  }
  return res.json();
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
    throw new Error(`Failed to delete workspace: ${await res.text()}`);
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
}

export async function listProjectsAPI(): Promise<any[]> {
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
  return res.json();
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
    return res.ok ? await res.json() : null;
  } catch {
    // A failed transcript write must not block the investigation itself.
    return null;
  }
}

/** Creates a workspace server-side so it is persisted and deletable. */
export async function createProjectAPI(name: string, objective = ''): Promise<any> {
  const res = await fetch(`${BACKEND}/api/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, description: '', objective }),
  });
  if (!res.ok) throw new Error(`Failed to create workspace: ${await res.text()}`);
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
  if (!res.ok) throw new Error(`Could not load transcript (HTTP ${res.status})`);
  return res.json();
}

export async function sendChatAPI(projectId: string, message: string): Promise<ChatResult> {
  const res = await fetch(`${BACKEND}/api/projects/${projectId}/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  });
  if (!res.ok) throw new Error(`Chat failed: ${await res.text()}`);
  return res.json();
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
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Fetch failed (HTTP ${res.status})`);
  }
  return res.json();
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
  // NOT SENT, so no longer declared: `scoreable`, `targetColumn`, `seed`,
  // `splitter`, `sklearnVersion`. Diffed against a live `GET /api/models` (50
  // rows): the keys are exactly the fifteen above. A declared field the server
  // never sends is a blank render waiting to be written — the reproducibility
  // facts read as obtainable when they are not.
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

/** Model experiments across every workspace. */
export const fetchAllModelsAPI = () =>
  listing<SavedModel>(`${BACKEND}/api/models`, 'Saved models');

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

/**
 * Re-run a saved pipeline on a chosen dataset. THE product promise: design
 * once, keep using — with no chat turn involved.
 */
export async function runPipelineAPI(
  pipelineId: string,
  params: { datasetPath: string; projectId?: string; version?: number }
): Promise<PipelineRun> {
  const res = await fetch(`${BACKEND}/api/pipelines/${pipelineId}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(
      body.detail ||
        (res.status === 404
          ? 'This build of the harness has no pipeline re-run endpoint yet.'
          : `The pipeline could not be started (HTTP ${res.status}).`)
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
    // The endpoint answers 200 with null/{} when nothing has been saved.
    return body && Object.keys(body).length ? body : null;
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
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Rename failed (HTTP ${res.status})`);
  }
}
