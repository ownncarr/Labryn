'use client';

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { Artefact, ClarifyQuestion, ResourceRef } from '@/lib/api';
import type { TrainingProgress } from '@/lib/api';
import { BACKEND } from '@/lib/api';
import type { RunState } from '@/lib/run';
import type { AgentPlan, ChatMessage, SourceCandidate, SystemStatus, Understanding } from '@/lib/api';
import {
  AutonomyMode,
  DatasetProfile,
  HypothesisChallenge,
  InvestigationStep,
  OperationalConstraints,
  Project,
  RunOutcome,
  SocraticFraming,
} from '@/types/labryn';

/** Which pane the right-hand canvas is showing.
 *
 *  This replaces a comment reading "No 'code' member. Generated code is never
 *  shown, so there is no tab for it." The reference design HAS a Code tab, and
 *  the rule it was protecting still holds: what that tab may show is decided
 *  by the server's redactor, not by the absence of a string in this union.
 *  Leaving the comment in place beside a `'code'` member would have left the
 *  next reader believing a guard lives here that does not.
 *
 *  The reference design's canvas is three tabs — Activity, Brief, Code — and
 *  `'activity'` and `'code'` are added here for it. The older four
 *  (`'data' | 'evidence' | 'models' | 'hypotheses'`) are kept rather than
 *  replaced: `'data'` is the store's initial value and its reset target, and
 *  narrowing the union would have broken those two call sites for a tidier
 *  type. They are legacy and nothing renders them today.
 *
 *  This union is the reason `/analysis` could not compile against the new
 *  layout: a tab the type does not admit is a tab the page cannot switch to,
 *  and the error surfaced two files away from the cause. */
/** One file open in the editor area. `name` is carried rather than derived
 *  from the path, because the server already sends it and splitting a path on
 *  a separator is a second rule about what a path looks like. */
export interface OpenFile {
  path: string;
  name: string;
  /** False when the harness refuses to serve this file's contents. Carried so
   *  a tab can say WHY rather than opening onto an error. */
  readable?: boolean;
}

export type CanvasTab =
  | 'activity'
  | 'brief'
  /** The reproduction protocol: every figure a paper claimed, and the
   *  harness's verdict on each. */
  | 'paper'
  | 'code'
  | 'knowledge'
  | 'data'
  | 'evidence'
  | 'models'
  | 'hypotheses';

/** What the live stream is doing. `reconnecting` and `lost` exist because a
 *  spinner cannot say either of them, and the user acts on both. */
export type StreamStatus =
  | { state: 'idle' | 'live' }
  | { state: 'reconnecting'; attempt: number; max: number }
  // `headline` separates the two ways a stream ends in nothing: the transport
  // died (a connection problem the user may be able to fix), or the server
  // answered and said the run is not there (nothing to fix, start again).
  // Saying "not connected" for the second is how the UI came to keep retrying
  // into a run that no longer existed.
  | { state: 'lost'; reason: string; headline?: string };

interface LabrynnContextType {
  projects: Project[];
  activeProjectId: string;
  activeProject: Project | null;
  activeCanvasTab: CanvasTab;
  setActiveCanvasTab: (tab: CanvasTab) => void;
  createProject: (name: string, description: string) => string;
  createProjectAsync: (name: string, objective?: string) => Promise<string>;
  deleteProject: (id: string) => Promise<void>;
  renameProject: (id: string, name: string) => Promise<void>;
  /** Switch this workspace between build and execute. */
  setMode: (id: string, mode: 'build' | 'execute') => Promise<void>;
  selectProject: (id: string) => void;
  updateDataset: (dataset: DatasetProfile, projectId?: string) => void;
  updateObjective: (objective: string, projectId?: string) => void;
  updateConstraints: (constraints: OperationalConstraints) => void;
  updateAutonomyMode: (mode: AutonomyMode) => void;
  startInvestigation: (objective?: string) => void;
  executeNextAction: (actionId: string) => void;
  submitCustomPrompt: (prompt: string, refs?: ResourceRef[]) => Promise<void>;
  messages: ChatMessage[];
  messagesLoading: boolean;
  activePlan: AgentPlan | null;
  runPlan: () => void;
  dismissPlan: () => void;
  thinking: Understanding | null;
  /** A question the agent could not proceed without, as something the user
   *  ANSWERS BY CHOOSING. Null on every turn that was not blocked, and null
   *  means exactly that — the prose form is already in the reply, so this
   *  carries the buttons and not the question. */
  pendingClarify: ClarifyQuestion | null;
  /** Tables the HARNESS derived from this workspace's measured step output.
   *  Empty on most turns — 180 of 182 live projects support none — so
   *  rendering nothing is the normal path, not an edge case. */
  artifacts: Artefact[];
  messageArtifacts: Record<string, Artefact[]>;
  /** Whether each agent turn could be VERIFIED, keyed by message id.
   *
   *  `measured` | `unverified` | `not_attempted`, lifted out of the reply's
   *  typed `parts`. Per-message because it is a fact about THAT answer, not
   *  about the workspace — the mistake the response-level `artifacts` array
   *  made before `messageArtifacts` existed.
   *
   *  Persisted on `messages.conclusion`; the session map is only the bridge for
   *  the turn that just returned before the transcript reload catches up. */
  messageConclusion: Record<string, string>;
  /** References from the last turn that resolved to NOTHING.
   *
   *  The prompt block tells the model to say so, and that is not a guarantee
   *  — a model can decline to mention it, and under the mock provider the
   *  reply is canned. So the interface states it instead. A reply about a
   *  different model reads exactly like a reply about the one the user named,
   *  which is the whole reason this is not allowed to be silent. */
  unresolvedRefs: { kind: string; ref: string }[];
  answerClarify: (chosen: string[]) => void;
  sendTurn: (
    projectId: string, text: string, refs?: ResourceRef[], answersClarify?: string
  ) => Promise<void>;
  resetActiveProjectDataset: () => void;
  synthesizeDataset: (objective: string) => Promise<DatasetProfile>;
  // Socratic Thinking Partner (Jarvis Mode)
  socraticFraming: SocraticFraming | null;
  hypothesisChallenge: HypothesisChallenge | null;
  isSocraticModalOpen: boolean;
  setIsSocraticModalOpen: (open: boolean) => void;
  runSocraticFraming: (objective?: string, intuition?: string) => Promise<SocraticFraming | null>;
  runHypothesisChallenge: (hypothesis: string) => Promise<HypothesisChallenge | null>;
  saveFramingAnswer: (questionId: string, answer: string, notes?: string) => void;
  /** Where the user's framing answers stand with the server. */
  framingSaveState: { state: 'idle' | 'saving' | 'saved' | 'error'; message?: string };
  /** Where the framing QUESTIONS stand. `error` is a real state with a reason
   *  in it: the store used to answer a failed request by inventing four
   *  questions, so the modal had no way to render — and no way to KNOW — that
   *  the harness had never been reached. */
  framingStatus: { state: 'idle' | 'loading' | 'ready' | 'error'; message?: string };
  streamStatus: StreamStatus;
  /** Set when the workspace list could not be READ after every retry.
   *  An empty switcher then means "could not ask", not "you have none" —
   *  and the two send the user somewhere completely different. */
  projectsError: string | null;
  projectsLoading: boolean;
  /** Sources Labrynn found and probed, waiting on the user's approval. The
   *  backend has downloaded NOTHING at this point. */
  /** Files the user has opened, as editor tabs. The transcript is not one of
   *  these — it is always present and cannot be closed, so it is a mode rather
   *  than a member of this list. */
  openFiles: OpenFile[];
  /** Which file tab is showing, or null for the transcript. */
  activeFile: string | null;
  /** The latest run as the harness persisted it (`GET /workflows/{id}/state`):
   *  answer, outcome, gate and the model-free report. Null until read; the
   *  two errors below keep "unread" apart from "never ran" (`runState.noRun`). */
  runState: RunState | null;
  runStateError: string | null;
  runStateLoading: boolean;
  reloadRunState: () => void;
  /** Wall-clock facts about the live stream, for the clock the Activity
   *  panel shows instead of a bare spinner. `lastFrameAt` moves on EVERY
   *  frame the harness sends; `runStartedAt` is when this tab attached. */
  lastFrameAt: number | null;
  runStartedAt: number | null;
  /** The phase the harness last named on the live stream (`run_phase`), or
   *  null. Cleared on every step and at the end of the run. */
  runPhase: string | null;
  trainingProgress: TrainingProgress | null;
  openFile: (file: OpenFile) => void;
  closeFile: (path: string) => void;
  showTranscript: () => void;
  offeredSources: SourceCandidate[] | null;
  /** Fetch exactly these links — the ones ticked, or one pasted by hand. */
  approveSources: (urls: string[]) => Promise<void>;
  dismissOffered: () => void;
  fetchingSources: boolean;
  applyFramingToProject: () => void;
}

export type LabrynContextType = LabrynnContextType;

const DEFAULT_PROJECT_ID = 'proj-initial';

/**
 * Browser-local UI memory. Everything kept here is either a pure UI choice or a
 * CACHE of something the harness owns, so a private window that throws it all
 * away costs the user nothing. Every access is wrapped: reading localStorage
 * THROWS outright in some contexts, and a workspace switcher must not be able
 * to take the app down.
 */
const LS = {
  read<T>(key: string): T | null {
    try {
      const raw = window.localStorage.getItem(key);
      return raw ? (JSON.parse(raw) as T) : null;
    } catch {
      return null;
    }
  },
  write(key: string, value: unknown): void {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch {
      /* private window, or storage disabled. Not worth a word on screen. */
    }
  },
};

/** The workspace you had open. Without this every reload landed you in the
 *  NEWEST workspace — on this machine, silently, in someone else's data. */
const ACTIVE_KEY = 'labrynn.activeProjectId';
/** Probed source candidates, per workspace. The backend does not persist them
 *  (the chat response carries them and the messages table has no column), so
 *  this is what keeps the approval card alive across a reload or a switch. */
const OFFERED_KEY = (id: string) => `labrynn.offered.${id}`;
/** Plans the user has already run or waved away. `plans.run_id` is never set
 *  when a filed plan executes, so the server cannot tell us this yet. */
const HANDLED_PLANS = 'labrynn.handledPlans';

const handledPlans = (): string[] => LS.read<string[]>(HANDLED_PLANS) ?? [];
const markPlanHandled = (planId: string | null) => {
  if (!planId) return;
  LS.write(HANDLED_PLANS, [planId, ...handledPlans().filter((p) => p !== planId)].slice(0, 50));
};

/**
 * What a workspace carries until the harness tells us its real limits.
 *
 * These are NOT facts about the sandbox and are never sent as if they were:
 * `startInvestigation` reads `/health.limits` and POSTs those, then writes them
 * back onto the workspace. Nothing renders these numbers — `/settings` and the
 * top bar read `status.limits` straight from the harness — and they exist only
 * because `OperationalConstraints` has no "unknown" state to hold.
 * ponytail: delete this the day the type can say "not read yet".
 */
const PLACEHOLDER_CONSTRAINTS: OperationalConstraints = {
  maxRamMb: 1024,
  maxTimeMin: 10,
  hardware: 'CPU Only',
};

// A blank workspace. This used to ship a fictional "Customer Churn Analysis"
// project with a pre-written objective, which made every new install look like
// it already had work in it.
const initialDefaultProject: Project = {
  id: DEFAULT_PROJECT_ID,
  name: 'Untitled workspace',
  description: '',
  createdAt: new Date().toISOString(),
  autonomyMode: 'autonomous',
  constraints: PLACEHOLDER_CONSTRAINTS,
  dataset: null,
  objective: '',
  status: 'idle',
  steps: [],
  findings: [],
  nextActionOptions: [],
  models: [],
};

const LabrynnContext = createContext<LabrynnContextType | null>(null);
export const LabrynContext = LabrynnContext;

export function LabrynnProvider({ children }: { children: React.ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string>('');
  const [activeCanvasTab, setActiveCanvasTab] = useState<CanvasTab>('data');
  const [socraticFraming, setSocraticFraming] = useState<SocraticFraming | null>(null);
  const [hypothesisChallenge, setHypothesisChallenge] = useState<HypothesisChallenge | null>(null);
  const [isSocraticModalOpen, setIsSocraticModalOpen] = useState(false);
  const [streamStatus, setStreamStatus] = useState<StreamStatus>({ state: 'idle' });
  const [openFiles, setOpenFiles] = useState<OpenFile[]>([]);
  const [activeFile, setActiveFile] = useState<string | null>(null);
  const [runState, setRunState] = useState<RunState | null>(null);
  const [runStateError, setRunStateError] = useState<string | null>(null);
  const [runStateLoading, setRunStateLoading] = useState(false);
  const [lastFrameAt, setLastFrameAt] = useState<number | null>(null);
  const [runStartedAt, setRunStartedAt] = useState<number | null>(null);
  const [runPhase, setRunPhase] = useState<string | null>(null);
  const [trainingProgress, setTrainingProgress] = useState<TrainingProgress | null>(null);
  const runStateSeq = useRef(0);

  /** Open a file, or focus it if it is already open. Editors do not open the
   *  same file twice, and a second tab for one path would be two views that
   *  can disagree about what it says. */
  const openFile = useCallback((file: OpenFile) => {
    setOpenFiles((prior) =>
      prior.some((f) => f.path === file.path) ? prior : [...prior, file],
    );
    setActiveFile(file.path);
  }, []);

  /** Close one tab. Focus falls to the NEIGHBOUR rather than to the
   *  transcript — closing the third of four tabs and landing back in the chat
   *  is the behaviour every editor decided against. */
  const closeFile = useCallback((path: string) => {
    setOpenFiles((prior) => {
      const at = prior.findIndex((f) => f.path === path);
      const next = prior.filter((f) => f.path !== path);
      setActiveFile((cur) => {
        if (cur !== path) return cur;
        if (!next.length) return null;
        return next[Math.min(at, next.length - 1)].path;
      });
      return next;
    });
  }, []);

  const showTranscript = useCallback(() => setActiveFile(null), []);

  const [offeredSources, setOfferedSources] = useState<SourceCandidate[] | null>(null);
  const [fetchingSources, setFetchingSources] = useState(false);
  const [projectsError, setProjectsError] = useState<string | null>(null);
  // `hydrated` flips after the FIRST attempt (its `finally` runs on the retry
  // path too), so it cannot gate the empty state: it would show "no workspaces
  // yet" for the six seconds the retries are still running. This settles only
  // when the answer is known either way.
  const [projectsSettled, setProjectsSettled] = useState(false);
  const [framingSaveState, setFramingSaveState] = useState<
    { state: 'idle' | 'saving' | 'saved' | 'error'; message?: string }
  >({ state: 'idle' });
  const [framingStatus, setFramingStatus] = useState<
    { state: 'idle' | 'loading' | 'ready' | 'error'; message?: string }
  >({ state: 'idle' });

  // NO `|| projects[0]` fallback. That single expression is how one workspace
  // came to render another's identity: an id that had not landed in `projects`
  // yet — or had just been deleted — silently resolved to the newest workspace,
  // while the transcript, the SSE subscription and the sources panel all still
  // keyed off `activeProjectId`. Two workspaces on one screen at once. An
  // unresolvable id is now null, and the screens say so.
  const activeProject = projects.find((p) => p.id === activeProjectId) || null;

  // The open workspace, readable from an async callback. A stream that resolves
  // after a switch must be able to tell that it is no longer the one on screen.
  const activeIdRef = useRef('');
  useEffect(() => {
    activeIdRef.current = activeProjectId;
    if (activeProjectId) LS.write(ACTIVE_KEY, activeProjectId);
  }, [activeProjectId]);

  /**
   * THE OPEN WORKSPACE, IN FULL.
   *
   * `GET /api/projects` used to embed every workspace's steps, findings and
   * dataset profile — 17.7 MB and 7.3 s on this install, then a redactor pass
   * over 11 MB of step bodies before anything could paint. It sends counts now,
   * so exactly one workspace still needs the bodies: the one on screen.
   *
   * MERGED, NEVER REPLACED. The row already in state may be mid-run, carrying
   * steps that arrived over SSE a moment ago and are newer than anything a
   * fetch can return. So this fills in what the list no longer carries and
   * leaves live state alone: if the stream has already delivered more steps
   * than the response holds, the response's are dropped rather than rewinding
   * the screen.
   */
  useEffect(() => {
    if (!activeProjectId) return;
    let cancelled = false;
    (async () => {
      const [{ fetchProjectAPI }, { cleanStep }] = await Promise.all([
        import('@/lib/api'),
        import('@/lib/redact'),
      ]);
      const full = await fetchProjectAPI(activeProjectId);
      // A switch that happened while this was in flight wins. Without the
      // guard, opening B during A's fetch writes A's steps onto the screen.
      if (cancelled || !full || activeIdRef.current !== activeProjectId) return;
      const steps = (full.steps ?? []).map(cleanStep);
      setProjects((prior) =>
        prior.map((p) =>
          p.id !== activeProjectId
            ? p
            : {
                ...p,
                dataset: full.dataset ?? p.dataset,
                findings: (full.findings ?? []).length ? full.findings : p.findings,
                steps: steps.length > p.steps.length ? steps : p.steps,
              },
        ),
      );
    })();
    return () => {
      cancelled = true;
    };
  }, [activeProjectId]);

  /** The project whose live stream we currently hold open. */
  const streamedProject = useRef<string | null>(null);
  /** Runs the harness has told us it no longer has. Kept so a `analyzing` row
   *  that the server will never update again cannot re-lock the workspace on
   *  the next list refresh. */
  const reconciled = useRef<Set<string>>(new Set());
  /** The project whose live run we have taken responsibility for (probed, and
   *  either attached or reconciled). Cleared on every workspace switch. */
  const attachedTo = useRef<string | null>(null);

  // Load persisted workspaces from the backend once on mount. Without this the
  // SQLite store was write-only from the UI's point of view: projects survived
  // restarts on disk but never reappeared in the switcher.
  const [hydrated, setHydrated] = useState(false);

  // The conversation lives in SQLite, not in React. Keeping it only in
  // component state meant the agent's reply vanished on reload and, worse, the
  // welcome screen's first message was never in the transcript at all.
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [messagesLoading, setMessagesLoading] = useState(false);
  // The plan the agent proposed for the current turn, shown before compute is spent.
  const [activePlan, setActivePlan] = useState<AgentPlan | null>(null);
  // The id of the plan currently on screen. `Run this` executes THIS plan,
  // not a fresh one — otherwise the thing that runs is not the thing the
  // user approved.
  const activePlanId = useRef<string | null>(null);
  // What the model understood the last turn to be asking. Shown under the
  // user's message while the reply is still coming, so the wait says
  // something instead of spinning.
  const [thinking, setThinking] = useState<Understanding | null>(null);
  const [pendingClarify, setPendingClarify] = useState<ClarifyQuestion | null>(null);
  const [artifacts, setArtifacts] = useState<Artefact[]>([]);
  const [messageArtifacts, setMessageArtifacts] = useState<Record<string, Artefact[]>>({});
  const [messageConclusion, setMessageConclusion] = useState<Record<string, string>>({});

  const artifactsByMessage = (rows: ChatMessage[], figures: Artefact[]) => {
    const byStep = new Map<string, Artefact[]>();
    for (const figure of figures) {
      const stepId = 'sourceStepId' in figure ? figure.sourceStepId : undefined;
      if (!stepId) continue;
      const list = byStep.get(stepId) ?? [];
      list.push(figure);
      byStep.set(stepId, list);
    }
    const byMessage: Record<string, Artefact[]> = {};
    for (const row of rows) {
      if (row.stepId && byStep.has(row.stepId)) {
        byMessage[row.id] = byStep.get(row.stepId) ?? [];
      }
    }
    return byMessage;
  };

  useEffect(() => {
    if (!messages.length || !artifacts.length) return;
    const mapped = artifactsByMessage(messages, artifacts);
    if (!Object.keys(mapped).length) return;
    setMessageArtifacts((prev) => ({ ...prev, ...mapped }));
  }, [messages, artifacts]);
  const [unresolvedRefs, setUnresolvedRefs] = useState<
    { kind: string; ref: string }[]
  >([]);
  // Bumped by every send. A transcript load that started before a send must
  // not land after it and wipe the turn — the welcome screen creates a
  // workspace and sends immediately, so the two always race.
  const transcriptSeq = useRef(0);
  /** How many messages the transcript holds. The stamp an offer carries, so a
   *  restored offer can be compared against how far the conversation has run
   *  since it was made. */
  const transcriptLength = useRef(0);
  /** The offer restored from cache, with its stamp, until the transcript lands
   *  and can say whether it is still the live question. */
  const pendingOffer = useRef<{ at: number; list: SourceCandidate[] } | null>(null);
  const resumeAfterFetch = useRef<{ projectId: string; prompt: string } | null>(null);
  // Closes the live SSE stream. Discarding it leaked one open connection
  // per run, on both sides.
  const sseDisposer = useRef<(() => void) | null>(null);

  useEffect(() => {
    let cancelled = false;
    const RETRIES = 4;
    // Why it failed, not just that it did. A 500 on this endpoint is stripped of
    // its CORS headers on the way out, so the browser console blames CORS and
    // the reader goes hunting for a proxy problem that does not exist.
    let lastReason = '';

    const load = async (attempt: number): Promise<void> => {
      try {
        const { listProjectsAPI } = await import('@/lib/api');
        const { cleanStep } = await import('@/lib/redact');
        const rows = await listProjectsAPI();
        if (cancelled) return;
        setProjectsError(null);
        setProjectsSettled(true);
        // An empty list is a real answer (a fresh install), so it is applied —
        // but only when the request SUCCEEDED. The failure path retries above.
        if (rows.length === 0) return;
        setProjects((local) => {
          const byId = new Map<string, Project>();
          // THE LIST NO LONGER CARRIES DETAIL, SO IT MUST NOT ERASE IT.
          //
          // `GET /api/projects` sends counts and no bodies — no `steps`, no
          // `findings`, no `dataset`. This loop rebuilt every project from the
          // row, so each refresh (and there is one on every window focus) wrote
          // `dataset: null` over the profile the detail fetch had just put
          // there. Visible as: the Source panel saying "Nothing profiled yet"
          // about a file the harness had profiled into 1,599 rows.
          //
          // So a field the list omits is KEPT from what is already in memory.
          // The list is authoritative about what it sends and silent about the
          // rest, and silence is not an instruction to forget.
          const held = new Map(local.map((p) => [p.id, p]));
          for (const r of rows) {
            const prior = held.get(r.id);
            const rowSteps = (r.steps ?? []).map(cleanStep);
            byId.set(r.id, {
              ...initialDefaultProject,
              ...prior,
              ...r,
              // A row still saying `analyzing` for a run the harness has already
              // told us is gone would re-lock the workspace on every refresh.
              status: reconciled.current.has(r.id) ? 'ready' : r.status,
              // Persisted steps are the OTHER door into this component tree, and
              // rows written before the server redactor still carry code. One
              // allow-list, every ingestion point.
              steps: rowSteps.length ? rowSteps : (prior?.steps ?? []),
              findings: (r.findings ?? []).length ? r.findings : (prior?.findings ?? []),
              dataset: r.dataset ?? prior?.dataset ?? null,
              nextActionOptions: [],
              models: [],
            } as Project);
          }
          // Keep any local-only workspace the user is mid-way through.
          for (const l of local) {
            if (!byId.has(l.id) && (l.steps.length > 0 || l.objective)) byId.set(l.id, l);
          }
          return Array.from(byId.values());
        });
        // Which workspace to open, in order: the one already open, the one you
        // were last in, then the newest. The middle clause is the fix — without
        // it every reload dropped the user into `rows[0]`, which on a machine
        // with fifty workspaces is a different workspace than the one they were
        // reading. A stored id for a workspace that has since been deleted
        // simply fails the membership test and falls through.
        setActiveProjectId((cur) => {
          if (rows.some((r: Project) => r.id === cur)) return cur;
          const remembered = LS.read<string>(ACTIVE_KEY);
          if (remembered && rows.some((r: Project) => r.id === remembered)) return remembered;
          return rows[0].id;
        });
      } catch (e) {
        lastReason = e instanceof Error ? e.message : String(e);
        // A ONE-SHOT load that happens to land during a backend restart left the
        // switcher permanently empty — six saved workspaces on disk, none on
        // screen, and no way back without a manual refresh. Retry instead of
        // treating a transient outage as "there is nothing here".
        if (!cancelled && attempt < RETRIES) {
          const wait = 400 * 2 ** attempt;
          window.setTimeout(() => void load(attempt + 1), wait);
          return;
        }
        // Every retry is spent. Record WHY the list is empty, so the screen
        // does not tell a user with six saved workspaces that they have none.
        if (!cancelled) {
          setProjectsError(
            `Could not read your workspaces from ${BACKEND} after ${RETRIES + 1} attempts` +
              (lastReason ? ` — ${lastReason}.` : '.')
          );
          // For whoever opens the console next, printed beside the misleading
          // error itself: a 500 on this route is returned before CORSMiddleware
          // adds its headers, so the browser reports a CORS failure for what is
          // actually a server-side exception. Two people have now gone hunting
          // for a proxy problem that does not exist.
          console.warn(
            `[Labrynn] GET ${BACKEND}/api/projects failed (${lastReason}). If the console ` +
              'above blames CORS, check the backend log first: a 500 on this route loses ' +
              'its CORS headers on the way out and is reported by the browser as a CORS error.'
          );
          setProjectsSettled(true);
        }
      } finally {
        if (!cancelled) setHydrated(true);
      }
    };

    void load(0);
    // Re-check when the tab regains focus: the usual way a user notices the
    // list is wrong is by coming back to it.
    const onFocus = () => void load(0);
    window.addEventListener('focus', onFocus);
    return () => {
      cancelled = true;
      window.removeEventListener('focus', onFocus);
    };
  }, []);

  // Reload the transcript when the open workspace changes. A workspace that has
  // never been chatted to legitimately returns [], which is not an error.
  useEffect(() => {
    // EVERYTHING that belongs to the workspace you were in goes now. The live
    // stream is closed first: a run whose connection dies AFTER a switch used to
    // write "I lost contact with the run" into whichever transcript happened to
    // be on screen, and its retry banner into whichever header. That is a
    // workspace showing you someone else's work, which is the worst thing a
    // multi-workspace product can do.
    sseDisposer.current?.();
    sseDisposer.current = null;
    streamedProject.current = null;
    attachedTo.current = null;
    setStreamStatus({ state: 'idle' });
    setRunPhase(null);
    setTrainingProgress(null);
    setLastFrameAt(null);
    setRunStartedAt(null);
    // The approval card, restored synchronously — before the transcript request
    // that may never answer. Candidates are persisted nowhere server-side, so
    // hanging their recovery off a successful message load meant a backend blip
    // took the whole ask-before-downloading flow with it.
    // RESTORED ONLY IF THE CONVERSATION HAS NOT MOVED PAST IT. The stamp is the
    // transcript length when the offer was made; the check happens once the
    // messages land, below, because until then there is nothing to compare to.
    const cachedOffer = activeProjectId
      ? LS.read<{ at: number; list: SourceCandidate[] }>(OFFERED_KEY(activeProjectId))
      : null;
    pendingOffer.current = cachedOffer?.list?.length ? cachedOffer : null;
    setOfferedSources(cachedOffer?.list?.length ? cachedOffer.list : null);
    setActivePlan(null);
    activePlanId.current = null;
    // Drop what belongs to the workspace we just left, KEEP what belongs to this
    // one: the welcome screen creates a workspace and sends its first message in
    // the same tick, so a blanket clear would wipe the turn the user just typed.
    // Every row carries its own projectId, so no guess is needed.
    setMessages((prev) => prev.filter((m) => m.projectId === activeProjectId));
    if (!activeProjectId) {
      setMessagesLoading(false);
      return;
    }
    let cancelled = false;
    const forProject = activeProjectId;
    const seq = transcriptSeq.current;
    setMessagesLoading(true);
    (async () => {
      try {
        const { fetchMessagesAPI } = await import('@/lib/api');
        const rows = await fetchMessagesAPI(forProject);
        // Two guards, not one: `cancelled` covers the effect being torn down,
        // and the id comparison covers a response that resolves after the user
        // has already moved on.
        if (cancelled || activeIdRef.current !== forProject) return;
        // Server rows, plus any client-side notice this session has already
        // written for THIS workspace. Without the second half a transcript load
        // that resolves late silently erased the sentence explaining why the
        // workspace had just unlocked itself.
        if (transcriptSeq.current === seq)
          setMessages((prev) => [
            ...rows,
            ...prev.filter(
              (m) => m.role === 'system' && m.id.startsWith('local-') && m.projectId === forProject
            ),
          ]);
        transcriptLength.current = rows.length;
        // NOW THE STALENESS CHECK CAN BE MADE. An offer made when the
        // transcript was 7 messages long, restored against a transcript of 13,
        // is a question the user answered by asking something else. Dropping it
        // here rather than hiding it also clears the cache, so it does not
        // return on the next reload either.
        const held = pendingOffer.current;
        if (held && rows.length > held.at) {
          pendingOffer.current = null;
          setOfferedSources(null);
          LS.write(OFFERED_KEY(forProject), null);
        }
        // THE LAST TURN'S OFFER, OR NONE. The server persists `offered` on the
        // message that made it, and this used to scan the WHOLE transcript for
        // the most recent message carrying one — which finds an offer from four
        // turns ago just as happily as one from the last turn, and then
        // reinstated it over the staleness check above. That is why the sources
        // card kept coming back after a reload: two restore paths, and the
        // second one did not care when the question had been asked.
        //
        // An offer is live only if it belongs to the newest agent message. Once
        // the user has said something else, they answered it by moving on.
        const lastAgent = [...rows].reverse().find((m) => m.role !== 'user');
        const fromMessage = lastAgent?.offered?.length ? lastAgent.offered : null;
        if (fromMessage) {
          setOfferedSources(fromMessage);
        } else if (held && rows.length > held.at) {
          // Already cleared above; nothing to restore and nothing to re-add.
        }
      } catch {
        if (!cancelled && transcriptSeq.current === seq) setMessages([]);
      } finally {
        // Same guard: a turn that landed while this was in flight owns the
        // spinner now, and clearing it here made the agent's "Reading that as…"
        // row vanish in the middle of its own turn.
        if (!cancelled && transcriptSeq.current === seq) setMessagesLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeProjectId]);

  // The figures the last turn showed, recovered from the harness.
  //
  // `artifacts` was React-only: the chat response carried them and a reload
  // dropped them, so a measured figure lived exactly as long as the tab did.
  // Its OWN effect rather than a line in the transcript loader above, because
  // that loader's catch does `setMessages([])` — a figure that failed to load
  // would have taken the whole conversation with it. A reply is worth more
  // than its illustrations, which is the same trade `_artifacts_for` makes on
  // the server.
  useEffect(() => {
    if (!activeProjectId) return;
    let cancelled = false;
    const forProject = activeProjectId;
    void (async () => {
      try {
        const { fetchArtifactsAPI } = await import('@/lib/api');
        const figures = await fetchArtifactsAPI(forProject);
        if (!cancelled && activeIdRef.current === forProject) {
          setArtifacts(figures);
        }
      } catch {
        // Nothing. [] is the common case and the panel renders nothing for it,
        // so a failed load and an empty workspace look the same on purpose.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeProjectId]);

  // The plan waiting on your approval, recovered from the harness.
  //
  // `GET /api/projects/{id}/plans` has always existed and the frontend never
  // called it, so the card that stands between a question and a sandbox run was
  // React-only: it died on reload while the agent's own persisted message still
  // read "hit Run on the card".
  useEffect(() => {
    if (!activeProjectId) return;
    let cancelled = false;
    const forProject = activeProjectId;
    void (async () => {
      try {
        const { fetchProjectPlansAPI } = await import('@/lib/api');
        const rows = await fetchProjectPlansAPI(forProject);
        if (cancelled || activeIdRef.current !== forProject) return;
        // ONLY the newest. Every earlier plan in this workspace is superseded
        // by definition, and the server cannot tell us which have been run —
        // `plans.run_id` stays null for a plan the chat filed even after the
        // agent executes it — so walking the list would resurrect every plan
        // the user ever declined, one per decline.
        const pending = rows[0];
        if (!pending) return;
        if (pending.runId || pending.divergence?.length) return;
        if (new Set(handledPlans()).has(pending.id)) return;
        setActivePlan((cur) => {
          if (cur) return cur; // a fresh turn beat us to it; that one is newer
          activePlanId.current = pending.id;
          return pending.plan;
        });
      } catch {
        // The card is a convenience, not the transcript. Its absence is already
        // visible; a banner about it would be noise.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeProjectId]);

  // The framing the user last answered for THIS workspace. Reopening the modal
  // on a workspace with saved answers must show them, not a blank question set.
  // Read on OPEN, not on every workspace switch: the endpoint answers 404 for
  // a workspace that has never been framed, and a 404 on every navigation is
  // console noise that hides the errors worth seeing.
  useEffect(() => {
    if (!activeProjectId || !isSocraticModalOpen) return;
    let cancelled = false;
    setFramingSaveState({ state: 'idle' });
    void (async () => {
      const { fetchSocraticAPI } = await import('@/lib/api');
      // Returns null unless the body is really a framing OBJECT with a question
      // list — the endpoint has been measured answering 200 with a Python repr
      // STRING, which used to be cast straight to SocraticFraming and left the
      // modal spinning on `[]` questions forever.
      const saved = await fetchSocraticAPI(activeProjectId, 'framing');
      if (cancelled) return;
      if (saved) {
        setSocraticFraming(saved as unknown as SocraticFraming);
        setFramingStatus({ state: 'ready' });
      }
      // No `else`: nothing saved is not a failure, and the caller that opened
      // the modal has already asked for a fresh set. Overwriting the status
      // here would report its in-flight request as an empty result.
    })();
    return () => {
      cancelled = true;
    };
  }, [activeProjectId, isSocraticModalOpen]);

  /** Create a workspace that exists in SQLite, not just in React state. */
  const createProjectAsync = async (name: string, objective = ''): Promise<string> => {
    const { createProjectAPI } = await import('@/lib/api');
    const row = await createProjectAPI(name, objective);
    const proj: Project = { ...initialDefaultProject, ...row, id: row.id } as Project;
    setProjects((prev) => [proj, ...prev.filter((p) => p.id !== row.id)]);
    setActiveProjectId(row.id);
    return row.id;
  };

  const createProject = (name: string, description: string): string => {
    const newId = `proj-${Date.now().toString(36)}`;
    const newProj: Project = {
      id: newId,
      name,
      description,
      createdAt: new Date().toISOString(),
      autonomyMode: 'autonomous',
      constraints: PLACEHOLDER_CONSTRAINTS,
      dataset: null,
      objective: '',
      status: 'idle',
      steps: [],
      findings: [],
      nextActionOptions: [],
      models: [],
    };

    setProjects((prev) => [newProj, ...prev]);
    setActiveProjectId(newId);
    return newId;
  };

  const renameProject = async (id: string, name: string): Promise<void> => {
    const trimmed = name.trim();
    if (!trimmed) return;
    const { renameProjectAPI } = await import('@/lib/api');
    // Server first: an optimistic rename that fails leaves the switcher showing
    // a name the workspace does not have.
    await renameProjectAPI(id, trimmed);
    setProjects((prev) => prev.map((p) => (p.id === id ? { ...p, name: trimmed } : p)));
  };

  const setMode = async (id: string, mode: 'build' | 'execute'): Promise<void> => {
    const { setProjectModeAPI } = await import('@/lib/api');
    await setProjectModeAPI(id, mode);
    // Optimism only AFTER the server agreed. The mode is a permission, and a
    // UI that shows "execute" while the server still allows the agent is
    // exactly the disagreement this feature exists to remove.
    setProjects((cur) => cur.map((p) => (p.id === id ? { ...p, mode } : p)));
  };

  const deleteProject = async (id: string): Promise<void> => {
    // Remove server-side first; if that fails we keep the workspace rather than
    // hiding a project that still exists in the database.
    const { deleteProjectAPI } = await import('@/lib/api');
    await deleteProjectAPI(id);

    setProjects((prev) => {
      const remaining = prev.filter((p) => p.id !== id);
      if (id === activeProjectId) {
        // Empty string is a valid state: no workspace open.
        setActiveProjectId(remaining[0]?.id ?? '');
      }
      return remaining;
    });
  };

  const selectProject = (id: string) => {
    setActiveProjectId(id);
    // A workspace opens on what it is DOING; the Brief is where the store
    // switches you when a run finishes.
    setActiveCanvasTab('data');
    // A table measured in one workspace must never appear under another's
    // conversation. Cleared on switch rather than filtered at render, because
    // filtering would need the artefact to carry a project id and it does not.
    setArtifacts([]);
  };

  // `projectId` is optional and defaults to the open workspace. The welcome
  // screen must pass it explicitly: it creates a workspace and uploads in the
  // same tick, and `activeProjectId` still holds the PREVIOUS id at that point,
  // so the profile was applied to the wrong workspace (or to none at all) while
  // the file went to the right directory on disk.
  const updateDataset = (dataset: DatasetProfile, projectId?: string) => {
    const target = projectId || activeProjectId;
    setProjects((prev) =>
      prev.map((p) =>
        p.id === target
          ? {
              ...p,
              dataset,
              status: 'idle',
              steps: [],
              findings: [],
              nextActionOptions: [],
              models: [],
            }
          : p
      )
    );
  };

  const updateObjective = (objective: string, projectId?: string) => {
    const target = projectId || activeProjectId;
    setProjects((prev) => prev.map((p) => (p.id === target ? { ...p, objective } : p)));
  };

  const updateConstraints = (constraints: OperationalConstraints) => {
    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, constraints } : p))
    );
  };

  const updateAutonomyMode = (autonomyMode: AutonomyMode) => {
    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, autonomyMode } : p))
    );
  };

  /** Subscribe to the live run stream. One definition, both engines.
   *
   * Takes the project id explicitly: the recovery path below runs during
   * hydration, when `activeProjectId` has not settled, and the callbacks used
   * to write a run's steps into whichever workspace happened to be open.
   */
  const subscribe = async (pid?: string) => {
    const target = pid || activeProjectId;
    if (!target) return;
    const { connectWorkflowSSE } = await import('@/lib/api');
    sseDisposer.current?.();
    streamedProject.current = target;
    // So the recovery probe does not open a second stream behind this one.
    attachedTo.current = target;
    // Screen-level state — the status pill, the transcript, the canvas tab —
    // belongs to whatever workspace is OPEN, not to whichever run happens to
    // still be talking. Everything that writes it goes through this guard, so a
    // late frame for a workspace the user has left is dropped instead of
    // rendered over the one they are reading.
    const ifOpen = (fn: () => void) => {
      if (activeIdRef.current === target) fn();
    };
    ifOpen(() => {
      setStreamStatus({ state: 'live' });
      setRunStartedAt(Date.now());
      setLastFrameAt(null);
      setRunPhase(null);
      setTrainingProgress(null);
    });
    const patch = (fn: (p: Project) => Project) =>
      setProjects((prev) => prev.map((p) => (p.id === target ? fn(p) : p)));
    /** RETAINED, not read-once. The outcome used to be consumed for one
     *  sentence and dropped, so no component could ask whether the run
     *  delivered. It rides on the workspace row, which is what survives a
     *  tab switch; `/state` re-hydrates it on reload. */
    const setLastOutcome = (outcome: RunOutcome) =>
      patch((p) => ({ ...p, lastOutcome: outcome }));

    /** Both failure exits land here: unlock the composer, say what happened.
     *  The old code left `status: 'analyzing'` and a breathing dot forever. */
    const stop = (sentence: string) => {
      patch((p) => ({ ...p, status: 'ready' }));
      if (activeIdRef.current !== target) return;
      setMessages((prev) => [
        ...prev,
        {
          id: `local-sse-${Date.now()}`,
          projectId: target,
          role: 'system',
          content: sentence,
          stepId: null,
          createdAt: new Date().toISOString(),
        },
      ]);
    };

    sseDisposer.current = connectWorkflowSSE(target, {
      onFrame: () => ifOpen(() => setLastFrameAt(Date.now())),
      onPhase: (phase) => ifOpen(() => setRunPhase(phase)),
      onTrainingProgress: (progress) => ifOpen(() => setTrainingProgress(progress)),
      onStep: (step) => {
        ifOpen(() => setRunPhase(null));
        ifOpen(() => setTrainingProgress(null));
        patch((p) => ({ ...p, steps: [...p.steps.filter((x) => x.id !== step.id), step] }));
      },
      onFinding: (finding) => {
        patch((p) => ({
          ...p,
          findings: [...p.findings.filter((f) => f.id !== finding.id), finding],
        }));
      },
      onActionOptions: (actionOptions, models) => {
        patch((p) => ({
          ...p,
          nextActionOptions: actionOptions,
          models: models.length ? models : p.models,
        }));
      },
      onSynthesis: (synthesis) => patch((p) => ({ ...p, synthesis })),
      onResearchState: (researchProgramState) => patch((p) => ({ ...p, researchProgramState })),
      onContextUsage: (contextUsage) => patch((p) => ({ ...p, contextUsage })),
      onComplete: (outcome) => {
        streamedProject.current = null;
        patch((p) => ({ ...p, status: 'ready', lastOutcome: outcome }));
        setLastOutcome(outcome);
        ifOpen(() => {
          setStreamStatus({ state: 'idle' });
          setRunPhase(null);
          setTrainingProgress(null);
          // THE DELIVERABLE, where the eye is: the run card in the
          // conversation, read from /state the moment the run ends. The store
          // used to switch the rail to Brief; the Activity rail now shows the
          // mark's terminal state instead, and the transcript (where the
          // question was asked) shows the answer. A file tab that was open
          // closes so the card is on screen.
          setActiveCanvasTab('activity');
          setActiveFile(null);
          runStateSeq.current += 1;
          void loadRunState(target, runStateSeq.current);
        });
        // A RUN THAT ENDED IS NOT A RUN THAT ANSWERED.
        //
        // This handler used to do only the four lines above, so every ending
        // looked the same on screen: a run that hit its step ceiling having
        // grounded nothing, one whose answer the gate refused, and one that
        // answered the question all left the workspace `ready` and silent. The
        // harness ships the door it left by and a written explanation of what
        // was missing; none of it reached the user.
        //
        // `complete` is the only status that means the objective was answered —
        // `partial` (measurements, no conclusion) and `failed` both need
        // saying. The explanation is the harness's own sentence, not one
        // invented here, so it stays true as the stop reasons change.
        if (outcome.runStatus && outcome.runStatus !== 'complete') {
          stop(
            outcome.stoppedExplanation ||
              `The run ended without answering (${outcome.stoppedReason || outcome.runStatus}).`
          );
        }
      },
      onLive: () => ifOpen(() => setStreamStatus({ state: 'live' })),
      onReconnecting: (attempt, max) =>
        ifOpen(() => setStreamStatus({ state: 'reconnecting', attempt, max })),
      onError: (err) => {
        // The RUN failed and said so. That is an answer, not a lost connection.
        streamedProject.current = null;
        ifOpen(() => setStreamStatus({ state: 'idle' }));
        ifOpen(() => setTrainingProgress(null));
        stop(
          'The investigation stopped before it finished. ' +
            (err instanceof Error ? err.message : String(err ?? 'the harness reported an error'))
        );
      },
      onLost: (reason) => {
        // Recovery is over and it failed. Nothing further will arrive on this
        // stream, so the workspace must not keep claiming to be working.
        streamedProject.current = null;
        ifOpen(() => setStreamStatus({ state: 'lost', reason }));
        ifOpen(() => setTrainingProgress(null));
        stop(
          `I lost contact with the run — ${reason}. Anything it had already ` +
            'reported is above. The run may still be finishing on the server: ' +
            'reload to pick it up, or ask again to start over.'
        );
      },
    });
  };

  /** The latest run as persisted: answer, outcome, gate, report, steps.
   *  Read on open and when a run ends. Guarded by sequence AND by the open
   *  workspace, like every other async write in this file. */
  const loadRunState = async (pid: string, seq: number) => {
    setRunStateLoading(true);
    setRunStateError(null);
    try {
      const { fetchRunStateAPI } = await import('@/lib/run');
      const state = await fetchRunStateAPI(pid);
      if (runStateSeq.current !== seq || activeIdRef.current !== pid) return;
      setRunState(state);
      // A reload has no `workflow_completed` to read; the persisted row says
      // how the last run ended, so the row on screen can too.
      if (state.runStatus) {
        setProjects((prev) =>
          prev.map((p) =>
            p.id === pid && !p.lastOutcome
              ? {
                  ...p,
                  lastOutcome: {
                    runStatus: state.runStatus,
                    stoppedReason: state.stoppedReason,
                    stoppedExplanation: state.stoppedExplanation,
                    stepCount: state.steps.length,
                    findingCount: null,
                    pipelineId: state.pipelineId,
                    pipelineNote: state.pipelineNote,
                  },
                }
              : p
          )
        );
      }
    } catch (e) {
      if (runStateSeq.current !== seq || activeIdRef.current !== pid) return;
      setRunStateError(e instanceof Error ? e.message : 'The run could not be read.');
    } finally {
      if (runStateSeq.current === seq) setRunStateLoading(false);
    }
  };
  const reloadRunState = useCallback(() => {
    if (!activeIdRef.current) return;
    runStateSeq.current += 1;
    void loadRunState(activeIdRef.current, runStateSeq.current);
  }, []);

  // On open: the run that ran last, and nothing of the workspace just left.
  useEffect(() => {
    setRunState(null);
    setRunStateError(null);
    setLastFrameAt(null);
    setRunStartedAt(null);
    if (!hydrated || !activeProjectId) return;
    runStateSeq.current += 1;
    void loadRunState(activeProjectId, runStateSeq.current);
  }, [activeProjectId, hydrated]);

  /** The harness has no such run. Reconcile the workspace to that fact.
   *
   *  Not a lost connection and not a retry: the server answered, and its answer
   *  was "that run is not here". Retrying into it is how the workspace came to
   *  sit at "Investigating · retrying (4/4)" with a locked composer for a run
   *  that had died with a process minutes earlier.
   */
  const markRunGone = (pid: string) => {
    reconciled.current.add(pid);
    setProjects((prev) => prev.map((p) => (p.id === pid ? { ...p, status: 'ready' } : p)));
    if (activeIdRef.current !== pid) return;
    setStreamStatus({
      state: 'lost',
      reason: 'the harness has no record of that run',
      headline: 'run no longer on the server',
    });
    setMessages((prev) => [
      ...prev,
      {
        id: `local-gone-${Date.now()}`,
        projectId: pid,
        role: 'system',
        content:
          'That run is not on the server any more — the harness was restarted while it ' +
          'was in flight, so it did not finish and nothing further will arrive. Whatever ' +
          'it reported before then is above. Ask again to start it over.',
        stepId: null,
        createdAt: new Date().toISOString(),
      },
    ]);
  };

  // A workspace the server still has at `analyzing`. ASK FIRST.
  //
  // The persisted row outlives the process that was doing the analysing, so
  // `analyzing` on a fresh page load means "a run was in flight when we last
  // wrote this", not "a run is in flight". An EventSource cannot read a status
  // code, so attaching blind made a 404 and a dropped cable look identical: four
  // retries, nine seconds, and a terminal "retrying" state. One probe separates
  // them, and each answer gets the behaviour it deserves.
  useEffect(() => {
    if (!hydrated || !activeProjectId) return;
    if (attachedTo.current === activeProjectId) return;
    if (reconciled.current.has(activeProjectId)) return;
    const p = projects.find((x) => x.id === activeProjectId);
    if (p?.status !== 'analyzing') return;
    const target = activeProjectId;
    attachedTo.current = target;
    let cancelled = false;
    void (async () => {
      const { probeRunAlive } = await import('@/lib/api');
      const state = await probeRunAlive(target);
      if (cancelled || activeIdRef.current !== target) return;
      if (state === 'gone') {
        markRunGone(target);
        return;
      }
      // 'live' replays the backlog and any terminal event; 'unreachable' means
      // the backend is down, and the retry ladder is exactly right for that.
      void subscribe(target);
    })();
    return () => {
      cancelled = true;
    };
  }, [hydrated, activeProjectId, projects]);

  const startInvestigation = async (objectiveText?: string) => {
    if (!activeProject || !activeProject.dataset) return;

    // The caller may hold an objective React has not committed yet — the
    // framing modal applies one and launches in the same tick, so
    // `activeProject.objective` is still the previous value here.
    //
    // What is NOT done any more: substituting "Identify high variance drivers
    // and evaluate feasible model alternatives." for an empty one. That string
    // was POSTed to /api/workflows/start as the scientist's own objective, was
    // PERSISTED, and was rendered afterwards as the stated purpose of the run.
    const objective = (objectiveText || activeProject.objective || '').trim();
    if (!objective) {
      setProjects((prev) =>
        prev.map((p) =>
          p.id === activeProjectId
            ? {
                ...p,
                status: 'idle',
                steps: [
                  ...p.steps,
                  {
                    id: `step-${Date.now()}`,
                    timestamp: new Date().toTimeString().split(' ')[0],
                    type: 'OBSERVATION',
                    title: 'No objective to investigate',
                    description:
                      'This workspace has no objective, and a run is only as good as the ' +
                      'question it was given. Say what you want to find out, then start it.',
                  } as InvestigationStep,
                ],
              }
            : p
        )
      );
      return;
    }

    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, status: 'analyzing', steps: [], findings: [] } : p))
    );

    try {
      const { fetchSystemStatusAPI, startWorkflowAPI } = await import('@/lib/api');
      // /health, not the liveness ping: it answers the same question AND
      // carries `limits`, which is what the sandbox will actually enforce.
      // The constraints POSTed here used to be the browser's own invention
      // (maxRamMb 1024 / maxTimeMin 10, made up at workspace creation), sent as
      // though the user had chosen them.
      let status: SystemStatus | null = null;
      try {
        status = await fetchSystemStatusAPI();
      } catch (e) {
        console.warn('Could not read /health before starting:', e);
      }

      if (status) {
        const constraints = status.limits
          ? {
              ...activeProject.constraints,
              maxRamMb: status.limits.maxRamMb,
              maxTimeMin: status.limits.maxTimeMin,
            }
          : activeProject.constraints;
        // Real Backend LangGraph Execution
        await startWorkflowAPI({
          projectId: activeProjectId,
          objective,
          dataset: activeProject.dataset,
          constraints,
          autonomyMode: activeProject.autonomyMode,
        });

        // Keep the workspace's own copy honest too, so nothing downstream
        // renders the placeholder pair as a limit anybody agreed to.
        setProjects((prev) =>
          prev.map((p) =>
            p.id === activeProjectId ? { ...p, objective, constraints } : p
          )
        );

        // subscribe() closes any previous stream before opening this one.
        await subscribe(activeProjectId);
        return;
      }
    } catch (e) {
      console.error('Failed to start investigation:', e);
    }

    // No backend, no investigation. Labrynn previously fabricated a complete
    // run in the browser here — invented steps, stdout, findings and model
    // scores — and rendered it through the same components as real results,
    // so a dead backend looked like a successful analysis. Surface the failure.
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              status: 'idle',
              steps: [
                {
                  id: `step-${Date.now()}`,
                  timestamp: new Date().toTimeString().split(' ')[0],
                  type: 'OBSERVATION',
                  title: 'Backend unreachable',
                  description:
                    `Could not reach the Labrynn backend at ${BACKEND}, so no analysis was run. ` +
                    'Start it with: cd backend && ./run.sh (or uvicorn app.main:app --port 8000).',
                } as InvestigationStep,
              ],
              findings: [],
              nextActionOptions: [],
              models: [],
            }
          : p
      )
    );
  };

  const executeNextAction = (actionId: string) => {
    if (!activeProject) return;
    const projectId = activeProject.id;
    const action = activeProject.nextActionOptions.find((a) => a.id === actionId);
    if (!action) return;

    // Dispatch and report what actually happened. This previously fired the
    // request fire-and-forget with an empty catch, then unconditionally
    // appended a fabricated success step ("Exit code: 0") whether or not the
    // backend ever ran anything.
    const timeStr = new Date().toTimeString().split(' ')[0];
    const pendingId = `step-${Date.now()}`;

    setProjects((prev) =>
      prev.map((p) =>
        p.id === projectId
          ? {
              ...p,
              status: 'analyzing',
              steps: [
                ...p.steps,
                {
                  id: pendingId,
                  timestamp: timeStr,
                  type: 'EXECUTION',
                  title: `Dispatching: ${action.title}`,
                  description: action.rationale,
                } as InvestigationStep,
              ],
              nextActionOptions: p.nextActionOptions.filter((a) => a.id !== actionId),
            }
          : p
      )
    );

    import('@/lib/api')
      .then(({ dispatchWorkflowAction }) => dispatchWorkflowAction(projectId, actionId))
      .then(() => {
        // Results arrive over the existing SSE stream; leave the step as the
        // record of the dispatch rather than claiming an outcome here.
        setProjects((prev) =>
          prev.map((p) =>
            p.id === projectId
              ? {
                  ...p,
                  steps: p.steps.map((s) =>
                    s.id === pendingId
                      ? { ...s, title: `Queued: ${action.title}`, description: `${action.rationale} — accepted by the harness; results will stream in.` }
                      : s
                  ),
                }
              : p
          )
        );
      })
      .catch((err) => {
        setProjects((prev) =>
          prev.map((p) =>
            p.id === projectId
              ? {
                  ...p,
                  status: 'ready',
                  steps: p.steps.map((s) =>
                    s.id === pendingId
                      ? {
                          ...s,
                          title: `Failed: ${action.title}`,
                          description: `The harness rejected or could not receive this action: ${String(err?.message || err)}`,
                        }
                      : s
                  ),
                  // Put the option back so the user can retry.
                  nextActionOptions: [...p.nextActionOptions, action],
                }
              : p
          )
        );
      });
  };

  const submitCustomPrompt = async (prompt: string, refs: ResourceRef[] = []) => {
    if (!activeProjectId || !prompt.trim()) return;
    const text = prompt.trim();
    await sendTurn(activeProjectId, text, refs);
  };

  /**
   * One conversational turn, transcript-first.
   *
   * Takes the project id explicitly rather than reading `activeProjectId` from
   * the closure: the welcome screen creates a workspace and immediately sends
   * the first message, and React has not committed the new id by then.
   *
   * The agent's answer used to be pushed into `project.steps` as a FINDING,
   * which renders in the ACTIVITY panel, not the conversation — so a reply that
   * arrived correctly was still invisible. Both sides of the turn are persisted
   * server-side; this just mirrors the rows the backend returns.
   */
  /** Run the proposed plan. The ONLY thing that spends sandbox time. */
  /** Start the agent loop, streaming its steps over the same SSE channel.
   *
   * Shares `subscribe()` with the deterministic path so both engines report
   * through one mechanism — a second streaming path is how the two would come
   * to disagree about what a run did.
   */
  const startAgentRun = async (planId: string | null) => {
    if (!activeProjectId) return;
    setStreamStatus({ state: 'idle' });
    setRunPhase(null);
    setTrainingProgress(null);
    setLastFrameAt(null);
    setRunStartedAt(Date.now());
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId ? { ...p, status: 'analyzing', steps: [], findings: [] } : p
      )
    );
    try {
      const { startAgentRunAPI } = await import('@/lib/api');
      await startAgentRunAPI(activeProjectId, {
        objective: activeProject?.objective || undefined,
        planId: planId ?? undefined,
      });
      await subscribe(activeProjectId);
    } catch (e) {
      setProjects((prev) =>
        prev.map((p) => (p.id === activeProjectId ? { ...p, status: 'ready' } : p))
      );
      setMessages((prev) => [
        ...prev,
        {
          id: `local-agent-${Date.now()}`,
          projectId: activeProjectId,
          role: 'system',
          content: `I couldn't start that run. ${e instanceof Error ? e.message : String(e)}`,
          stepId: null,
          createdAt: new Date().toISOString(),
        },
      ]);
    }
  };

  /** Execute the approved plan.
   *
   * This used to call `startInvestigation()`, which starts the DETERMINISTIC
   * graph — a fixed profile/hypothesise/execute sequence that ignores the plan
   * entirely. So the user approved "screen_leakage, train_model, summarise" and
   * the harness ran something else, trained nothing, and saved nothing. The
   * agent loop is the engine that executes a plan's steps, so that is what
   * `Run this` starts.
   */
  const runPlan = () => {
    const planId = activePlanId.current;
    // Both exits record the decision locally: the card is restored from
    // `GET /plans` now, and the server does not mark a filed plan as executed,
    // so without this a plan you already ran or declined comes straight back on
    // the next reload.
    markPlanHandled(planId);
    setActivePlan(null);
    void startAgentRun(planId);
  };

  /** Decline the plan. The objective stays, so a reworded ask starts fresh. */
  const dismissPlan = () => {
    markPlanHandled(activePlanId.current);
    setActivePlan(null);
    activePlanId.current = null;
  };

  const sendTurn = async (
    projectId: string,
    text: string,
    refs: ResourceRef[] = [],
    /** Set only when this turn is the answer to a clarify question. */
    answersClarify?: string
  ): Promise<void> => {
    const optimistic: ChatMessage = {
      id: `local-${Date.now()}`,
      projectId,
      role: 'user',
      content: text,
      stepId: null,
      createdAt: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimistic]);
    setMessagesLoading(true);
    setThinking(null);
    // A new question supersedes the last proposal. Recorded, or the superseded
    // plan would be restored from `GET /plans` on the next reload.
    markPlanHandled(activePlanId.current);
    activePlanId.current = null;
    setActivePlan(null);
    rememberOffered(projectId, null);
    // A suggested next action belongs to the state that produced it. If the user
    // asks a new question, leaving old route buttons visible invites Labrynn to
    // execute yesterday's recovery/action against today's intent.
    setProjects((prev) =>
      prev.map((p) => (p.id === projectId ? { ...p, nextActionOptions: [] } : p))
    );

    try {
      const { sendChatAPI } = await import('@/lib/api');
      const result = await sendChatAPI(projectId, text, refs, undefined, answersClarify);
      // The user may have switched workspaces during the turn. Both halves of
      // the answer are persisted server-side, so dropping them here loses
      // nothing — writing them into the workspace now on screen would put one
      // conversation's reply under another's question.
      if (activeIdRef.current !== projectId) return;

      // ASSIGNED, not set-when-truthy. Null means the turn was not blocked,
      // which is the common case, and a question that outlived the turn that
      // asked it would be answered against a reply it was never about.
      setPendingClarify(result.clarify ?? null);
      setUnresolvedRefs(result.resources?.missing ?? []);
      // Tables the harness derived from this workspace's MEASURED step output.
      // Response-level rather than per-message: they are derived from the
      // project's steps, so they describe what the workspace has measured
      // rather than what any single reply said. Assigned for the same reason —
      // the newest answer is complete, and merging would keep a table whose
      // measurement has since been superseded.
      setArtifacts(result.artifacts ?? []);
      const agentRow = [...result.messages].reverse().find((m) => m.role === 'agent');
      if (agentRow && result.artifacts?.length) {
        const mapped = artifactsByMessage(result.messages, result.artifacts);
        const legacy = result.artifacts.filter(
          (item) => !('sourceStepId' in item) || !item.sourceStepId
        );
        setMessageArtifacts((prev) => ({
          ...prev,
          ...mapped,
          ...(legacy.length ? { [agentRow.id]: legacy } : {}),
        }));
      }
      // WHETHER THIS ANSWER COULD BE VERIFIED, off the typed channel rather
      // than parsed out of the prose. The server decides it from what the RUN
      // recorded — see `converse.conclusion` — and ships it as a part kind;
      // the client only reads it.
      const verdictPart = result.parts?.find((p) =>
        ['measured', 'unverified', 'not_attempted'].includes(p.kind)
      );
      if (agentRow && verdictPart) {
        setMessageConclusion((prev) => ({ ...prev, [agentRow.id]: verdictPart.kind }));
      }

      // Swap the optimistic row for the persisted pair — WITHOUT re-adding a
      // row the transcript load already wrote.
      //
      // The first question on a new workspace rendered TWICE, with React's
      // "two children with the same key" error over the composer, because the
      // backend persists the user row immediately: the workspace-switch
      // transcript load resolves during the ~20 s turn and writes `[userRow]`,
      // then this merge appended `[userRow, agentRow]` on top of it. The
      // optimistic filter is by a `local-` id and never saw the server row.
      // Deduping by id is what makes the merge correct no matter which of the
      // two requests lands first.
      setMessages((prev) => {
        const incoming = new Set(result.messages.map((m) => m.id));
        return [
          ...prev.filter((m) => m.id !== optimistic.id && !incoming.has(m.id)),
          ...result.messages,
        ];
      });
      // Now — not at the top of this function — invalidate any transcript load
      // still in flight. Bumping it before the effect captured it made the
      // guard a no-op: the effect read the ALREADY-incremented value, so
      // `transcriptSeq.current === seq` passed and the stale write went
      // through. Bumping it here is what the guard was always meant to do.
      transcriptSeq.current += 1;
      setActivePlan(result.plan);
      activePlanId.current = result.planId ?? null;
      setThinking(result.understanding ?? null);
      // The transcript grew by this turn and its reply. The stamp has to move
      // with it or the offer made BELOW would be born stale and dropped by the
      // check on the next reload.
      transcriptLength.current += 2;
      // The backend already probed these and downloaded none of them. Until
      // this line the field was returned and dropped, so the whole
      // ask-before-downloading flow existed only as prose in the reply.
      rememberOffered(projectId, result.offered?.length ? result.offered : null);
      resumeAfterFetch.current = result.offered?.length ? { projectId, prompt: text } : null;

      // The plan is PROPOSED, not executed. Auto-starting meant one vague
      // sentence ("analyze this file") spent twenty-five sandbox steps testing
      // every column pair before the user had said what they wanted to know.
      // The objective is recorded so the run is ready to go the moment they
      // confirm; `runPlan()` is what actually spends anything.
      if (result.shouldInvestigate) {
        updateObjective(text);
      }
    } catch (e) {
      // Say so IN THE CONVERSATION. This used to append an OBSERVATION step,
      // which the transcript filters out, so every failure was silent.
      transcriptSeq.current += 1;
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== optimistic.id),
        optimistic,
        {
          id: `local-err-${Date.now()}`,
          projectId,
          role: 'system',
          // WHICH failure. A 4xx means the harness was reached and refused —
          // blaming the connection there sends the reader to restart a server
          // that is working. `status` is set on the Error only when there was
          // an HTTP answer.
          content: (e as { status?: number } | null)?.status
            ? `The harness did not accept that message. ${
                e instanceof Error ? e.message : String(e)
              }`
            : `I could not reach the Labrynn backend on ${BACKEND}, so this ` +
              `message was not processed. ${e instanceof Error ? e.message : String(e)}`,
          stepId: null,
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setMessagesLoading(false);
    }
  };

  /**
   * Fetch the links the user approved — or the one they pasted.
   *
   * Approval decides WHETHER to fetch; the backend still refuses to attach
   * anything that does not parse into rows, and says which. Both halves of that
   * answer are reported here, because "3 attached" and "3 attached, 2 were HTML
   * pages" are different facts.
   */
  /** The one writer for the candidate list: state and its cache together, so
   *  they cannot disagree about what is on screen. */
  const rememberOffered = (pid: string, list: SourceCandidate[] | null) => {
    setOfferedSources(list);
    // STAMPED WITH THE TURN IT BELONGS TO. An offer is a QUESTION the agent
    // asked at a particular moment — "nothing has been read from them yet, pick
    // the ones you want" — and the answer to it stops being wanted the moment
    // the user asks something else instead. Without the stamp the cache had no
    // way to know that, so a reload re-presented a question from four turns ago
    // as though it were the live one.
    if (pid) {
      LS.write(
        OFFERED_KEY(pid),
        list ? { at: transcriptLength.current, list } : null,
      );
    }
  };

  const approveSources = async (urls: string[]): Promise<void> => {
    const pid = activeProjectId;
    const wanted = urls.map((u) => u.trim()).filter(Boolean);
    if (!pid || wanted.length === 0) return;
    setFetchingSources(true);
    try {
      const { fetchApprovedSourcesAPI, appendMessageAPI } = await import('@/lib/api');
      const result = await fetchApprovedSourcesAPI(pid, wanted);
      const lines: string[] = [];
      if (result.attached.length) {
        lines.push(
          `Fetched and attached ${result.attached.length} source` +
            `${result.attached.length === 1 ? '' : 's'}:`
        );
        for (const c of result.attached) {
          const rows = (c.profile as { rowCount?: number } | undefined)?.rowCount;
          lines.push(
            `- ${c.title || c.url}` +
              (typeof rows === 'number' ? ` — ${rows.toLocaleString()} rows` : '') +
              (c.provenance?.url ? ` (from ${c.provenance.url})` : '')
          );
        }
      }
      if (result.failed.length) {
        if (lines.length) lines.push('');
        lines.push('These did not attach:');
        for (const c of result.failed) lines.push(`- ${c.url} — ${c.error}`);
      }
      if (!lines.length) lines.push('Nothing came back from that fetch.');

      const text = lines.join('\n');
      const saved = await appendMessageAPI(pid, 'system', text);
      setMessages((prev) => [
        ...prev,
        saved ?? {
          id: `local-fetch-${Date.now()}`,
          projectId: pid,
          role: 'system',
          content: text,
          stepId: null,
          createdAt: new Date().toISOString(),
        },
      ]);
      // Keep candidates that failed on screen so the user can retry or pick a
      // different one; clear the whole card once everything asked for landed.
      const attached = new Set(result.attached.map((c) => c.url));
      const left = (offeredSources ?? []).filter((c) => !attached.has(c.url));
      rememberOffered(pid, left.length ? left : null);
      if (result.attached.length) {
        // The profiled dataset on the project row may have changed.
        const { listProjectsAPI } = await import('@/lib/api');
        const rows = await listProjectsAPI().catch(() => null);
        const fresh = rows?.find((r: Project) => r.id === pid);
        if (fresh?.dataset) updateDataset(fresh.dataset, pid);
        const resume = resumeAfterFetch.current;
        resumeAfterFetch.current = null;
        if (resume?.projectId === pid) {
          await sendTurn(pid, result.resumePrompt || resume.prompt);
        }
      }
    } catch (e) {
      if (activeIdRef.current !== pid) return;
      setMessages((prev) => [
        ...prev,
        {
          id: `local-fetch-err-${Date.now()}`,
          projectId: pid,
          role: 'system',
          content: `I could not fetch that. ${e instanceof Error ? e.message : String(e)}`,
          stepId: null,
          createdAt: new Date().toISOString(),
        },
      ]);
    } finally {
      setFetchingSources(false);
    }
  };

  const dismissOffered = () => rememberOffered(activeProjectId, null);

  const resetActiveProjectDataset = () => {
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              dataset: null,
              status: 'idle',
              steps: [],
              findings: [],
              nextActionOptions: [],
              models: [],
            }
          : p
      )
    );
    setActiveCanvasTab('data');
  };

  /**
   * Ask the harness for the framing questions. A FAILURE SAYS IT FAILED.
   *
   * What was here: on any error — backend down, 422, timeout — this invented a
   * whole SocraticFraming client-side. A fake `session_id`, a fake
   * `recommended_focus`, and four questions carrying invented THRESHOLDS:
   * "A persistent >15% divergence across cohorts (p < 0.001)", "ROC-AUC > 0.85
   * under 1GB RAM", ">40% of variance", "controlling for account tenure". Those
   * are measurements. Nothing measured them, no dataset was consulted, and the
   * modal rendered them pixel-identically to the ones the harness generates —
   * which are real, and cite the file (see the live body for proj-e65a318f:
   * "Nothing has been measured for this objective yet"). A user answering the
   * invented set was pre-registering a falsifier against numbers this product
   * made up. It is the exact class `startInvestigation` above congratulates
   * itself on having deleted.
   *
   * There is no fallback question set. There is a reason, and the modal shows
   * it.
   */
  const runSocraticFraming = async (objectiveText?: string, intuitionText?: string): Promise<SocraticFraming | null> => {
    // No invented objective either. This defaulted to "Understand the primary
    // drivers of variance" and POSTed it as the scientist's own question, and
    // the questions that came back were framed around it.
    const targetObjective = (objectiveText || activeProject?.objective || '').trim();
    if (!targetObjective) {
      setSocraticFraming(null);
      setFramingStatus({
        state: 'error',
        message:
          'This workspace has no objective yet, and the questions are generated from it. ' +
          'Say what you want to find out first.',
      });
      return null;
    }
    setFramingStatus({ state: 'loading' });
    try {
      const { fetchSocraticFramingAPI } = await import('@/lib/api');
      const framing = await fetchSocraticFramingAPI({
        // Without this the backend's own `if req.projectId: save_socratic(...)`
        // never fires, so not even the QUESTIONS were persisted.
        projectId: activeProjectId || undefined,
        objective: targetObjective,
        dataset: activeProject?.dataset || null,
        scientistIntuition: intuitionText,
      });
      // The server can answer 200 with something that is not a framing. An
      // empty question list is not a question set, and rendering it produces
      // the same permanent spinner the repr bug did.
      if (!framing || !Array.isArray(framing.questions) || framing.questions.length === 0) {
        setSocraticFraming(null);
        setFramingStatus({
          state: 'error',
          message: 'The harness answered, but sent no questions back.',
        });
        return null;
      }
      setSocraticFraming(framing);
      setFramingStatus({ state: 'ready' });
      return framing;
    } catch (err) {
      console.warn('Failed to fetch socratic framing from backend:', err);
      setSocraticFraming(null);
      setFramingStatus({
        state: 'error',
        message: err instanceof Error ? err.message : String(err),
      });
      return null;
    }
  };

  const runHypothesisChallenge = async (hypothesis: string): Promise<HypothesisChallenge | null> => {
    try {
      const { challengeHypothesisAPI } = await import('@/lib/api');
      const challenge = await challengeHypothesisAPI({
        hypothesis,
        dataset: activeProject?.dataset || null,
      });
      setHypothesisChallenge(challenge);
      setProjects((prev) =>
        prev.map((p) => {
          if (p.id !== activeProjectId) return p;
          const currentChallenges = p.researchSession?.hypothesisChallenges || [];
          return {
            ...p,
            researchSession: {
              ...(p.researchSession || { objective: p.objective }),
              hypothesisChallenges: [
                ...currentChallenges.filter((c) => c.primary_hypothesis !== hypothesis),
                challenge,
              ],
            },
          };
        })
      );
      return challenge;
    } catch (err) {
      console.warn('Failed to challenge hypothesis:', err);
      return null;
    }
  };

  /** Persist the framing, answers included.
   *
   * Debounced because the write-in field calls this on every keystroke. The
   * modal's own copy says "answers refine the autonomous research harness";
   * this used to be `setState` and nothing else, so the most explicit capture
   * of the user's thinking in the product died on reload.
   */
  const framingSaveTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const persistFraming = (framing: SocraticFraming) => {
    const pid = activeProjectId;
    if (!pid) return;
    if (framingSaveTimer.current) clearTimeout(framingSaveTimer.current);
    setFramingSaveState({ state: 'saving' });
    framingSaveTimer.current = setTimeout(() => {
      void (async () => {
        try {
          const { saveSocraticAPI } = await import('@/lib/api');
          await saveSocraticAPI(pid, 'framing', framing);
          setFramingSaveState({ state: 'saved' });
        } catch (e) {
          // Say it. A silent failure here is the bug this replaced.
          setFramingSaveState({
            state: 'error',
            message: e instanceof Error ? e.message : 'Could not save your answers.',
          });
        }
      })();
    }, 600);
  };

  const saveFramingAnswer = (questionId: string, answer: string, notes?: string) => {
    setSocraticFraming((prev) => {
      if (!prev) return null;
      const next = {
        ...prev,
        questions: prev.questions.map((q) =>
          q.id === questionId ? { ...q, user_selected_option: answer, user_notes: notes } : q
        ),
      };
      persistFraming(next);
      return next;
    });
  };

  const applyFramingToProject = () => {
    if (!socraticFraming) return;
    setProjects((prev) =>
      prev.map((p) => {
        if (p.id !== activeProjectId) return p;
        return {
          ...p,
          objective: socraticFraming.objective,
          researchSession: {
            ...(p.researchSession || { objective: socraticFraming.objective }),
            objective: socraticFraming.objective,
            socraticFraming,
          },
        };
      })
    );
    setIsSocraticModalOpen(false);
  };

  const synthesizeDataset = async (objective: string): Promise<DatasetProfile> => {
    const { synthesizeDatasetAPI } = await import('@/lib/api');
    const result = await synthesizeDatasetAPI(objective, activeProjectId);
    const profileWithLineage: DatasetProfile = {
      ...result.profile,
      lineage: result.lineage,
    };
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              dataset: profileWithLineage,
              objective: p.objective || objective,
              status: 'ready',
            }
          : p
      )
    );
    return profileWithLineage;
  };

  /** Answer a clarify question by sending the choice as a normal turn.
   *
   *  Deliberately NOT a separate endpoint. The answer is a message in the
   *  conversation — the agent's next turn reads a transcript, and a choice
   *  delivered out-of-band is a fact that transcript does not contain. It also
   *  means a typed "Other" and a clicked option travel the same road, so the
   *  free-text escape hatch is not a second code path that can rot.
   */
  const answerClarify = (chosen: string[]) => {
    if (!pendingClarify || !chosen.length) return;
    // Read BEFORE the clear. `setPendingClarify(null)` on the next line is what
    // takes the buttons away, and reading after it would send `undefined` —
    // which fails open to today's label matching and would look like a working
    // build right up until the first "Other" answer.
    const answering = pendingClarify.id;
    setPendingClarify(null);
    const id = activeIdRef.current;
    if (!id) return;
    void sendTurn(id, chosen.join(', '), [], answering);
  };

  return (
    <LabrynnContext.Provider
      value={{
        projects,
        activeProjectId,
        activeProject,
        activeCanvasTab,
        setActiveCanvasTab,
        createProject,
        createProjectAsync,
        deleteProject,
        renameProject,
        setMode,
        selectProject,
        updateDataset,
        updateObjective,
        updateConstraints,
        updateAutonomyMode,
        startInvestigation,
        executeNextAction,
        submitCustomPrompt,
        messages,
        messagesLoading,
        activePlan,
        runPlan,
        dismissPlan,
        thinking,
        pendingClarify,
        answerClarify,
        artifacts,
        messageArtifacts,
        messageConclusion,
        unresolvedRefs,
        sendTurn,
        resetActiveProjectDataset,
        synthesizeDataset,
        socraticFraming,
        hypothesisChallenge,
        isSocraticModalOpen,
        setIsSocraticModalOpen,
        runSocraticFraming,
        runHypothesisChallenge,
        saveFramingAnswer,
        framingSaveState,
        framingStatus,
        streamStatus,
        projectsError,
        projectsLoading: !projectsSettled,
        openFiles,
        activeFile,
        openFile,
        closeFile,
        showTranscript,
        runState,
        runStateError,
        runStateLoading,
        reloadRunState,
        lastFrameAt,
        runStartedAt,
        runPhase,
        trainingProgress,
        offeredSources,
        approveSources,
        dismissOffered,
        fetchingSources,
        applyFramingToProject,
      }}
    >
      {children}
    </LabrynnContext.Provider>
  );
}

export const LabrynProvider = LabrynnProvider;

export function useLabrynn() {
  const context = useContext(LabrynnContext);
  if (!context) {
    throw new Error('useLabrynn must be used within a LabrynnProvider');
  }
  return context;
}

export const useLabryn = useLabrynn;
