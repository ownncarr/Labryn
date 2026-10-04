'use client';

import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  Loader2,
  Check,
  X as XIcon,
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  PlugZap,
  HelpCircle,
  Link2,
  Download,
} from 'lucide-react';

import { ClarifyChoice } from '@/components/workspace/ClarifyChoice';
import { Markdown } from '@/components/workspace/Markdown';
import { BarChart } from '@/components/workspace/BarChart';
import { ResultTable } from '@/components/workspace/ResultTable';
import { useLabryn } from '@/lib/store';
import { answerSlots, outcomeWords, type RunState } from '@/lib/run';
import { isNotSupported, trustLine } from '@/lib/verdict';
import { splitFigures } from '@/lib/api';
import type {
  Artefact,
  ResourceRef,
  ResourceRow,
  SourceCandidate,
  Understanding,
} from '@/lib/api';
import type { InvestigationStep } from '@/types/labryn';

/**
 * A renderable result the HARNESS derived from measured step output —
 * `engines/artifacts` reading the `<<<LABRYNN_RESULT>>>` blocks a sandbox
 * script printed. The model never authors one, which is the only reason a
 * table is safe to draw on a research product at all.
 *
 * `ResultArtifact` is the table envelope as `lib/api.ts` declares it. The chart
 * arm is the same envelope with `kind: 'chart'`; no chart artefact exists yet,
 * so that arm is unreachable today and deliberately stays that way until the
 * harness produces one — an unreachable renderer is the honest state, and
 * inventing data to reach it is the failure this component exists to prevent.
 */
// The union is `lib/api.ts`'s, not a second copy of it — see `Artefact` there.

/** The measured results this workspace supports, in the order the harness sent
 *  them. Empty on most turns — 2 of 182 live projects support a table — so
 *  rendering nothing is the ordinary path and not an edge case. */
const Figure: React.FC<{ item: Artefact }> = ({ item }) =>
  item.kind === 'chart' ? <BarChart data={item} /> : <ResultTable data={item} />;

/** The reply, with its figures where it puts them.
 *
 *  `splitFigures` owns the placement rules (see `lib/api.ts`); this only
 *  renders what it returns. The prose is still `Markdown`, so the gate's
 *  redaction of inline code is untouched — a figure is placed BETWEEN
 *  markdown blocks and never inside one. */
const Body: React.FC<{ text: string; items: Artefact[]; className?: string }> = ({
  text,
  items,
  className,
}) => (
  <>
    {splitFigures(text, items.length).map((seg, i) =>
      seg.kind === 'text' ? (
        <Markdown key={i} text={seg.text} className={className} />
      ) : (
        <div key={i} className="mt-3">
          <Figure item={items[seg.index]} />
        </div>
      )
    )}
  </>
);

const legacyWorkspaceArtefacts = (items: Artefact[]) =>
  items.filter((item) => !('sourceStepId' in item) || !item.sourceStepId);

/**
 * May this turn be offered as a re-runnable pipeline?
 *
 * WHAT IT RESTS ON, AND THE AXIS THAT IS MISSING. Every condition here is
 * AXIS 2 — does every figure trace to something measured — and FIELD_07
 * established on a deterministic arm of n=216 that `certifiable` is a
 * LEDGER-CONSISTENCY check carrying ZERO information about correctness pooled
 * over ledger states (P(correct | certified) = 0.500). A run that measured the
 * WRONG row subset certifies 18 times out of 18. So "certifiable" is not "the
 * user got what they came for", and this predicate has no way to ask whether
 * the run DELIVERED, which is AXIS 1 (`runs.status`, `stopped_reason`).
 *
 * MEASURED ON THE LIVE CORPUS (291 runs, 156 projects with agent messages,
 * `mode=ro`): the CTA would appear on exactly 2 projects and BOTH ran to
 * `complete`. **0 of the 73 failed/partial runs would show it.** So it is not
 * misfiring today — but it holds by coincidence of the corpus and not by
 * construction: `max_steps_partial` beside `certifiable: true` is a reachable
 * state, proved deterministically on two unrelated registers in
 * `tests/test_the_trust_vocabularies_are_three_axes.py`.
 *
 * THE AXIS-1 CHECK IS NOT ADDABLE HERE YET and the reason is a dropped field,
 * not a missing idea: `RunOutcome.runStatus` arrives on `workflow_completed`,
 * `lib/store.tsx` reads it to push one sentence into the transcript, and then
 * discards it — so no component can see it. The patch is written out verbatim
 * in `test_the_pipeline_cta_waits_for_a_run_that_delivered`, which XPASSES the
 * day it lands. Adding a parameter for a field nothing supplies would be the
 * inert-route failure, so it is not added.
 */
const isPipelineWorthy = (
  step: InvestigationStep | null,
  stepCount: number,
  runStatus: string | null | undefined
): boolean => {
  if (stepCount < 2 || !step) return false;
  // AXIS 1 FIRST, now that the store retains it: a run that did not deliver
  // is not a workflow to save, however cleanly its figures traced.
  if (!runStatus || runStatus !== 'complete') return false;
  const gate = step.gate;
  if (!gate) return false;
  if (!gate.safe || !gate.certifiable) return false;
  if (gate.blocking_count > 0 || gate.claims_checked === 0) return false;
  return true;
};

type ChatEntry =
  | { kind: 'user'; id: string; text: string; at: string }
  | { kind: 'agent'; id: string; step: InvestigationStep; conclusion?: string };

export const ChatPanel: React.FC = () => {
  const {
    activeProject,
    submitCustomPrompt,
    executeNextAction,
    // Defaulted: this panel is rendered by a server-side probe with a minimal
    // context, and a missing transcript must degrade to "no messages yet",
    // never to a crash on `.map` of undefined.
    messages = [],
    messagesLoading = false,
    thinking = null,
    activePlan = null,
    runPlan,
    dismissPlan,
    streamStatus = { state: 'idle' as const },
    offeredSources = null,
    approveSources,
    dismissOffered,
    fetchingSources = false,
    pendingClarify = null,
    answerClarify,
    setActiveCanvasTab,
    openReport,
    runState = null,
    lastFrameAt = null,
    runStartedAt = null,
    // Response-level, not per-message: the harness derives these from the
    // PROJECT's steps, so they say what the workspace has measured rather than
    // what any one reply claimed. Rendered under the newest agent turn.
    artifacts = [],
    messageArtifacts = {},
    messageConclusion = {},
    unresolvedRefs = [],
  } = useLabryn();
  const [input, setInput] = useState('');

  /* ── The `/` picker ──────────────────────────────────────────────────────
     Point at a resource so the instruction says WHICH one it means. Without
     it "run that model" and "compare these two" are ambiguous, and the agent
     silently picks whichever dataset happens to be attached.

     This replaces a `/source` picker that could not run: its state, its fetch
     effect and its insert helper were all written, `setSourceOpen(true)` was
     called nowhere, and it rendered nowhere.

     Scoped to THIS workspace on purpose. A dataset reference is a
     workspace-relative path, so a dataset from elsewhere would resolve
     against the wrong root — and the server resolves against the workspace
     too, so an out-of-scope reference comes back as "not found" rather than
     as the wrong file. Cross-workspace model reuse is a real want and a
     bigger question (a model trained on other columns), so it is not smuggled
     in here. */
  const [pickKind, setPickKind] = useState<ResourceRef['kind'] | null>(null);
  const [picks, setPicks] = useState<ResourceRow[]>([]);
  const [pickIndex, setPickIndex] = useState(0);
  /** Attached references, as structured pairs. The prose gets a readable
   *  chip; THIS is what the turn actually carries, because a model id has
   *  nothing to distinguish it from an ordinary word in a regex. */
  const [refs, setRefs] = useState<ResourceRef[]>([]);
  const projectId = activeProject?.id;

  /** The trailing `/word` the user is typing, or null. */
  const slash = /(?:^|\s)\/([a-z]*)$/i.exec(input);
  const slashWord = slash ? slash[1].toLowerCase() : null;
  const KINDS: ResourceRef['kind'][] = ['dataset', 'model', 'pipeline'];
  /** Which kind the token names. `/data`, `/datasets` and `/dataset` all mean
   *  the same thing, so this is a prefix match in both directions. */
  const kindFor = (word: string) =>
    KINDS.find((k) => k.startsWith(word) || `${k}s`.startsWith(word)) ?? null;

  useEffect(() => {
    if (slashWord === null) {
      setPickKind(null);
      return;
    }
    setPickKind(kindFor(slashWord));
    setPickIndex(0);
  }, [slashWord]);

  useEffect(() => {
    if (!pickKind || !projectId) return;
    let cancelled = false;
    void (async () => {
      const { fetchResourcesAPI } = await import('@/lib/api');
      // `produced: false` here, unlike the home screen: you absolutely want to
      // point at a file you uploaded. The origin still comes back labelled, so
      // the row can say which it is.
      const idx = await fetchResourcesAPI({
        kinds: [pickKind],
        projectId,
        produced: false,
      });
      if (!cancelled) {
        setPicks(idx.rows);
        setPickIndex(0);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [pickKind, projectId]);

  /** Attach one, and take the `/token` back out of the prose. */
  const attach = (row: ResourceRow) => {
    setInput((cur) => cur.replace(/(?:^|\s)\/[a-z]*$/i, '').trimEnd());
    setRefs((cur) =>
      cur.some((r) => r.kind === row.kind && r.ref === row.ref)
        ? cur
        : [...cur, { kind: row.kind, ref: row.ref }]
    );
    setPickKind(null);
    requestAnimationFrame(() => textareaRef.current?.focus());
  };

  const detach = (ref: ResourceRef) =>
    setRefs((cur) => cur.filter((r) => !(r.kind === ref.kind && r.ref === ref.ref)));
  const scrollRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const running = activeProject?.status === 'analyzing';
  const datasetName = activeProject?.dataset?.fileName ?? '';
  const hasDataset = !!activeProject?.dataset;
  // Openers written from what this workspace actually has, so they are never a
  // suggestion to analyse a file that is not there.
  const openers = hasDataset
    ? [
        `What drives ${activeProject?.dataset?.targetCandidate || 'the outcome'} in ${datasetName}?`,
        'Screen this data for leakage before I model it.',
        'Rank the columns by how much signal they carry.',
      ]
    : [
        'Find me a dataset for this question and show me what you found.',
        'What kind of data would answer this?',
        'Explain what you can and cannot do without a file.',
      ];
  // A lost stream means nothing more is arriving, so the composer must not stay
  // locked behind a run nobody can observe any more. The banner above says why.
  const streamLost = streamStatus.state === 'lost';
  const locked = running && !streamLost;

  // THE CLOCK. Measured: the two finishing turns of a run take 44 s with no
  // event on the wire, and the screen showed a spinner for all of it. The
  // activity panel is the mark alone now, so the one line of wall time a
  // reader can be told lives here, beside the step count: seconds since the
  // harness last sent anything. Ticks only while a run is in flight.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);
  const quietFor = running
    ? Math.max(0, Math.round((now - (lastFrameAt ?? runStartedAt ?? now)) / 1000))
    : 0;

  // The transcript is the persisted `messages` table, plus the conversational
  // frames a live investigation produces. It used to be built from React-local
  // state plus FINDING steps, which meant the agent's chat reply — pushed as a
  // step — rendered in the activity panel and never here.
  const transcript: ChatEntry[] = [
    ...messages.map((m) =>
      m.role === 'user'
        ? {
            kind: 'user' as const,
            id: m.id,
            text: m.content,
            at: m.createdAt.slice(11, 16),
          }
        : {
            kind: 'agent' as const,
            id: m.id,
            // WHETHER THIS ANSWER COULD BE VERIFIED, off the persisted row.
            // The server decides it once and stores it on the message, so a
            // reload shows the same badge the turn did — it used to ride only
            // on the live response and die with the tab, while the SENTENCE
            // survived inside the content.
            conclusion: m.conclusion ?? undefined,
            step: {
              id: m.id,
              timestamp: m.createdAt.slice(11, 19),
              type: m.role === 'system' ? 'OBSERVATION' : 'FINDING',
              // No title. It was the first line of the message, which
              // AgentMessage then rendered ABOVE the same message — so every
              // reply appeared twice, once truncated.
              title: '',
              description: m.content,
              // The gate now runs on every reply, not just on findings from a
              // run. Carrying it here is what lets AgentMessage withhold an
              // unsupported chat answer instead of rendering it like any other.
              gate: m.gate ?? null,
            } as InvestigationStep,
          }
    ),
  ];
  // NOTHING from the run belongs in the transcript. Every hypothesis, profile
  // and test result used to be replayed here as well as in the activity panel,
  // so a single "analyze this file" buried the conversation under twenty-five
  // machine frames. The filter that enforced it was `steps.filter(s =>
  // [].includes(s.type))` — dead code guarding a rule that is simply "do not
  // read `steps` here", so it is expressed as not reading them.

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [transcript.length, running]);

  const send = () => {
    const text = input.trim();
    if (!text || locked) return;
    const attached = refs;
    setInput('');
    // Cleared with the text. A reference is part of the turn it was attached
    // to, and leaving it armed would silently apply it to the NEXT question.
    setRefs([]);
    setPickKind(null);
    if (textareaRef.current) textareaRef.current.style.height = 'auto';
    submitCustomPrompt(text, attached);
  };


  // What this investigation is, said in the strip above it: how many steps it
  // has, which one is in flight, and what the sandbox may touch. Every figure
  // is read from the workspace — the step count is the steps that exist, the
  // total is the plan's own length where a plan was filed, and the capability
  // line is the attached file plus the run's declared budget.
  const steps = activeProject?.steps ?? [];
  const lastAgentStep =
    [...transcript].reverse().find((entry): entry is Extract<ChatEntry, { kind: 'agent' }> => entry.kind === 'agent')
      ?.step ?? null;
  const canOfferPipeline = isPipelineWorthy(
    lastAgentStep,
    steps.length,
    activeProject?.lastOutcome?.runStatus ?? runState?.runStatus
  );
  const plannedTotal = activePlan?.steps?.length ?? 0;
  const stepTotal = Math.max(plannedTotal, steps.length);
  const constraints = activeProject?.constraints;
  const capability = [
    hasDataset ? `read ${datasetName}` : 'no file attached',
    constraints ? `${constraints.maxRamMb.toLocaleString('en-GB')} MB` : null,
    constraints ? `${constraints.maxTimeMin} min cap` : null,
    constraints?.hardware,
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-3">
        <span className="t-md min-w-0 max-w-[38ch] truncate font-medium text-[var(--text-primary)]">
          {activeProject?.name || 'Investigation'}
        </span>
        {stepTotal > 0 && (
          <span className="tag shrink-0">
            {stepTotal} step{stepTotal === 1 ? '' : 's'}
          </span>
        )}
        {running && steps.length > 0 && (
          <span className="tag tag-projected shrink-0">step {steps.length} running</span>
        )}
        {/* Right-aligned, mono, quiet: what the sandbox may touch and what
            bounds it. Facts about this workspace, not a permission grant — the
            harness has no grant model to read. */}
        <span className="t-mono ml-auto hidden min-w-0 flex-1 truncate text-right text-[var(--text-faint)] xl:block">
          {capability}
        </span>
        {locked && streamStatus.state !== 'reconnecting' && (
          <span
            className="flex items-center gap-1 t-xs text-[var(--text-muted)]"
            title="Connected. The count is seconds since the harness last sent anything — it goes quiet while it checks and writes the answer."
          >
            <Loader2 className="h-3 w-3 animate-spin" />
            {quietFor >= 3 ? `connected · quiet for ${quietFor}s` : 'working'}
          </span>
        )}
        {/* The two states a spinner cannot express. Losing the stream used to
            show the same breathing dot as a healthy run, forever. */}
        {streamStatus.state === 'reconnecting' && (
          <span
            className="flex items-center gap-1 t-xs"
            style={{ color: 'var(--caution)' }}
          >
            <PlugZap className="h-3 w-3" />
            connection dropped — retrying ({streamStatus.attempt}/{streamStatus.max})
          </span>
        )}
        {streamLost && (
          <span
            className="flex items-center gap-1 t-xs"
            style={{ color: 'var(--caution)' }}
          >
            <PlugZap className="h-3 w-3" />
            {streamStatus.state === 'lost' ? streamStatus.headline ?? 'not connected' : ''}
          </span>
        )}
      </div>

      {/* BOTH SIDES USE THE FULL WIDTH. A capped reading column was tried here
          and made it worse: it shortened every line, so the reply wrapped sooner
          and the exchange looked MORE broken up, not less. The pane is the
          measure, and each side simply runs further before it wraps. */}
      <div ref={scrollRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto px-3 py-3">
        {/* An empty transcript was one centred sentence over ~750px of unpainted
            ground. The space is used to say what actually happens next and to
            offer three openers that fill the composer — and it is mutually
            exclusive with the loading row below, which used to render a
            spinning "Thinking" agent beside "Ask a question to begin", implying
            the agent was working on nothing. */}
        {/* NOT when a run has already answered here. Fourteen steps and an
            answer on record rendered under "Ask the first question" — the
            transcript was empty because a run writes no row into it. The run
            card below is the content then. */}
        {transcript.length === 0 && !messagesLoading && !(runState && !runState.noRun && (runState.answer || runState.runStatus)) && (
          <div className="flex h-full flex-col justify-center gap-3 px-1 py-5">
            <div>
              <p className="t-base font-medium text-[var(--text-primary)]">
                {activeProject?.objective
                  ? 'Pick this up where it left off.'
                  : 'Ask the first question.'}
              </p>
              <p className="mt-1 t-md text-[var(--text-muted)]">
                {hasDataset
                  ? `${datasetName} is profiled and its columns are listed under Source. ` +
                    'Labrynn proposes a plan first — nothing runs in the sandbox until you press Run.'
                  : 'Attach a file under Upload, or ask Labrynn to go and find the data. ' +
                    'It shows you what it found and downloads nothing until you approve it.'}
              </p>
            </div>
            <div className="space-y-1">
              <div className="t-eyebrow px-1">Try</div>
              {openers.map((o) => (
                <button
                  key={o}
                  onClick={() => {
                    setInput(o);
                    requestAnimationFrame(() => textareaRef.current?.focus());
                  }}
                  className="row-quiet block w-full text-left t-sm text-[var(--text-muted)]"
                >
                  {o}
                </button>
              ))}
            </div>
            {/* What happens after you press Enter. Three sentences of real
                information in the space a single centred line used to leave
                blank — and the answer to "will this start spending compute
                without asking me", which is the first thing anyone wants to
                know about an agent. */}
            <ol className="mt-auto space-y-2 border-t border-[var(--line-faint)] pt-3">
              {[
                'Labrynn reads the question and proposes a plan.',
                'Nothing runs until you press Run on that plan.',
                'Each hypothesis is tested in the sandbox, and what survives is written into the Brief.',
              ].map((line, i) => (
                <li key={i} className="flex gap-2">
                  <span className="t-2xs mt-1 shrink-0 font-mono text-[var(--text-faint)]">
                    {i + 1}
                  </span>
                  <span className="t-sm text-[var(--text-muted)]">{line}</span>
                </li>
              ))}
              <li className="pt-1 t-xs text-[var(--text-faint)]">
                Every figure it writes is checked against the run that produced it. What it cannot
                support, it withholds and says so.
              </li>
            </ol>
          </div>
        )}

        {transcript.map((entry, i) =>
          entry.kind === 'user' ? (
            // THE SIDE IS WHO SAID IT. This was a left-aligned heading with an
            // avatar beside it, set as "the heading of the passage it opens" —
            // defensible as editorial, and unreadable as a conversation: the
            // question and the answer began at the same margin, in the same
            // colour, and the only thing separating them was a 24px glyph.
            //
            // `.bubble-user` was already in the stylesheet, with
            // `border-bottom-right-radius` cut short for a bubble sitting
            // against the right edge — the design system had this and nothing
            // was wired to it. Alignment carries the identity, so the avatar
            // is gone rather than kept as decoration next to it.
            <div key={entry.id} className="flex justify-end pt-2">
              {/* WIDE. The question used to wrap after ~42 characters while the
                  reply beneath it ran the whole pane, so a one-line ask became
                  a three-line stack floating off to the right. At 80% it keeps
                  the right-hand shape that says who is speaking and runs much
                  further left before wrapping. */}
              <div className="bubble-user max-w-[92%] px-3 py-2">
                {/* `pre-wrap`: a pasted question keeps the shape it was
                    written in. Collapsing it silently re-authors the user. */}
                {/* SAME SIZE AS THE REPLY. This was `t-base` (13px) against a
                    `t-md` (12.3px) answer — a half-point difference, which is
                    the worst kind: too small to read as hierarchy, big enough
                    to see. Both halves of an exchange are body text and are now
                    the one body size the rest of this panel uses, so a question
                    and its answer are symmetric. */}
                <p className="t-md whitespace-pre-wrap text-[var(--text-primary)]">
                  {entry.text}
                </p>
              </div>
            </div>
          ) : (
            <AgentMessage
              key={entry.id}
              step={entry.step}
              // Figures belong to the reply that delivered them. A single
              // response-level `artifacts` array made an older graph vanish
              // and then reappear under the next answer, which rewrote history
              // in the transcript.
              artefacts={
                messageArtifacts[entry.id] ??
                (i === transcript.length - 1 ? legacyWorkspaceArtefacts(artifacts) : [])
              }
              // THE ROW IS THE AUTHORITY, the session map is the fallback —
              // not merged, and not the other way round. The row survives a
              // reload; the map only covers a turn taken before the column
              // existed, or a server that has not been restarted into it.
              conclusion={entry.conclusion ?? messageConclusion[entry.id]}
            />
          )
        )}

        {messagesLoading && <ThinkingRow understanding={thinking} />}

        {/* THE RUN'S DELIVERABLE, in the conversation. A run writes no row
            into the transcript — its answer lands in `runs.state` and the
            SSE — so the conversation used to end at the plan card and the
            answer appeared nowhere a reader would look. This card is built
            from the persisted run (`/state`) and carries the four slots a
            research answer owes, whether or not the prose does: answer,
            evidence, caveat, next step. Each slot is a field the harness
            filed; an empty one says so. */}
        {runState && !runState.noRun && !running && (runState.answer || runState.runStatus) && (
          <RunCard state={runState} onOpenReport={openReport} />
        )}

        {/* What we found, before anything is downloaded. The backend has
            probed these links and fetched no bodies; approving is what fetches.
            This existed server-side and had no interface at all — the reply
            said "tell me which you want" and there was no way to tell it. */}
        {offeredSources && (
          <SourceOffer
            candidates={offeredSources}
            busy={fetchingSources}
            onApprove={(urls) => void approveSources?.(urls)}
            onDismiss={() => dismissOffered?.()}
          />
        )}

        {/* The plan, waiting on you. Labrynn used to start the moment it decided
            a message needed analysis, so a vague ask spent twenty-five sandbox
            steps before you had said what you wanted to know. It proposes; you
            decide. */}
        {activePlan && !running && (
          <div className="pane p-3">
            <div className="t-eyebrow mb-1">Proposed plan</div>
            <p className="t-md text-[var(--text-primary)]">{activePlan.objective}</p>
            {activePlan.approach && (
              <p className="t-sm mt-1 text-[var(--text-muted)]">
                {activePlan.approach}
              </p>
            )}
            <ol className="mt-2 space-y-1">
              {activePlan.steps.map((st, i) => (
                <li key={i} className="t-sm flex gap-2 text-[var(--text-secondary)]">
                  <span className="text-[var(--text-faint)]">{i + 1}.</span>
                  <span>
                    <span className="font-mono text-[var(--text-primary)]">{st.action}</span>
                    {st.purpose ? ` — ${st.purpose}` : ''}
                  </span>
                </li>
              ))}
            </ol>
            <div className="mt-2 flex items-center gap-2">
              <button onClick={() => runPlan?.()} className="btn-primary t-sm rounded-[var(--radius)] px-2 py-1">
                Run this
              </button>
              <button
                onClick={() => dismissPlan?.()}
                className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1 text-[var(--text-muted)]"
              >
                Not this — let me rephrase
              </button>
            </div>
          </div>
        )}

        {/* Next directions the agent derived from the evidence. */}
        {(activeProject?.nextActionOptions?.length ?? 0) > 0 && (
          <div className="space-y-1 pt-1">
            <div className="t-eyebrow font-medium uppercase text-[var(--text-muted)]">
              Suggested next
            </div>
            {activeProject!.nextActionOptions.map((a) => (
              <button
                key={a.id}
                onClick={() => executeNextAction(a.id)}
                disabled={locked}
                className="raised w-full rounded-[var(--radius-lg)] px-3 py-2 text-left disabled:opacity-40"
              >
                <div className="t-md text-[var(--text-primary)]">{a.title}</div>
                <div className="mt-1 line-clamp-2 t-sm text-[var(--text-muted)]">
                  {a.rationale}
                </div>
              </button>
            ))}
          </div>
        )}

        {/* What to do with what just ran.

            Pipeline saving is deliberately EARNED, not pushed. A failed,
            withheld or unverified answer is not a reusable workflow; offering
            "save this as a pipeline" there tells the user Labrynn values
            packaging over solving. The CTA appears only after the newest agent
            answer is certified by the gate and there is enough work to reuse.

            The neutral actions stay available because inspecting what happened
            is useful even when the answer failed. */}
        {steps.length > 0 && !locked && (
          <div className="flex flex-wrap items-center gap-2 pt-2">
            {canOfferPipeline && (
              <button
                onClick={() =>
                  submitCustomPrompt(
                    `Save these ${steps.length} steps as a pipeline in this workspace.`
                  )
                }
                className="btn-primary t-sm px-3 py-2"
                style={{ background: 'var(--projected)', color: 'var(--bg-base)' }}
              >
                Save this successful workflow as a pipeline
              </button>
            )}
            <button
              onClick={openReport}
              className="raised t-sm rounded-[var(--radius)] px-3 py-2 text-[var(--text-secondary)]"
            >
              Show the steps that ran
            </button>
            <button
              onClick={() => setActiveCanvasTab('brief')}
              className="raised t-sm rounded-[var(--radius)] px-3 py-2 text-[var(--text-secondary)]"
            >
              Open the brief
            </button>
          </div>
        )}
      </div>

      <div className="shrink-0 border-t border-[var(--line-faint)] p-2">
        {/* A question the agent could not proceed without, as something to
            CLICK. Placed above the composer rather than inside the scrolling
            transcript: it is the next thing to do, and in the transcript it
            would scroll out of reach while the composer waited for an answer
            that was no longer on screen.

            Rendered only when the server sent one. There is no local
            fabrication path here and there must never be — the modal this
            replaces invented four questions with invented thresholds when its
            generation failed, and rendered them identically to real ones. No
            question, no component. */}
        {pendingClarify && answerClarify && (
          <div className="mb-2">
            <ClarifyChoice
              question={pendingClarify}
              onAnswer={answerClarify}
              busy={locked}
            />
          </div>
        )}
        {/* The harness saying, in its own words, that it answered this turn
            WITHOUT its language model. The backend has published `degradedNote`
            on every turn all along and no surface in the product read it, so a
            degraded answer was pixel-identical to a real one. That is the one
            failure this product cannot afford to hide. */}
        {(thinking?.degradedNote || thinking?.method === 'unavailable') && (
          <div className="notice-warn t-sm mb-2 px-2 py-2">
            <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
            <span>
              {thinking?.degradedNote ||
                'My language model was unreachable for that turn, so I could not read it properly.'}{' '}
              Treat the answer above as degraded, not as analysis.
            </span>
          </div>
        )}
        {/* The `/` picker. Rendered above the field, because the list grows
            downwards from a field that is already near the bottom of the
            screen and a popover below it would be off-screen. */}
        {pickKind !== null && (
          <div className="material-popover animate-material-in mb-2 max-h-56 overflow-y-auto p-1">
            <div className="section-head px-2 py-1">
              <span className="label t-sm">{pickKind}</span>
              <span className="qualifier">
                {picks.length === 0
                  ? 'nothing in this workspace'
                  : `${picks.length} in this workspace`}
              </span>
            </div>
            {picks.map((row, i) => (
              <button
                key={`${row.kind}-${row.ref}`}
                onMouseEnter={() => setPickIndex(i)}
                onClick={() => attach(row)}
                data-active={i === pickIndex}
                className="row-quiet flex w-full items-baseline gap-2 text-left"
              >
                <span className="t-sm min-w-0 flex-1 truncate font-mono text-[var(--text-secondary)]">
                  {row.name}
                </span>
                {/* The one fact that makes each kind usable: where a dataset
                    came from, what a model predicts, how long a pipeline is. */}
                <span className="t-2xs shrink-0 font-mono text-[var(--text-faint)]">
                  {row.kind === 'dataset'
                    ? row.originKnown
                      ? row.origin
                      : 'origin unrecorded'
                    : row.kind === 'model'
                      ? row.detail.targetColumn
                        ? `predicts ${row.detail.targetColumn}`
                        : 'target unrecorded'
                      : `${row.detail.stepCount ?? 0} steps`}
                </span>
              </button>
            ))}
          </div>
        )}

        {/* A reference the harness could not find. Stated HERE rather than
            left to the reply: the prompt asks the model to say so, a model can
            decline, and under the mock provider the reply is canned. An answer
            about a different model reads exactly like an answer about the one
            they named. */}
        {unresolvedRefs.length > 0 && (
          <div className="notice-warn t-sm mb-2 px-3 py-2">
            <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
            <span>
              {unresolvedRefs.length === 1
                ? 'That reference could not be found in this workspace: '
                : 'These references could not be found in this workspace: '}
              <span className="font-mono">
                {unresolvedRefs.map((r) => `${r.kind} ${r.ref}`).join(', ')}
              </span>
              . The answer above is not about {unresolvedRefs.length === 1 ? 'it' : 'them'}.
            </span>
          </div>
        )}

        {/* What this turn will carry. Shown as chips ABOVE the field rather
            than inserted into the prose: the reference is structured, and
            editing a `@name` in the text would silently change nothing. */}
        {refs.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-1">
            {refs.map((r) => (
              <button
                key={`${r.kind}-${r.ref}`}
                onClick={() => detach(r)}
                aria-label={`Remove ${r.kind} ${r.ref}`}
                className="chip-quiet t-2xs flex items-center gap-1 font-mono text-[var(--text-secondary)]"
              >
                <span className="text-[var(--text-faint)]">{r.kind}</span>
                <span className="max-w-[22ch] truncate">{r.ref}</span>
                <XIcon className="h-3 w-3 shrink-0 opacity-70" />
              </button>
            ))}
          </div>
        )}

        {/* One row: the button sits beside the textarea and grows with it,
            instead of on its own line underneath adding dead space. */}
        <div className="composer-raised relative">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              // The cap is `max-h-40` on this element and nowhere else. It was
              // also `160` here, which is not even what `max-h-40` resolves to
              // under this root font size — two answers, one of them dead.
              const el = e.currentTarget;
              el.style.height = 'auto';
              el.style.height = `${el.scrollHeight}px`;
            }}
            onKeyDown={(e) => {
              // While the picker is open it owns the keys that mean "choose":
              // Enter must attach the highlighted row, not send a message
              // ending in `/model`.
              if (pickKind !== null && picks.length > 0) {
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setPickIndex((i) => (i + 1) % picks.length);
                  return;
                }
                if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setPickIndex((i) => (i - 1 + picks.length) % picks.length);
                  return;
                }
                if (e.key === 'Enter' || e.key === 'Tab') {
                  e.preventDefault();
                  attach(picks[pickIndex]);
                  return;
                }
              }
              if (e.key === 'Escape' && pickKind !== null) {
                e.preventDefault();
                setPickKind(null);
                return;
              }
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            rows={1}
            placeholder={
              streamLost
                ? streamStatus.state === 'lost' && streamStatus.headline
                  ? 'That run is gone — ask again to start over…'
                  : 'Connection lost — ask again to start over…'
                : locked
                  ? 'Investigation running…'
                  : 'Ask a follow-up…'
            }
            className="composer-field block max-h-40 w-full resize-none bg-transparent py-2 pl-3 t-md text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
          <button
            onClick={send}
            disabled={!input.trim() || locked}
            aria-label="Send"
            className={`composer-send ${
              input.trim() && !locked
                ? 'btn-primary opacity-100'
                : 'bg-transparent text-[var(--text-faint)] opacity-40'
            }`}
          >
            <ArrowUp className="h-3.5 w-3.5" />
          </button>
        </div>
        {/* The standing line under the composer is gone. It printed the same
            sentence on every turn forever, which is how a caption stops being
            read — and the fact it carried is already on screen: the Source
            panel says what is attached, and the header strip says "no file
            attached" when nothing is. A bound worth stating once is not worth
            restating under every message. */}
      </div>
    </div>
  );
};

/** The agent's turn, before it has an answer.
 *
 * A spinner labelled "working" tells the user only that time is passing. The
 * understanding engine has already decided what the message is asking and why,
 * so show that: the wait becomes evidence the agent read the question, and a
 * misread is visible immediately rather than after a wrong answer arrives.
 */
/**
 * WAITING, WITH SOMETHING TRUE TO SAY.
 *
 * This said "Thinking" for the whole wait, every time. A turn is not one thing:
 * the harness reads the message, looks at what the workspace holds, and only
 * then composes — and it says so through `understanding`, which arrives partway
 * through. So the two REAL states are shown as two, and the first one rotates
 * through phrasings of the same fact rather than inventing a different fact.
 *
 * The alternates are honest for the same reason the mind screen's are: they
 * restate what is happening ("Reading what you asked", "Looking at the
 * workspace") and never name a step the harness has not taken. Nothing here
 * claims a tool ran.
 */
const WAITING = [
  'Thinking',
  'Reading what you asked',
  'Looking at what this workspace holds',
  'Working out what to do',
];

const ThinkingRow: React.FC<{ understanding: Understanding | null }> = ({
  understanding,
}) => {
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const id = window.setInterval(() => setTick((n) => n + 1), 2600);
    return () => window.clearInterval(id);
  }, []);
  return (
    <div className="flex gap-2">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src="/logo.png" alt="" className="mt-1 h-5 w-5 shrink-0 opacity-40" />
      <div className="min-w-0 flex-1 pt-1">
        <div className="flex items-center gap-1 t-sm text-[var(--text-muted)]">
          <Loader2 className="h-3 w-3 animate-spin" />
          {/* Once the reading exists it is the ONLY honest caption — it is what
              the harness actually made of the turn, so the rotation stops. */}
          <span key={understanding ? 'read' : tick % WAITING.length}
                className="mind-line">
            {understanding ? 'Reading that as' : WAITING[tick % WAITING.length]}
          </span>
        </div>
        {understanding && (
          <p className="mt-1 t-sm text-[var(--text-secondary)]">
            {understanding.restatement}
          </p>
        )}
      </div>
    </div>
  );
};

const AgentMessage: React.FC<{
  step: InvestigationStep;
  artefacts?: Artefact[];
  /** `measured` | `unverified` | `not_attempted` for THIS answer. */
  conclusion?: string;
}> = ({
  step,
  artefacts = [],
  conclusion,
}) => {
  // A finding carries a verdict; surface it rather than making every result
  // look like a confirmation.
  // A titled step comes from the investigation stream; a chat reply has no
  // title and is simply prose. Only the former carries a verdict chip.
  const titled = !!step.title;
  const isFinding = step.type === 'FINDING' && titled;
  // One shared reader for the verdict. This test was unanchored while the
  // Brief's was anchored, so the same finding rendered two different chips.
  const notSupported = isNotSupported(step.title);

  // The anti-hallucination gate ran on this text and blocked it. Showing the
  // prose as usual would be the product's worst failure mode: an unverified
  // claim indistinguishable from a verified one. Withhold it instead.
  const gate = step.gate;
  const withheld = !!gate && !gate.safe;
  const firstBlocking = gate?.verdicts?.find((v) => v.blocks);
  // WHICH AXIS SPEAKS, and the words for it. See `lib/verdict.ts::trustLine`
  // for the three axes and the measured reason there is no single ladder.
  const line = trustLine(gate, conclusion);

  return (
    // The answer is the page, not a message in a chat window: prose runs at a
    // readable measure, and the tables and charts it produced sit full width
    // beneath the paragraph that introduces them. No avatar and no bubble —
    // the agent's own words are the substance of the screen, so they are set
    // like a document rather than framed like a notification.
    <div>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          {titled && (
            <span className="t-md font-medium text-[var(--text-primary)]">{step.title}</span>
          )}
          {isFinding && !withheld && (
            <span
              // Monochrome verdicts: LUMINANCE carries the meaning. A supported
              // finding is the brighter chip because it survived the gate; an
              // unsupported one recedes to the same surface as the panel it
              // sits on. No colour needed, and none spent.
              //
              // THREE states, not two. `gate` is optional by design — absent on
              // every path the gate has not run on yet, and absent on all 144
              // steps `GET /api/projects` returns today — and the else-branch
              // stamped every one of them "supported", a verdict the backend
              // never issued. Not-yet-judged now says so.
              className={`flex items-center gap-1 rounded-[var(--radius-sm)] px-1 py-1 t-2xs ${
                notSupported || !gate
                  ? 'bg-[var(--surface-2)] text-[var(--text-muted)]'
                  : 'bg-[rgba(255,255,255,0.11)] text-[var(--text-primary)]'
              }`}
            >
              {notSupported ? (
                <XIcon className="h-2.5 w-2.5" />
              ) : gate ? (
                <Check className="h-2.5 w-2.5" />
              ) : (
                <HelpCircle className="h-2.5 w-2.5" />
              )}
              {notSupported ? 'not supported' : gate ? 'supported' : 'not yet judged'}
            </span>
          )}
          {withheld && (
            <span
              className="flex items-center gap-1 rounded-[var(--radius-sm)] px-1 py-1 t-2xs"
              style={{ color: 'var(--caution)', background: 'var(--caution-dim)' }}
            >
              <ShieldAlert className="h-2.5 w-2.5" />
              withheld
            </span>
          )}
          {/* ONE LINE, AND IT SAYS WHICH QUESTION IT IS ANSWERING.
              `lib/verdict.ts::trustLine` holds the whole rule and its
              measurement; this is the reader. Four branches lived here and two
              of them were wrong in the same way the tick was wrong before
              `6930b4b` -- not in the engine, in what a reader was allowed to
              conclude from the words.

              WHAT THEY DID (measured at `d767ce9`, BUILD_LADDER):
              "not verified" was rendered for a gate that EXAMINED claims of
              which some did not hold, and also for NO GATE AT ALL -- the same
              four words for an examination that came back against the answer
              and for an examination that never happened. And the state the
              server computes for the dominant population (a gate that ran and
              raised zero checkable claims; 94.8% of runs resolve no evidence
              ref) rendered NOTHING, because the only branch that could carry it
              required `!gate` and a gate was present.

              The axes are the reason the fix is a function and not a fifth
              branch: `runs.status`/`stopped_reason` answer "did the run
              deliver", `certifiable`/`ClaimVerdict` answer "do the figures
              trace", and `objective.check` -- which never reaches this surface
              -- answers "does this address the ask". They are not rungs of one
              ladder: a `complete` run can trace nothing and a `partial` run can
              trace everything, both deterministically. So the line names its
              axis instead of implying a rank. */}
          {!withheld && line && (
            <span
              className={
                line.tone === 'caution'
                  ? 'flex items-center gap-1 rounded-[var(--radius-sm)] px-1 py-1 t-2xs'
                  : 'flex items-center gap-1 t-2xs text-[var(--text-muted)]'
              }
              style={
                line.tone === 'caution'
                  ? { color: 'var(--caution)', background: 'var(--caution-dim)' }
                  : undefined
              }
              title={line.title}
            >
              {line.icon === 'check' ? (
                <ShieldCheck className="h-2.5 w-2.5" />
              ) : (
                <ShieldAlert className="h-2.5 w-2.5" />
              )}
              {line.words}
            </span>
          )}
        </div>

        {withheld ? (
          <div
            className="raised mt-1 rounded-[var(--radius-lg)] px-2 py-2"
            style={{ borderLeft: '2px solid var(--caution)' }}
          >
            <div className="t-sm" style={{ color: 'var(--caution)' }}>
              {gate!.blocking_count} unsupported claim{gate!.blocking_count === 1 ? '' : 's'} — answer withheld
            </div>
            {firstBlocking && (
              <p className="mt-1 t-sm text-[var(--text-muted)]">
                {firstBlocking.reason}
              </p>
            )}
            <details className="mt-1">
              <summary className="cursor-pointer list-none t-xs text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
                Show unverified text
              </summary>
              <Markdown
                text={step.description}
                className="mt-1 t-sm text-[var(--text-faint)]"
              />
            </details>
          </div>
        ) : (
          /* Withheld prose does not get its illustrations: a table beside an
             answer the gate blocked would be evidence for a claim the gate
             refused to certify. So the withheld branch above renders
             `Markdown` alone, and only this one is given the figures. */
          <Body
            text={step.description}
            items={artefacts}
            // 68ch was the prose-measure default and it wrapped the reply well
            // short of the pane, so the answer sat in a narrow column with the
            // question floating far to its right. 92ch still stops a line
            // getting genuinely hard to track on a wide monitor, and on this
            // pane it simply means the reply runs to the edge like the
            // question now does.
            className="mt-1 t-md text-[var(--text-secondary)]"
          />
        )}
      </div>
    </div>
  );
};

/**
 * The three things the founder asked for, in one card.
 *
 *   1. show what we found      — publisher, format, size, why, and the probe
 *                                error when there is one.
 *   2. ask before downloading  — nothing is fetched until Approve is pressed.
 *   3. paste a link            — same endpoint, same verification.
 *
 * A candidate that failed its probe is shown but cannot be ticked: the honest
 * distinction between "you could have this" and "this did not answer" is the
 * whole reason to render a list rather than a sentence.
 */
const SourceOffer: React.FC<{
  candidates: SourceCandidate[];
  busy: boolean;
  onApprove: (urls: string[]) => void;
  onDismiss: () => void;
}> = ({ candidates, busy, onApprove, onDismiss }) => {
  const reachable = candidates.filter((c) => !c.error);
  const [ticked, setTicked] = useState<string[]>(() => []);
  const [pasted, setPasted] = useState('');
  // A fetched candidate leaves the list, so a tick that outlived it would keep
  // the button reading "Approve and fetch (1)" with nothing selected.
  const picked = ticked.filter((u) => candidates.some((c) => c.url === u));
  const setPicked = setTicked;

  const toggle = (url: string) =>
    setPicked((prev) => (prev.includes(url) ? prev.filter((u) => u !== url) : [...prev, url]));

  const host = (url: string) => {
    try {
      return new URL(url).host;
    } catch {
      return url;
    }
  };
  const kb = (n?: number) => (n ? `${(n / 1024).toFixed(0)} KB` : null);
  const format = (c: SourceCandidate) => {
    const ct = c.provenance?.contentType?.split(';')[0];
    if (ct) return ct.replace(/^(application|text)\//, '');
    const ext = c.url.split('?')[0].split('.').pop();
    return ext && ext.length <= 5 ? ext.toLowerCase() : null;
  };

  return (
    <div className="pane p-3">
      <div className="t-eyebrow mb-1">Sources found — nothing downloaded yet</div>
      <p className="t-sm text-[var(--text-muted)]">
        {reachable.length > 0
          ? `${reachable.length} of these answered a probe — nothing has been read from them yet. Pick the ones you want and Labrynn will fetch, parse and attach them.`
          : 'None of these answered. Paste a link you would rather it used.'}
      </p>

      <div className="mt-2 space-y-1">
        {candidates.map((c) => {
          const on = picked.includes(c.url);
          const dead = !!c.error;
          // A blank licence is never rendered as if it were permission: the
          // publisher said nothing, and that is the thing to show.
          const licence = c.provenance
            ? c.provenance.licence || (c.provenance.licenceKnown ? null : 'licence not stated')
            : null;
          const meta = [
            host(c.provenance?.url || c.url),
            format(c),
            kb(c.provenance?.sizeBytes),
            licence,
          ].filter(Boolean);
          return (
            <label
              key={c.url}
              className={`row-quiet flex cursor-pointer items-start gap-2 ${
                dead ? 'cursor-default opacity-55' : ''
              }`}
            >
              <input
                type="checkbox"
                checked={on}
                disabled={dead || busy}
                onChange={() => toggle(c.url)}
                className="mt-1 h-3.5 w-3.5 shrink-0 accent-[var(--text-primary)]"
              />
              {/* THREE SIZES IN ONE CARD WAS THE PROBLEM. The title sat at
                  `t-sm` beside a `t-md` reply, and the sentence describing the
                  source dropped again to `t-2xs` — so a single row used three
                  measures and none of them matched the prose above it.
                  The rule on this surface, applied here:
                    CONTENT    t-md   the title, which is the thing being chosen
                    SUPPORTING t-sm   the sentence about it
                    META       t-2xs  mono: domain, type, licence
                  Rank now reads off size instead of being contradicted by it. */}
              <span className="min-w-0 flex-1">
                <span className="t-md block truncate text-[var(--text-secondary)]">
                  {c.title || c.url}
                </span>
                <span className="t-2xs mt-1 block truncate font-mono text-[var(--text-faint)]">
                  {meta.join(' · ')}
                </span>
                {(c.why || c.error) && (
                  <span
                    className="t-sm mt-1 block"
                    style={{ color: dead ? 'var(--caution)' : 'var(--text-muted)' }}
                  >
                    {c.error || c.why}
                  </span>
                )}
              </span>
            </label>
          );
        })}
      </div>

      <div className="mt-2 flex items-center gap-2">
        <button
          onClick={() => onApprove(picked)}
          disabled={picked.length === 0 || busy}
          className="btn-primary t-sm flex items-center gap-1 rounded-[var(--radius)] px-2 py-1 disabled:opacity-40"
        >
          {busy ? (
            <Loader2 className="h-3 w-3 animate-spin" />
          ) : (
            <Download className="h-3 w-3" />
          )}
          {busy
            ? 'Fetching…'
            : `Approve and fetch${picked.length ? ` (${picked.length})` : ''}`}
        </button>
        <button
          onClick={onDismiss}
          disabled={busy}
          className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1 text-[var(--text-muted)]"
        >
          None of these
        </button>
      </div>

      {/* Paste a specific link. Same endpoint, same verification — an approved
          link still has to parse into rows before it becomes a source. */}
      <div className="mt-2 border-t border-[var(--line-faint)] pt-2">
        <div className="composer-raised relative flex items-center">
          <Link2 className="ml-2 h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]" />
          <input
            value={pasted}
            onChange={(e) => setPasted(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && pasted.trim() && !busy) {
                onApprove([pasted.trim()]);
                setPasted('');
              }
            }}
            placeholder="…or paste a link you want fetched"
            className="t-sm min-w-0 flex-1 bg-transparent py-2 pl-2 text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />
          <button
            onClick={() => {
              onApprove([pasted.trim()]);
              setPasted('');
            }}
            disabled={!pasted.trim() || busy}
            // IN FLOW, not absolute. "Fetch" is a word, so its width depends on
            // the font and the language — there is no `--send-size` to derive a
            // clearance from, and `pr-16` was a guess that would be wrong the
            // first time this string is translated. A flex sibling reserves
            // exactly its own width, whatever that turns out to be.
            className="btn-ghost t-sm mr-1.5 shrink-0 rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)] disabled:opacity-40"
          >
            Fetch
          </button>
        </div>
      </div>
    </div>
  );
};

/**
 * THE RUN, AS AN ANSWER WITH ITS SHAPE.
 *
 * Measured: 1 of 133 answers presented answer → evidence → caveat → next step
 * in its prose, and one real answer came back as `Shalbourne, 43.0, difference
 * 1.375` — a figure with nothing around it. The backend is composing those
 * slots; this is how they are presented, and the presentation carries the
 * structure whether or not the prose does. `answerSlots` in `lib/run.ts` fills
 * each slot from a field the harness filed, and an absent slot says so.
 */
/** One slot of the run card: a label in the gutter, the fact beside it. */
const Slot: React.FC<{ label: string; tone?: 'caution'; children: React.ReactNode }> = ({
  label,
  tone,
  children,
}) => (
  <div className="grid grid-cols-[7ch_minmax(0,1fr)] gap-2">
    <span className="t-2xs pt-1 font-mono uppercase tracking-wide text-[var(--text-faint)]">{label}</span>
    <div
      className="t-sm min-w-0"
      style={{ color: tone === 'caution' ? 'var(--caution)' : 'var(--text-secondary)' }}
    >
      {children}
    </div>
  </div>
);

const RunCard: React.FC<{ state: RunState; onOpenReport: () => void }> = ({
  state,
  onOpenReport,
}) => {
  const words = outcomeWords(state.runStatus);
  const line = trustLine(state.gate, null);
  const slots = answerSlots(state, line?.words ?? null);
  // The lead paragraph. A partial run's answer carries every observation it
  // recorded beneath its first paragraph; that belongs to the Report.
  const lead = slots.answer ? slots.answer.split('\n\n')[0] : null;
  const tone =
    words.tone === 'measured'
      ? 'tag tag-measured'
      : words.tone === 'projected'
        ? 'tag tag-projected'
        : words.tone === 'withheld'
          ? 'tag tag-withheld'
          : 'tag';
  return (
    <div className="pane space-y-3 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="t-eyebrow">The run</span>
        <span className={tone} title={state.stoppedReason ? `stop reason: ${state.stoppedReason}` : undefined}>
          {words.label}
        </span>
        <button
          onClick={onOpenReport}
          className="chip-quiet t-sm ml-auto inline-flex items-center gap-1 px-3 py-1"
        >
          Open the report
        </button>
      </div>
      {lead ? (
        <Markdown text={lead} className="t-md text-[var(--text-primary)]" />
      ) : (
        <p className="t-md text-[var(--text-muted)]">No answer was composed.</p>
      )}
      <div className="space-y-2 border-t border-[var(--line-faint)] pt-2">
        <Slot label="evidence">{slots.evidence}</Slot>
        {slots.caveat ? (
          <Slot label="caveat" tone="caution">
            {slots.caveat}
          </Slot>
        ) : (
          <Slot label="caveat">None recorded.</Slot>
        )}
        <Slot label="next">{slots.next}</Slot>
      </div>
    </div>
  );
};
