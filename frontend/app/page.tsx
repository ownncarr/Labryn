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
import type {
  Listing,
  ResourceIndex,
  ResourceRow,
  SavedPipeline,
  SystemStatus,
  UsageReport,
} from '@/lib/api';
import type { Project } from '@/types/labryn';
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

/** The signed-in account. Hardcoded at the operator's request — there is no
 *  auth layer in the harness yet, so this is a placeholder standing where one
 *  will read a session. Everything BELOW it in the panel is live; only these
 *  three lines are fixed, which is why they are grouped here rather than
 *  scattered through the JSX where they would be mistaken for fetched values. */
const ACCOUNT_NAME = 'Onkar Belure';
const ACCOUNT_PLAN = 'Pro plan';
/** Seeded, so the same face comes back on every load — a "random" avatar that
 *  re-rolls each render reads as a rendering bug. SVG from a public generator;
 *  the card falls back to initials if it cannot be fetched. */
const AVATAR_URL =
  'https://api.dicebear.com/9.x/notionists/svg?seed=Onkar&backgroundColor=b6e3f4,c0aede,ffd5dc';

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

/** A token count, abbreviated, with the unknown case kept distinguishable.
 *
 *  `null` is NOT zero. A token figure is dollars over a rate, so it is unknown
 *  whenever the catalogue is unreachable or the model is unpriced — and a `0`
 *  in a panel headed "available" reads as an empty account. The dash is the
 *  only honest rendering of a number nobody could compute. */
const tokens = (n: number | null | undefined): string => {
  if (n === null || n === undefined) return NONE;
  if (n >= 1e9) return `${(n / 1e9).toFixed(n >= 1e10 ? 0 : 2)}B`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(n >= 1e8 ? 0 : 1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(n >= 1e5 ? 0 : 1)}k`;
  return String(n);
};

/** One figure in the budget panel: the number big, what it is above it, and
 *  where it came from below. The provenance line is not decoration — two of
 *  these three numbers are derived from a rate, and a reader who cannot tell a
 *  measurement from an extrapolation cannot act on either. */
const Metric: React.FC<{
  label: string;
  value: string;
  note: string;
  tone?: 'measured' | 'projected';
}> = ({ label, value, note, tone }) => (
  <div className="flex flex-col gap-0.5">
    <span className="t-2xs uppercase tracking-wide text-[var(--text-muted)]">{label}</span>
    <span
      className="font-mono text-lg leading-tight"
      style={{ color: tone ? `var(--${tone})` : 'var(--text-primary)' }}
    >
      {value}
    </span>
    <span className="t-2xs font-mono text-[var(--text-faint)]">{note}</span>
  </div>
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
  /** What investigations have LEFT BEHIND: datasets Labrynn wrote or fetched,
   *  and the models it trained.
   *
   *  Distinct from the files on this machine, and the distinction is the whole
   *  point — 121 of the 125 datasets in this install were uploaded by the
   *  user. A shelf headed "what Labrynn produced" must not count those, so the
   *  server classifies each one from a recorded step or a fetch record and
   *  never from its name. */
  const [made, setMade] = useState<ResourceIndex | null>(null);
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const { fetchAllPipelinesAPI, fetchResourcesAPI } = await import('@/lib/api');
      const [ps, rs] = await Promise.all([
        fetchAllPipelinesAPI(),
        fetchResourcesAPI({ kinds: ['dataset', 'model'] }),
      ]);
      if (!cancelled) {
        setPipelines(ps);
        setMade(rs);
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

  // The credit, the spend, and the price of a token. Polled rather than read
  // once: `used` moves with every call the harness makes, and a budget panel
  // that answers for the moment the tab opened is worse than no panel.
  //
  // 20s because the backend caches the provider's balance for 60s and the
  // catalogue for six hours, so a faster poll would mostly re-render the same
  // numbers while the only field that actually moves — the token ledger — is
  // local and free to read.
  const [usage, setUsage] = useState<UsageReport | null>(null);
  const [usageError, setUsageError] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    const read = async () => {
      try {
        const { fetchUsageAPI } = await import('@/lib/api');
        const u = await fetchUsageAPI();
        if (!cancelled) {
          setUsage(u);
          setUsageError(null);
        }
      } catch (e) {
        // Keep the LAST GOOD reading on screen and say the refresh failed.
        // Blanking a panel on one dropped poll loses information the user
        // already had, to report a condition that is usually transient.
        if (!cancelled) setUsageError(e instanceof Error ? e.message : 'unreachable');
      }
    };
    void read();
    const id = setInterval(read, 20000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  // ── Derived shelves ───────────────────────────────────────────────────────
  /** Datasets Labrynn produced, newest first.
   *
   *  `produced` means a run WROTE the file, or `acquire` fetched it and
   *  recorded where from and under what licence. An upload is the one case
   *  where "where did this come from" is answered by "you put it there", and
   *  it belongs on a different shelf from this one. */
  const madeDatasets = useMemo(
    () => (made?.rows ?? []).filter((r) => r.kind === 'dataset').slice(0, 8),
    [made]
  );

  /** Models Labrynn trained. No origin question arises here: the row exists
   *  because a run trained it. */
  const madeModels = useMemo(
    () => (made?.rows ?? []).filter((r) => r.kind === 'model').slice(0, 8),
    [made]
  );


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
        <div className="home-hero-grid grid flex-1 grid-cols-1 items-stretch gap-4 xl:grid-cols-3">
          {/* ── The ask ─────────────────────────────────────────────────── */}
          {/* `lg:self-stretch` on THIS item only, not `items-stretch` on the
              grid. Stretching the grid stretched the rail too, and the rail's
              second pane became a mostly-empty box as tall as the pane above
              it. Here only the ask takes the row's full height, so the
              heading and composer sit at the vertical centre of the space the
              rail defines instead of clinging to the top with 300px of nothing
              under them — and the rail's panes still each end where their own
              content ends. */}
          <div className="flex min-w-0 flex-col justify-center self-stretch xl:col-span-2">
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
            <div className="mx-auto w-full max-w-[min(100%,52rem)]">
            {/* Heading. Display tracking is tight (-0.03em) because letters read
                too far apart as they grow. CENTRED over the composer, not on
                the shell's left edge: the explanatory paragraph that used to
                sit under it is gone, and a lone short heading hard against the
                left margin of a two-thirds-wide column reads as the top of a
                list rather than the label of the field below it. The composer
                is now the spine, and the heading and the status line both
                centre on it. The field's own text stays left — a caret that
                starts in the middle is a typing surface nobody recognises. */}
            <div className="mb-6 flex flex-col items-center text-center">
              <h1 className="hero-title t-display text-[var(--text-primary)]">
                Ask Labrynn to investigate anything.
              </h1>
            </div>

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
        <div className="flex flex-col gap-4 self-stretch xl:col-span-1">
            <section className="pane flex flex-1 flex-col">
              <header className="pane-header shrink-0">
                <span className="section-head">
                  <span className="label">Account</span>
                  <span className="qualifier">
                    {usage?.credit.source === 'provider' ? 'live from provider' : 'compute budget'}
                  </span>
                </span>
              </header>
              <div className="flex flex-col gap-3 p-3">
                {/* ── Who this is ───────────────────────────────────────── */}
                <div className="flex items-center gap-3">
                  <img
                    src={AVATAR_URL}
                    alt=""
                    width={44}
                    height={44}
                    className="size-11 shrink-0 rounded-full border border-[var(--line-faint)] bg-[var(--surface-2)]"
                    // The avatar is fetched from a third party, so it is the one
                    // element here that can fail without the backend failing.
                    // Falling back to initials keeps the card whole instead of
                    // leaving a broken-image glyph next to a live balance.
                    onError={(e) => {
                      e.currentTarget.style.display = 'none';
                      e.currentTarget.nextElementSibling?.removeAttribute('hidden');
                    }}
                  />
                  <span
                    hidden
                    aria-hidden
                    className="grid size-11 shrink-0 place-items-center rounded-full border border-[var(--line-faint)] bg-[var(--surface-2)] font-mono text-sm text-[var(--text-secondary)]"
                  >
                    OB
                  </span>
                  <div className="flex min-w-0 flex-col">
                    <span className="t-sm truncate text-[var(--text-primary)]">{ACCOUNT_NAME}</span>
                    <span className="flex items-center gap-1.5">
                      <span className="tag" style={{ color: 'var(--measured)' }}>
                        {ACCOUNT_PLAN}
                      </span>
                      <span className="t-2xs truncate font-mono text-[var(--text-faint)]">
                        {usage?.model ?? NONE}
                      </span>
                    </span>
                  </div>
                </div>

                {/* ── The three figures ─────────────────────────────────── */}
                {/* Each one names its own provenance underneath, because they
                    are three DIFFERENT kinds of number: a balance the provider
                    reports, a token count this process counted, and an
                    allowance that is arithmetic on a fetched price. Presented
                    as one row of equals, the weakest would borrow the
                    credibility of the strongest. */}
                <div className="grid grid-cols-3 gap-3 border-t border-[var(--line-faint)] pt-3">
                  <Metric
                    label="Available"
                    value={tokens(usage?.credit.remainingTokens)}
                    note={
                      usage?.credit.remainingUsd != null
                        ? `$${usage.credit.remainingUsd.toFixed(2)} left`
                        : 'credit unread'
                    }
                    tone="projected"
                  />
                  <Metric
                    label="Used"
                    value={
                      usage ? `~${tokens(usage.used.accountTokens)}` : NONE
                    }
                    note={
                      usage
                        ? usage.used.calls > 0
                          ? `${tokens(usage.used.totalTokens)} this session, ${usage.used.calls} calls`
                          : 'all time, this key'
                        : 'not read'
                    }
                    tone="measured"
                  />
                  <Metric
                    label={
                      usage?.credit.totalUsd != null
                        ? `$${usage.credit.totalUsd.toFixed(0)} buys`
                        : 'Credit buys'
                    }
                    value={tokens(usage?.credit.totalTokens)}
                    note={
                      usage?.pricing.blendedPerMillionUsd != null
                        ? `$${usage.pricing.blendedPerMillionUsd.toFixed(3)}/1M`
                        : 'unpriced'
                    }
                    tone="projected"
                  />
                </div>

                {/* The bar fills with what has been SPENT against the credit.
                    It is drawn only when both halves are known — an unfilled
                    track under an unread balance would claim a full tank. */}
                {usage?.credit.totalTokens != null && usage.credit.remainingTokens != null && (
                  <div
                    className="bar"
                    style={{
                      ['--cap' as string]: `${Math.max(
                        0.5,
                        100 * (1 - usage.credit.remainingTokens / usage.credit.totalTokens),
                      ).toFixed(2)}%`,
                    }}
                  >
                    <span className="cap" />
                  </div>
                )}

                {/* WHERE THESE CAME FROM, in one line. The blend is the joint
                    in the whole calculation: input and output tokens differ 4x
                    in price, so an allowance built on an ASSUMED mix is a
                    different claim from one built on this backend's own
                    traffic, and the line says which is on screen. */}
                <p className="t-2xs font-mono leading-relaxed text-[var(--text-faint)]">
                  {usage
                    ? [
                        usage.pricing.priced
                          ? `in $${usage.pricing.inputPerMillionUsd?.toFixed(2)}/1M · out $${usage.pricing.outputPerMillionUsd?.toFixed(2)}/1M`
                          : 'price unread',
                        `${usage.pricing.blendSource} ${Math.round(usage.pricing.inputShare * 100)}% input mix`,
                        usage.used.cacheHitRate != null
                          ? `${(usage.used.cacheHitRate * 100).toFixed(1)}% cache hit`
                          : null,
                      ]
                        .filter(Boolean)
                        .join(' · ')
                    : usageError
                      ? `budget unread — ${usageError}`
                      : 'reading the provider…'}
                </p>
                {usage && usageError && (
                  <p className="t-2xs font-mono text-[var(--projected)]">
                    last refresh failed; figures above are the previous reading
                  </p>
                )}

                {/* The sandbox ceilings, kept: they are the limits the figures
                    above are spent inside, and /health is already read for
                    them. Demoted to a footnote rather than deleted — a budget
                    with no statement of what a single step may consume is half
                    a picture. */}
                <p className="t-2xs border-t border-[var(--line-faint)] pt-2 font-mono text-[var(--text-faint)]">
                  sandbox {limits ? `${limits.maxRamMb}MB` : NONE} ·{' '}
                  {limits ? `${limits.sandboxTimeoutSec}s a step` : `${NONE} a step`} ·{' '}
                  {limits ? `${limits.maxTimeMin}m a run` : NONE}
                </p>
              </div>
            </section>
          </div>
        </div>

        {/* ── The shelves: what already exists ──────────────────────────── */}
        <div className="home-shelf-grid grid shrink-0 grid-cols-1 gap-4 xl:grid-cols-3">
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
            label="Datasets Labrynn made"
            qualifier={
              made
                ? `${made.counts.dataset ?? 0} produced`
                : 'reading'
            }
            error={made?.error}
            loading={!made}
            count={madeDatasets.length}
            emptyTitle="Nothing produced yet"
            // Not "no datasets": there are 121 in this install and the user
            // uploaded every one of them. The distinction IS the shelf, so the
            // empty state has to name it rather than read as a broken list.
            empty="Files you upload live in the workspace that reads them. This shelf is what Labrynn made itself — a table it wrote out, or a source it went and fetched. Ask it to fetch or reshape something and the result lands here."
          >
            {madeDatasets.map((d) => (
              <button
                key={`${d.projectId}-${d.ref}`}
                onClick={() => {
                  selectProject(d.projectId);
                  router.push('/analysis');
                }}
                className="row-quiet group flex w-full items-start gap-2 text-left"
              >
                <span className="min-w-0 flex-1">
                  <span className="t-sm block truncate font-mono text-[var(--text-secondary)] transition-colors group-hover:text-[var(--text-primary)]">
                    {d.name}
                  </span>
                  <span className="t-2xs mt-[0.15rem] flex flex-wrap items-baseline gap-x-2 font-mono text-[var(--text-faint)]">
                    <span className="truncate">{d.projectName || d.projectId}</span>
                    {typeof d.detail.sizeBytes === 'number' && d.detail.sizeBytes > 0 && (
                      <span>{formatBytes(d.detail.sizeBytes as number)}</span>
                    )}
                  </span>
                </span>
                {/* WHICH KIND of produced, because the two are different
                    claims. `written` means a step of a recorded run wrote this
                    file. `fetched` means Labrynn went and got it, and the
                    provenance record says from where — so it is measured
                    provenance either way, and coloured accordingly. An
                    unclassified row would say so instead of borrowing one of
                    these two words. */}
                <span
                  className={`tag mt-[0.1rem] shrink-0 ${
                    d.originKnown ? 'tag-measured' : 'tag-withheld'
                  }`}
                >
                  {d.originKnown ? d.origin : 'origin unrecorded'}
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
            label="Models Labrynn trained"
            qualifier={made ? `${made.counts.model ?? 0} kept` : 'reading'}
            href="/models"
            error={made?.error}
            loading={!made}
            count={madeModels.length}
            emptyTitle="No model kept yet"
            // "Kept" is load-bearing. The tournament trains four candidates
            // and keeps one only if it beats the baseline by more than the
            // corrected standard error, so an empty shelf can mean the runs
            // happened and nothing earned keeping — which is a result, not a
            // gap.
            empty="Attach a dataset and ask for a baseline. Labrynn trains a ladder of candidates and keeps one only if it beats the class prior by more than the error on the estimate, so a run that keeps nothing is still an answer."
          >
            {madeModels.map((m) => (
              <button
                key={`${m.projectId}-${m.ref}`}
                onClick={() => {
                  selectProject(m.projectId);
                  router.push('/analysis');
                }}
                className="row-quiet group flex w-full items-start gap-2 text-left"
              >
                <span className="min-w-0 flex-1">
                  <span className="t-sm block truncate font-mono text-[var(--text-secondary)] transition-colors group-hover:text-[var(--text-primary)]">
                    {m.name}
                  </span>
                  <span className="t-2xs mt-[0.15rem] flex flex-wrap items-baseline gap-x-2 font-mono text-[var(--text-faint)]">
                    {/* The target is what the model PREDICTS, which is the one
                        fact that makes a saved model reusable — without it the
                        row is an algorithm name. */}
                    <span className="truncate">
                      {m.detail.targetColumn ? `predicts ${m.detail.targetColumn}` : NONE}
                    </span>
                    {/* `scoreable` is the exact predicate for "can this score
                        new data": a fitted artefact was kept and the file is
                        still there. 21 live rows are false WITH a real score,
                        so it says nothing about whether a score exists — which
                        is why it is a separate word and not a dash. */}
                    {m.detail.scoreable ? <span>can score new data</span> : null}
                  </span>
                </span>
                {/* Measured, and the metric is part of the number: a score
                    without its metric is not a figure anyone can compare. A
                    candidate that was refused has no score and gets no green
                    figure — that refusal is the thing this screen exists to
                    make visible. */}
                {typeof m.detail.metricScore === 'number' ? (
                  <span
                    className="t-2xs mt-[0.1rem] shrink-0 font-mono tabular"
                    style={{ color: 'var(--measured)' }}
                    title={String(m.detail.metricName || '')}
                  >
                    {(m.detail.metricScore as number).toFixed(4)}
                  </span>
                ) : (
                  <span className="tag tag-projected mt-[0.1rem] shrink-0">not scored</span>
                )}
              </button>
            ))}
          </Shelf>
        </div>
      </div>
    </div>
  );
}
