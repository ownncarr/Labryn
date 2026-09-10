'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import {
  ArrowUp,
  X,
  FileSpreadsheet,
  Loader2,
  AlertTriangle,
  Play,
} from 'lucide-react';

import { BACKEND } from '@/lib/api';
import type { Listing, SavedModel, SavedPipeline, SystemStatus } from '@/lib/api';
import type { DatasetProfile, Project } from '@/types/labryn';
import { useLabryn } from '@/lib/store';

/** A short, human workspace name from the first question asked. */
function titleFor(objective: string): string {
  const cleaned = objective.replace(/\s+/g, ' ').trim();
  if (cleaned.length <= 42) return cleaned || 'New workspace';
  return `${cleaned.slice(0, 42).trimEnd()}…`;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** The em dash is the house answer for a figure nobody measured. Every number
 *  on this screen routes through here rather than through `?? 0`: a zero is a
 *  measurement, and inventing one is the single failure mode this screen is
 *  designed against. */
const NONE = '—';

/** A count, or the dash. A profile cached by an older build can be missing a
 *  figure the live API always sends, and `?? 0` there would print a measurement
 *  nobody took — "0 rows" for a file with eight million. */
function num(n: number | undefined | null): string {
  return typeof n === 'number' ? n.toLocaleString() : NONE;
}

/** "today 15:31" / "yesterday 17:40" / "8 Sep". Returns the em dash rather than
 *  "Invalid Date" for the two timestamp formats the harness mixes (`createdAt`
 *  is space-separated and TZ-less, step timestamps are ISO+00:00). */
function whenLabel(raw: string | undefined): string {
  if (!raw) return NONE;
  const d = new Date(raw.includes('T') ? raw : raw.replace(' ', 'T'));
  if (Number.isNaN(d.getTime())) return NONE;
  const time = d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (day === today) return `today ${time}`;
  if (day === today - 86400000) return `yesterday ${time}`;
  return d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

/** The last moment anything actually happened in a workspace. The harness sends
 *  no `updatedAt`, so the newest STEP is the only real evidence of activity;
 *  `createdAt` is the fallback and, for a workspace with no steps, is also the
 *  truth. Nothing here is guessed forward. */
function lastActivity(p: Project): string | undefined {
  const stamps = (p.steps ?? []).map((s) => s.timestamp).filter(Boolean);
  return stamps.length ? stamps[stamps.length - 1] : p.createdAt;
}

/** A shelf, or a rail pane: a titled surface with a bounded count, and three
 *  distinct bodies — could not read / read and empty / rows.
 *
 *  One component for all five, because these three states are exactly where
 *  this codebase keeps drifting: a failed read and an empty table are different
 *  facts, and a pane that drops out of the layout when its data is missing
 *  loses the design instead of telling the truth. */
const Shelf: React.FC<{
  label: string;
  /** The mono bound beside the label — a count, or what this does NOT include. */
  qualifier: string;
  href?: string;
  emptyTitle: string;
  empty: string;
  /** Set when the list could not be READ. */
  error?: string | null;
  loading?: boolean;
  count: number;
  className?: string;
  children?: React.ReactNode;
}> = ({ label, qualifier, href, emptyTitle, empty, error, loading, count, className, children }) => (
<section className={`pane flex min-h-0 flex-col ${className ?? ''}`}>
    <header className="pane-header flex shrink-0 items-baseline justify-between gap-2">
      <span className="section-head">
        <span className="label">{label}</span>
      </span>
      {href && count > 0 ? (
        <Link
          href={href}
          className="section-head shrink-0 transition-colors hover:text-[var(--text-secondary)]"
        >
          <span className="qualifier">{qualifier}</span>
        </Link>
      ) : (
        <span className="section-head shrink-0">
          <span className="qualifier">{qualifier}</span>
        </span>
      )}
    </header>
    <div className="min-h-0 flex-1 overflow-y-auto p-1">
      {error ? (
        <div className="empty-state">
          <span className="empty-state-glyph">
            <AlertTriangle className="h-4 w-4" strokeWidth={1.5} />
          </span>
          <span className="empty-state-title">Could not read this list</span>
          <p className="empty-state-body">{error} This shelf is not empty — it is unread.</p>
        </div>
      ) : loading ? (
        <div className="flex h-full items-center justify-center py-6">
          <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
        </div>
      ) : count === 0 ? (
        <div className="empty-state">
          <span className="empty-state-title">{emptyTitle}</span>
          <p className="empty-state-body">{empty}</p>
        </div>
      ) : (
        <div className="flex flex-col gap-1">{children}</div>
      )}
    </div>
  </section>
);

/** One standing permission. The glyph carries the answer so the line does not
 *  have to be read to be classified: a tick for allowed, `!` for conditional,
 *  `✗` for refused — the reference's own three states. */
const Permission: React.FC<{
  state: 'allowed' | 'conditional' | 'refused';
  children: React.ReactNode;
}> = ({ state, children }) => (
  <li className="flex items-baseline gap-2">
    <span
      aria-hidden
      className="t-2xs w-[1ch] shrink-0 font-mono"
      style={{
        color:
          state === 'allowed'
            ? 'var(--measured)'
            : state === 'conditional'
              ? 'var(--projected)'
              : 'var(--over)',
      }}
    >
      {state === 'allowed' ? '✓' : state === 'conditional' ? '!' : '✗'}
    </span>
    <span className="t-sm text-[var(--text-secondary)]">{children}</span>
  </li>
);

export default function WelcomePage() {
  const router = useRouter();
  const {
    projects,
    activeProject,
    selectProject,
    updateObjective,
    updateDataset,
    createProjectAsync,
    sendTurn,
    projectsError,
    projectsLoading,
  } = useLabryn();

  const [prompt, setPrompt] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const canSubmit = prompt.trim().length > 0 && !busy;

  /** Grow to fit the question, and let CSS decide when to stop.
   *
   * The ceiling used to live here as a clamp AND in the textarea's `max-h-[…]`
   * class — one cap, written twice, in two languages, free to disagree. The
   * inline height is now only ever "as tall as the text", `max-height` clamps
   * it, and the textarea's own `overflow: auto` scrolls past that.
   */
  const autoGrow = () => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
  };

  const attach = (f: File | undefined | null) => {
    if (!f) return;
    setError(null);
    setFile(f);
  };

  const submit = async () => {
    if (!canSubmit) return;
    setBusy(true);
    setError(null);
    try {
      const objective = prompt.trim();

      // This screen always starts something NEW. Reusing activeProject here
      // meant returning home from a workspace and asking an unrelated question
      // silently appended to it, mixing two investigations in one history.
      // To continue existing work you pick it from the switcher, which opens
      // the workspace directly. Created server-side so it persists and can be
      // deleted; there is deliberately no default workspace to fall back on.
      const projectId = await createProjectAsync(titleFor(objective), objective);
      updateObjective(objective, projectId);

      // Upload BEFORE the first turn, so the agent sees the dataset when it
      // decides what this message needs. Sending first would make it answer
      // "attach a file" about a file the user already attached.
      if (file) {
        const { uploadDatasetToBackend } = await import('@/lib/api');
        const profile = await uploadDatasetToBackend(file, projectId);
        updateDataset(profile, projectId);
      }

      // Actually SEND the first message. This screen used to only name the
      // workspace after it and navigate; the workspace then rendered the
      // objective as a chat bubble, so it looked like a message had been sent
      // when the agent had never seen it — the "I typed hi and got no reply"
      // bug. sendTurn takes the id explicitly because React has not committed
      // the new activeProjectId yet.
      await sendTurn(projectId, objective);
      router.push('/analysis');
    } catch (e) {
      setError(
        e instanceof Error
          ? `${e.message} — is the backend running on ${BACKEND}?`
          : `Could not reach the Labrynn backend on ${BACKEND}.`
      );
      setBusy(false);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void submit();
    }
  };

  // Saved pipelines and models, across every workspace — this screen is not
  // scoped to one. Both degrade to [] rather than blocking the page: the
  // composer is what this screen is for.
  const [pipelines, setPipelines] = useState<Listing<SavedPipeline> | null>(null);
  const [models, setModels] = useState<Listing<SavedModel> | null>(null);
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const { fetchAllPipelinesAPI, fetchAllModelsAPI } = await import('@/lib/api');
      const [ps, ms] = await Promise.all([fetchAllPipelinesAPI(), fetchAllModelsAPI()]);
      if (!cancelled) {
        setPipelines(ps);
        setModels(ms);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // The sandbox ceilings the permission pane quotes. Read from /health, never
  // written here and never defaulted: an unread limit renders as an em dash,
  // because a made-up ceiling in a pane titled "what Labrynn may do" is the
  // worst possible place for a plausible number.
  const [limits, setLimits] = useState<SystemStatus['limits'] | null>(null);
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const { fetchSystemStatusAPI } = await import('@/lib/api');
        const s = await fetchSystemStatusAPI();
        if (!cancelled) setLimits(s.limits ?? null);
      } catch {
        // Leave it null. Every consumer already renders the dash.
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  // ── Derived shelves ───────────────────────────────────────────────────────
  const recent = useMemo(
    () =>
      [...projects]
        .sort((a, b) => (lastActivity(b) ?? '').localeCompare(lastActivity(a) ?? ''))
        .slice(0, 5),
    [projects]
  );

  /** Files on the bench: every dataset the harness has actually profiled,
   *  deduplicated by name and newest first. Nothing is listed that was not
   *  profiled — an "attached but unread" file has no record to read. */
  const benchFiles = useMemo(() => {
    const seen = new Map<string, { profile: DatasetProfile; project: Project }>();
    for (const p of projects) {
      const d = p.dataset;
      if (!d?.fileName || seen.has(d.fileName)) continue;
      seen.set(d.fileName, { profile: d, project: p });
    }
    return [...seen.values()].slice(0, 8);
  }, [projects]);

  /** The profile whose columns the suggestion strip and the composer status
   *  line are written from — and it is named on screen, because it belongs to
   *  the last workspace opened, not to this composer. A newly attached file has
   *  no profile yet, so while one is attached under a different name the strip
   *  stays quiet rather than describing the wrong columns. */
  const profile = activeProject?.dataset ?? null;
  const profileApplies = !!profile && (!file || file.name === profile.fileName);

  /** The mono line under the composer: rows, columns, and the type census —
   *  all four read straight off the profile. "5 usable as features, 2 dropped"
   *  from the reference is NOT here: the harness sends no feature selection, and
   *  a usability rule invented in the view would be a number with no run behind
   *  it. */
  const profileLine = useMemo(() => {
    if (!profile) return null;
    const cols = profile.columns ?? [];
    const census = ['numeric', 'categorical', 'datetime', 'boolean', 'text']
      .map((t) => [t, cols.filter((c) => c.type === t).length] as const)
      .filter(([, n]) => n > 0)
      .map(([t, n]) => `${n} ${t}`)
      .join(', ');
    const nulls = cols.filter((c) => (c.nullCount ?? 0) > 0).length;
    return [
      profile.fileName,
      // The reference reads "profiled 15:24". The harness stamps no time on a
      // profile, so the slot is kept and the figure is a dash — the shape of
      // the sentence is the design, the invented clock would be the lie.
      `profiled ${NONE}`,
      `${num(profile.rowCount)} rows × ${num(profile.columnCount)} columns`,
      census || NONE,
      `${nulls} with missing values`,
    ].join(' — ');
  }, [profile]);

  return (
    // The same ground the workspace uses. Without it the shelf panes faded out
    // into a page of exactly their own value at the foot, so they had nothing
    // to sit ON and the right-hand column read as two rules rather than two
    // objects. The ground is what makes the gaps read as space.
    <div
      className="app-ground h-full w-full overflow-y-auto"
      onDragOver={(e) => {
        e.preventDefault();
        setDragActive(true);
      }}
      onDragLeave={() => setDragActive(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragActive(false);
        attach(e.dataTransfer.files?.[0]);
      }}
    >
      {/* Two bands, as the reference has them: the ask, with a rail of standing
          state beside it; then the shelves of what already exists, along the
          foot. The shelves are the reason the rail can stay narrow — the things
          you might pick up are no longer competing with the composer for the
          same column. */}
      <div className="page-shell flex min-h-full flex-col gap-4 pb-4">
        {/* `items-start`, NOT stretch. Stretching the two columns to a shared
            height inflated the rail's second pane — "Since you were last here"
            became a mostly-empty box as tall as the permissions pane beside
            it, which is worse than the ragged bottom edge it was meant to fix.
            Symmetry between two columns holding different amounts is not equal
            heights: it is each ending where its content ends, sharing a top
            line and a grid.

            THE SAME THREE TRACKS AS THE SHELVES BELOW. This was `[3fr_2fr]`,
            which put the rail's left edge at 60% of the width while the third
            shelf's left edge sat at 66.7% — two separate ratios describing one
            column geometry, so they disagreed by ~85px and the page had two
            vertical spines. Spanning 2 of 3 is not an approximation of the
            same thing: the rail is now exactly one shelf wide, and stays that
            way at any width because gap arithmetic is the grid's problem, not
            a ratio's. If the shelf count below ever changes, change it here in
            the same edit — that is the whole reason the track string is
            written identically in both places. */}
        <div className="grid flex-1 grid-cols-1 items-start gap-4 lg:grid-cols-3">
          {/* ── The ask ─────────────────────────────────────────────────── */}
          {/* `lg:self-stretch` on THIS item only, not `items-stretch` on the
              grid. Stretching the grid stretched the rail too, and the rail's
              second pane became a mostly-empty box as tall as the pane above
              it. Here only the ask takes the row's full height, so the
              heading and composer sit at the vertical centre of the space the
              rail defines instead of clinging to the top with 300px of nothing
              under them — and the rail's panes still each end where their own
              content ends. */}
          <div className="flex min-w-0 flex-col justify-center lg:col-span-2 lg:self-stretch">
            {/* The origin. `justify-center` on the column and `mx-auto` here
                put this block on both centre lines of the hero row — and the
                hero row IS the blank space, because it is `flex-1` inside a
                `min-h-full` shell, i.e. the screen minus the shelves. No
                offset: a percentage nudge lands somewhere different on every
                window height anyway.

                `max-w` is on the WRAPPER, not the field, so the heading, the
                composer and the status line all narrow together and keep the
                one spine they centre on. It is the single knob for how wide
                the ask is. */}
            <div className="mx-auto w-full max-w-[44rem]">
            {/* Heading. Display tracking is tight (-0.03em) because letters read
                too far apart as they grow. CENTRED over the composer, not on
                the shell's left edge: the explanatory paragraph that used to
                sit under it is gone, and a lone short heading hard against the
                left margin of a two-thirds-wide column reads as the top of a
                list rather than the label of the field below it. The composer
                is now the spine, and the heading and the status line both
                centre on it. The field's own text stays left — a caret that
                starts in the middle is a typing surface nobody recognises. */}
            <h1 className="t-display mb-5 text-center text-[var(--text-primary)]">
              What are we investigating?
            </h1>

            {/* Composer — the single most prominent object on this screen. Focus
                physically lifts it off the page rather than only recolouring a
                border, so the eye is told where it now is. */}
            <div
              className={`composer-raised composer-focus-lift relative ${
                dragActive ? 'border-[var(--line-strong)] ring-1 ring-[rgba(255,255,255,0.22)]' : ''
              }`}
              style={{ opacity: busy ? 0.72 : 1, transition: 'opacity var(--dur) var(--spring)' }}
            >
              {/* The attachment lives INSIDE the field, beside the question it
                  belongs to, rather than on a bar above it: a separate strip
                  read as a second object and pushed the question down. Mono,
                  because a file name is machine state. The whole chip is the
                  remove control — one target, and no button nested in a
                  button. */}
              {/* No right padding. The button's clearance is the FIELD's, once,
                  derived from `--send-*` — this row said `pr-11` as well, which
                  stacked on top of it and left the field ending 5.6rem short of
                  the composer's own edge with the arrow floating past the end of
                  it. The row runs the full width and the button hovers over the
                  padding the field already reserves. */}
              <div className="flex items-start gap-2 py-1.5 pl-2.5">
                {file && (
                  <button
                    onClick={() => setFile(null)}
                    aria-label={`Remove ${file.name}`}
                    className="chip-quiet animate-fade-in t-2xs mt-[0.15rem] flex max-w-[16ch] shrink-0 items-center gap-1 border-[var(--line-faint)] bg-[rgba(255,255,255,0.045)] px-2 py-[0.15rem] font-mono text-[var(--text-secondary)]"
                  >
                    <FileSpreadsheet className="h-3 w-3 shrink-0" strokeWidth={1.5} />
                    <span className="truncate">{file.name}</span>
                    <X className="h-3 w-3 shrink-0 opacity-70" />
                  </button>
                )}
                <textarea
                  ref={textareaRef}
                  value={prompt}
                  onChange={(e) => {
                    setPrompt(e.target.value);
                    autoGrow();
                  }}
                  onKeyDown={onKeyDown}
                  rows={1}
                  placeholder={
                    dragActive ? 'Drop the file to attach it…' : 'Ask a question about your data…'
                  }
                  className="composer-field t-md block max-h-[16rem] min-w-0 flex-1 resize-none bg-transparent text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
                />
              </div>

              {/* The file input stays (drag-and-drop and the empty-state button in
                  the workspace both use it); the visible "Attach data" button and the
                  format tags are gone — they crowded a composer whose one job is to
                  take a question. */}
              <input
                ref={fileInputRef}
                type="file"
                accept=".csv,.tsv,.json,.jsonl,.parquet"
                className="hidden"
                onChange={(e) => attach(e.target.files?.[0])}
              />

              <button
                onClick={() => void submit()}
                disabled={!canSubmit}
                aria-label="Start investigation"
                className={`composer-send ${
                  canSubmit
                    ? 'btn-primary opacity-100'
                    : 'bg-transparent text-[var(--text-faint)] opacity-40'
                }`}
              >
                {busy ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <ArrowUp className="h-3.5 w-3.5" />
                )}
              </button>
            </div>

            {/* The status line: what is known about the data in play, in mono,
                on one line. An attached file has NOT been profiled — the upload
                happens on send — and saying so is the difference between a
                promise and a claim. */}
            {file && (
              <div className="mt-2 flex items-baseline justify-center gap-2 px-1">
                <span className="state-dot mt-[0.35rem]" />
                <span className="t-2xs font-mono text-[var(--text-muted)]">
                  {file.name} — {formatBytes(file.size)} — not profiled yet; Labrynn profiles it
                  when you send
                </span>
              </div>
            )}
            {profileLine && (!file || profileApplies) && (
              <div className="mt-2 flex items-baseline justify-center gap-2 px-1">
                <span className="state-dot state-dot-measured mt-[0.35rem]" />
                <span className="t-2xs font-mono text-[var(--text-muted)]">{profileLine}</span>
              </div>
            )}

            {/* The composer used to stay fully inviting while the harness was
                unreachable, so the user found out by typing a question and pressing
                Enter. The list request has already failed by then; say so. */}
            {projectsError && !error && (
              <div className="notice-warn t-sm mt-2 px-3 py-2">
                <AlertTriangle className="mt-1 h-3.5 w-3.5 shrink-0 opacity-80" />
                <span>
                  The harness is not answering, so a question sent now will not reach it.{' '}
                  Your existing workspaces are unread, not gone.
                </span>
              </div>
            )}

            {error && (
              <div className="notice-warn animate-fade-in t-md mt-2 px-3 py-2">
                <AlertTriangle className="mt-1 h-4 w-4 shrink-0 opacity-80" />
                <span>{error}</span>
              </div>
            )}

          </div>
          </div>

          {/* ── The rail: what is permitted here ─────────────────────────── */}
          {/* `lg:self-stretch` + `flex-1` on the one pane inside: the card
              takes the height its removed neighbour used to hold, rather than
              leaving a stub above 200px of nothing. Nothing here is a pixel
              number — the hero row is `flex-1` inside a `min-h-full` shell, so
              it is exactly "the screen, minus the shelves", and it re-solves
              itself on every window size instead of looking right on one. */}
          <div className="flex flex-col gap-4 lg:self-stretch">
            <section className="pane flex flex-1 flex-col">
              <header className="pane-header shrink-0">
                <span className="section-head">
                  <span className="label">What Labrynn may do here</span>
                  <span className="qualifier">standing permissions</span>
                </span>
              </header>
              <div className="flex flex-col gap-3 p-3">
                <p className="t-sm text-[var(--text-muted)]">
                  Standing permissions for this workspace. Anything outside them stops and asks.
                </p>
                <ul className="flex flex-col gap-2">
                  <Permission state="allowed">
                    Read the files you attach, and profile them before answering.
                  </Permission>
                  <Permission state="allowed">
                    Run Python in a sandbox, no shell{' '}
                    <span className="tag ml-1">
                      {limits ? `${limits.maxRamMb} MB` : NONE}
                    </span>{' '}
                    <span className="tag">
                      {limits ? `${limits.sandboxTimeoutSec}s a step` : `${NONE} a step`}
                    </span>
                  </Permission>
                  <Permission state="conditional">
                    Reach the network only for a URL you paste, and it shows you what came back.
                  </Permission>
                  <Permission state="refused">
                    Keep anything after a run. Outputs land in this workspace and nowhere else.
                  </Permission>
                </ul>

                {/* Compute budget. The ceiling is real — /health sends it. What
                    has been SPENT is not measured anywhere in the harness, so
                    the bar is drawn as a track with its ceiling tick and no
                    fill: a 0% fill would claim nothing had been used, which is
                    a measurement nobody took. */}
                <div className="mt-1 border-t border-[var(--line-faint)] pt-3">
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="t-sm text-[var(--text-secondary)]">Compute budget today</span>
                    <span className="t-2xs font-mono text-[var(--text-muted)]">
                      {NONE} of {limits ? `${limits.maxTimeMin}m` : NONE} left
                    </span>
                  </div>
                  <div className="bar mt-2" style={{ ['--cap' as string]: '100%' }}>
                    <span className="cap" />
                  </div>
                  <p className="t-2xs mt-1 font-mono text-[var(--text-faint)]">
                    nothing meters today&rsquo;s use yet
                  </p>
                </div>
              </div>
            </section>
          </div>
        </div>

        {/* ── The shelves: what already exists ──────────────────────────── */}
        <div className="grid shrink-0 grid-cols-1 gap-4 lg:grid-cols-3">
          <Shelf
            // BOUNDED, and identical across the three. The body already
            // scrolls; it simply had no height to scroll inside, so 183
            // investigations and 29 pipelines rendered in full and the page
            // ran metres long. Equal heights are also what lines the row up:
            // three panes each grown to their own content cannot.
            //
            // On the SHELF, not in it — `Shelf` also serves the rail, and a
            // height baked into the component forced that pane to 21rem of
            // mostly nothing.
            className="shelf-bounded"
            label="Pick up where you left off"
            qualifier={`${projects.length} investigation${projects.length === 1 ? '' : 's'}`}
            href="/projects"
            error={projectsError}
            loading={projectsLoading && projects.length === 0}
            count={recent.length}
            emptyTitle="Nothing to pick up yet"
            empty="Ask your first question above. Every investigation stays here with the step it reached and the file it read."
          >
            {recent.map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  selectProject(p.id);
                  router.push('/analysis');
                }}
                className="row-quiet group block w-full text-left"
              >
                <div className="t-sm line-clamp-2 text-[var(--text-secondary)] transition-colors group-hover:text-[var(--text-primary)]">
                  {p.objective || p.name}
                </div>
                <div className="t-2xs mt-[0.15rem] flex flex-wrap items-baseline gap-x-2 gap-y-1 font-mono text-[var(--text-faint)]">
                  {/* The step count is the number of steps RECORDED. The
                      harness sends no plan total, so this is never rendered as
                      "step 3 of 4" — the denominator does not exist. */}
                  {p.status === 'analyzing' ? (
                    <span className="tag tag-projected">
                      <span className="state-dot state-dot-projected" />
                      step {(p.steps ?? []).length} running
                    </span>
                  ) : p.status === 'ready' ? (
                    <span className="tag tag-measured">
                      {(p.steps ?? []).length} steps complete
                    </span>
                  ) : p.status === 'profiling' ? (
                    <span className="tag tag-projected">profiling</span>
                  ) : (
                    <span className="tag">
                      {(p.steps ?? []).length === 0
                        ? 'no steps yet'
                        : `${(p.steps ?? []).length} steps`}
                    </span>
                  )}
                  <span>{whenLabel(lastActivity(p))}</span>
                  <span className="truncate">{p.dataset?.fileName ?? NONE}</span>
                </div>
              </button>
            ))}
          </Shelf>

          <Shelf
            // BOUNDED, and identical across the three. The body already
            // scrolls; it simply had no height to scroll inside, so 183
            // investigations and 29 pipelines rendered in full and the page
            // ran metres long. Equal heights are also what lines the row up:
            // three panes each grown to their own content cannot.
            //
            // On the SHELF, not in it — `Shelf` also serves the rail, and a
            // height baked into the component forced that pane to 21rem of
            // mostly nothing.
            className="shelf-bounded"
            label="Run a saved pipeline"
            qualifier={`${pipelines?.rows.length ?? 0} saved`}
            href="/pipelines"
            error={pipelines?.error}
            loading={!pipelines}
            count={pipelines?.rows.length ?? 0}
            emptyTitle="Build your first pipeline"
            // The value is repeatability WITHOUT a conversation: same steps, new
            // data, one click. Not portability — the pipeline stays in the
            // harness, which is the one promise this copy must not break.
            empty="Ask Labrynn to turn an investigation into a pipeline. After that it runs on demand — same steps, new data, no need to explain yourself again — and the results are yours to take."
          >
            {(pipelines?.rows ?? []).map((p) => (
              <button
                key={`${p.pipelineId}-${p.version}`}
                // Straight to the re-run screen, not into the chat that made it.
                // Re-running without a conversation is the entire point.
                onClick={() => router.push(`/pipelines?id=${encodeURIComponent(p.pipelineId)}`)}
                className="row-quiet group flex w-full items-start gap-2 text-left"
              >
                <span className="min-w-0 flex-1">
                  <span className="t-sm line-clamp-2 block font-mono text-[var(--text-secondary)] transition-colors group-hover:text-[var(--text-primary)]">
                    {p.name || p.pipelineId}
                  </span>
                  <span className="t-2xs mt-[0.15rem] block font-mono text-[var(--text-faint)]">
                    {/* Steps, version and the save date are on the wire. Run
                        count, last run and a headline metric are NOT — the
                        harness records no runs against a saved pipeline — so
                        they are dashes rather than an encouraging zero. */}
                    {p.steps.length} step{p.steps.length === 1 ? '' : 's'} · v{p.version} · saved{' '}
                    {whenLabel(p.createdAt)} · ran {NONE} · last {NONE}
                  </span>
                </span>
                <span className="t-2xs shrink-0 font-mono text-[var(--text-faint)]">{NONE}</span>
                {/* Decorative: the row itself is the control, so this stays a
                    span. A button inside a button is invalid and the second
                    target did the same thing as the first. */}
                <span
                  aria-hidden
                  className="raised mt-[0.1rem] flex h-5 w-5 shrink-0 items-center justify-center rounded-[var(--radius-sm)] text-[var(--text-secondary)]"
                >
                  <Play className="h-2.5 w-2.5" strokeWidth={2} />
                </span>
              </button>
            ))}
          </Shelf>

          <Shelf
            // BOUNDED, and identical across the three. The body already
            // scrolls; it simply had no height to scroll inside, so 183
            // investigations and 29 pipelines rendered in full and the page
            // ran metres long. Equal heights are also what lines the row up:
            // three panes each grown to their own content cannot.
            //
            // On the SHELF, not in it — `Shelf` also serves the rail, and a
            // height baked into the component forced that pane to 21rem of
            // mostly nothing.
            className="shelf-bounded"
            label="On the bench"
            qualifier={`${benchFiles.length} file${benchFiles.length === 1 ? '' : 's'}`}
            error={projectsError}
            loading={projectsLoading && projects.length === 0}
            // The bench is empty only when there is neither a profiled file nor
            // a kept model; a machine with fifty models and no attached file
            // still has something on the bench.
            count={benchFiles.length + (models?.rows.length ?? 0)}
            emptyTitle="The bench is empty"
            empty="Attach a dataset and ask for a baseline. Profiled files and the models Labrynn kept both land here."
          >
            {benchFiles.map(({ profile: d, project: p }) => (
              <button
                key={d.fileName}
                onClick={() => {
                  selectProject(p.id);
                  router.push('/analysis');
                }}
                className="row-quiet flex w-full items-start gap-2 text-left"
              >
                <span className="min-w-0 flex-1">
                  <span className="t-sm block truncate font-mono text-[var(--text-secondary)]">
                    {d.fileName}
                  </span>
                  <span className="t-2xs mt-[0.15rem] block font-mono text-[var(--text-faint)]">
                    {num(d.rowCount)} rows × {num(d.columnCount)} columns
                  </span>
                </span>
                {/* `profiled` is a measured fact: the profile is what is being
                    read to draw this row. No time is shown — the harness stamps
                    none on a profile. */}
                <span className="tag tag-measured mt-[0.1rem] shrink-0">profiled</span>
              </button>
            ))}

            {models?.error ? (
              <div className="notice-warn t-2xs mx-1 mt-2 px-2 py-2">
                <AlertTriangle className="mt-[0.15rem] h-3 w-3 shrink-0 opacity-80" />
                <span>{models.error} The models are unread, not absent.</span>
              </div>
            ) : (
              <>
                <div className="section-head mt-3 px-2 pb-1">
                  <span className="label t-sm">Models kept from these runs</span>
                  <span className="qualifier">{models ? models.rows.length : NONE}</span>
                </div>
                {models && models.rows.length === 0 && (
                  <p className="t-2xs px-2 font-mono text-[var(--text-faint)]">
                    nothing kept yet
                  </p>
                )}
                {(models?.rows ?? []).slice(0, 8).map((m, i) => (
                  <button
                    key={m.id || `${m.name}-${i}`}
                    onClick={() => {
                      selectProject(m.projectId);
                      router.push('/analysis');
                    }}
                    className="row-quiet flex w-full items-start gap-2 text-left"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="t-sm block truncate font-mono text-[var(--text-secondary)]">
                        {m.name || m.algorithm || 'Model'}
                      </span>
                      <span className="t-2xs mt-[0.15rem] block font-mono text-[var(--text-faint)]">
                        {/* Both halves are measured, or neither is shown. */}
                        measured{' '}
                        {typeof m.actualTimeSec === 'number' ? `${m.actualTimeSec}s` : NONE} ·{' '}
                        {typeof m.featuresUsed === 'number' ? m.featuresUsed : NONE} features
                      </span>
                    </span>
                    {/* The API sends `metricScore`; the old read was `cvScore`,
                        which it has never sent, so every row showed a status
                        word where its number should be. A refused candidate has
                        no score and gets no green figure — that refusal is the
                        thing this screen exists to make visible. */}
                    {typeof m.metricScore === 'number' ? (
                      <span
                        className="t-2xs mt-[0.1rem] shrink-0 font-mono tabular"
                        style={{ color: 'var(--measured)' }}
                      >
                        {m.metricScore.toFixed(4)}
                      </span>
                    ) : m.rejectionReason ? (
                      <span className="tag tag-projected mt-[0.1rem] shrink-0">not run</span>
                    ) : (
                      <span className="t-2xs mt-[0.1rem] shrink-0 font-mono text-[var(--text-faint)]">
                        {NONE}
                      </span>
                    )}
                  </button>
                ))}
              </>
            )}
          </Shelf>
        </div>
      </div>
    </div>
  );
}
