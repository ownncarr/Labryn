'use client';

import React, { useEffect, useRef, useState } from 'react';
import type { SystemStatus } from '@/lib/api';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  FolderGit2,
  Plus,
  Cpu,
  Clock,
  HardDrive,
  ChevronDown,
  Settings,
  Trash2,
  Pencil,
  Loader2,
  AlertTriangle,
} from 'lucide-react';

import { useLabryn } from '@/lib/store';

/** One host reading: a prose LABEL and a mono VALUE.
 *
 *  `null` means the figure could not be measured — the backend is down, or
 *  psutil could not read it. It shows an em dash rather than a zero or a
 *  comforting word: this strip exists to say what the machine is doing, and a
 *  made-up value defeats the only reason to look at it.
 *
 *  The split is the point. Mono is this product's signal that a figure was
 *  measured rather than written, and it is applied nowhere decoratively — so
 *  "Memory" is prose because it is a word, and "2.6 / 15.7 GB" is mono because
 *  a machine produced it. A reading that could not be taken shows an em dash,
 *  never a zero: the models page printing an unmeasured `0 MB` is the same
 *  mistake one screen over.
 *
 *  `fill` draws the reading as a magnitude next to the number when it has a
 *  natural ceiling. Two glyphs for one fact beats a number the reader has to
 *  relate to a maximum they were never shown.
 */
const Stat: React.FC<{
  icon: React.ReactNode;
  label: string;
  value: string | null;
  /** 0..1 of a known ceiling, when there is one. */
  fill?: number | null;
}> = ({ icon, label, value, fill }) => (
  <div className="flex items-center gap-1.5">
    {icon}
    <span className="text-[var(--text-faint)]">{label}</span>
    {typeof fill === 'number' && Number.isFinite(fill) && (
      <span className="bar w-7 shrink-0" aria-hidden>
        <span
          className="fill"
          style={{ ['--fill' as string]: `${Math.max(0, Math.min(1, fill)) * 100}%` }}
        />
      </span>
    )}
    <span
      className={`t-mono ${
        value ? 'text-[var(--text-secondary)]' : 'text-[var(--text-faint)]'
      }`}
    >
      {value ?? '—'}
    </span>
  </div>
);

export const TopBar: React.FC = () => {
  const [modeSaving, setModeSaving] = useState(false);
  const [modeError, setModeError] = useState<string | null>(null);
  const router = useRouter();
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  // Inline rename: the row becomes an input rather than opening a dialog,
  // because renaming is a correction, not a decision worth a modal.
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState('');
  const [status, setStatus] = useState<SystemStatus | null>(null);
  // A FAILED read is its own state. `catch { setStatus(null) }` blanked the
  // whole strip — including the "mock fallback armed" chip — and said nothing,
  // so the one permanent honesty signal in the product disappeared silently
  // whenever the backend was busy. Failing open on an honesty chip is worse
  // than the condition it was reporting.
  const [statusError, setStatusError] = useState<string | null>(null);
  // Measurements go stale; a configuration does not. So the host readings are
  // dropped on a failed read (they would be a made-up number) while the model
  // config is kept and shown beside an explicit "unread" chip.
  const host = statusError ? undefined : status?.host;
  useEffect(() => {
    let cancelled = false;
    const read = async () => {
      try {
        const { fetchSystemStatusAPI } = await import('@/lib/api');
        const s = await fetchSystemStatusAPI();
        if (!cancelled) {
          setStatus(s);
          setStatusError(null);
        }
      } catch (e) {
        if (!cancelled) setStatusError(e instanceof Error ? e.message : 'System status could not be read.');
      }
    };
    void read();
    const t = setInterval(read, 5000);
    return () => {
      cancelled = true;
      clearInterval(t);
    };
  }, []);
  // A popover that only closes by pressing its own trigger traps the user: they
  // click elsewhere, nothing happens, and the menu sits over the page.
  const switcherRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!projectMenuOpen) return;
    const onPointer = (e: MouseEvent) => {
      if (!switcherRef.current?.contains(e.target as Node)) setProjectMenuOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setProjectMenuOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [projectMenuOpen]);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  // Collateral in OTHER workspaces. The answer carries the id it is FOR, so an
  // answer for the workspace you were looking at a moment ago cannot be read as
  // an answer about this one — and no reset-on-open is needed to make that true.
  const [depAnswer, setDepAnswer] = useState<{
    id: string;
    dependents: { slug: string; projectId: string }[];
    warning: string | null;
  } | null>(null);
  const dependents = depAnswer?.id === confirmDeleteId ? depAnswer : undefined;
  useEffect(() => {
    if (!confirmDeleteId) return;
    let cancelled = false;
    void (async () => {
      const { fetchSignalDependentsAPI } = await import('@/lib/api');
      const r = await fetchSignalDependentsAPI(confirmDeleteId);
      if (!cancelled) setDepAnswer({ id: confirmDeleteId, ...r });
    })();
    return () => {
      cancelled = true;
    };
  }, [confirmDeleteId]);
  const {
    projects,
    activeProjectId,
    activeProject,
    selectProject,
    deleteProject,
    renameProject,
    setMode,
    projectsError,
    projectsLoading,
  } = useLabryn();
  // The home screen ALWAYS starts a new workspace — it never continues the one
  // you last had open. Showing a selected workspace there said the opposite,
  // and the highlighted row in the switcher implied your next question would
  // land in it.
  const onHome = usePathname() === '/';

  const pendingDelete = projects.find((p) => p.id === confirmDeleteId) || null;

  const confirmDelete = async () => {
    if (!confirmDeleteId) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteProject(confirmDeleteId);
      setConfirmDeleteId(null);
      setProjectMenuOpen(false);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : 'Could not delete the workspace.');
    } finally {
      setDeleting(false);
    }
  };

  return (
    <header className="pane-header z-30 shrink-0 select-none">
      <div className="flex items-center justify-between">
        {/* Left: identity, then the workspace you are in. */}
        <div className="flex items-center gap-3">
          <Link
            href="/"
            title="Labrynn"
            className="flex items-center gap-2 transition-opacity hover:opacity-80"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/logo.png" alt="Labrynn" className="h-5 w-auto shrink-0 drop-shadow-sm" />
            {/* Letterspaced caps. At this size a wordmark set as ordinary
                title case reads as a heading that happens to be there; opened
                up, it reads as a mark. The tracking is positive because caps
                have no descenders to separate them and set tight they close
                into a block. */}
            <span className="t-sm font-semibold uppercase tracking-[0.16em] text-[var(--text-primary)]">
              Labrynn
            </span>
          </Link>

          <div className="h-4 w-px bg-[var(--line)]" />

          {/* Workspace switcher */}
          <div ref={switcherRef} className="relative flex items-center gap-1">
            <button
              onClick={() => setProjectMenuOpen(!projectMenuOpen)}
              aria-expanded={projectMenuOpen}
              className="raised t-sm flex items-center gap-2 rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)]"
            >
              <FolderGit2 className="h-3.5 w-3.5" />
              <span className="max-w-[170px] truncate font-medium">
                {onHome ? 'New workspace' : activeProject?.name || 'Select workspace'}
              </span>
              <ChevronDown
                className="h-3 w-3 transition-transform duration-200"
                style={{ transform: projectMenuOpen ? 'rotate(180deg)' : 'none' }}
              />
            </button>

            <Link
              href="/settings"
              title="Settings"
              className="raised flex items-center justify-center rounded-[var(--radius)] p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <Settings className="h-3.5 w-3.5" />
            </Link>

            {/* The popover is real floating chrome — it sits above content, so
                it is the one place a translucent material earns its cost. It
                scales out of its trigger's top-left corner, so the thing you
                pressed is visibly where it came from. */}
            {projectMenuOpen && (
              <div
                className="material-popover animate-material-in absolute left-0 top-9 z-50 w-64 py-1"
                style={{ ['--origin' as string]: 'top left' }}
              >
                <div className="t-eyebrow on-material px-2 py-1">Research workspaces</div>
                {/* An empty switcher used to mean two things at once: you have
                    none, and we could not ask. The second is the one that has
                    stranded a user with fifty saved workspaces. */}
                {projects.length === 0 && (
                  <p
                    className="t-sm on-material px-2 pb-2"
                    style={{ color: projectsError ? 'var(--caution)' : 'var(--text-muted)' }}
                  >
                    {projectsLoading
                      ? 'Reading your workspaces…'
                      : projectsError
                        ? 'Could not read your workspaces — this list is unread, not empty.'
                        : 'No workspaces yet.'}
                  </p>
                )}
                <div className="max-h-48 overflow-y-auto">
                  {projects.map((p) => (
                    <div
                      key={p.id}
                      className={`group flex items-center transition-colors ${
                        !onHome && p.id === activeProjectId
                          ? 'bg-[rgba(255,255,255,0.06)] text-[var(--text-primary)]'
                          : 'text-[var(--text-secondary)] hover:bg-[rgba(255,255,255,0.045)]'
                      }`}
                    >
                      {renamingId === p.id ? (
                        <input
                          autoFocus
                          value={renameDraft}
                          onChange={(e) => setRenameDraft(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') {
                              void renameProject(p.id, renameDraft).finally(() =>
                                setRenamingId(null)
                              );
                            }
                            if (e.key === 'Escape') setRenamingId(null);
                          }}
                          // Committing on blur too, so clicking away saves rather
                          // than silently discarding what was typed.
                          onBlur={() => {
                            void renameProject(p.id, renameDraft).finally(() =>
                              setRenamingId(null)
                            );
                          }}
                          className="t-sm min-w-0 flex-1 rounded-[var(--radius-sm)] bg-[rgba(255,255,255,0.06)] px-2 py-1 text-[var(--text-primary)] outline-none ring-1 ring-[var(--line-strong)]"
                        />
                      ) : (
                        <button
                          onClick={() => {
                            selectProject(p.id);
                            setProjectMenuOpen(false);
                            router.push('/analysis');
                          }}
                          className="t-sm on-material flex min-w-0 flex-1 items-center justify-between px-2 py-2 text-left"
                        >
                          <span className="truncate">{p.name}</span>
                          {!onHome && p.id === activeProjectId && (
                            <span className="ml-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--accent)]" />
                          )}
                        </button>
                      )}
                      <button
                        onClick={() => {
                          setRenamingId(p.id);
                          setRenameDraft(p.name);
                        }}
                        title={`Rename "${p.name}"`}
                        aria-label={`Rename workspace ${p.name}`}
                        className="shrink-0 rounded-[var(--radius-sm)] p-1 text-[var(--text-muted)] opacity-0 transition-all duration-200 hover:bg-[rgba(255,255,255,0.07)] hover:text-[var(--text-primary)] focus:opacity-100 group-hover:opacity-100"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => setConfirmDeleteId(p.id)}
                        title={`Delete "${p.name}"`}
                        aria-label={`Delete workspace ${p.name}`}
                        className="mr-1 shrink-0 rounded-[var(--radius-sm)] p-1 text-[var(--text-muted)] opacity-0 transition-all duration-200 hover:bg-[var(--danger-dim)] hover:text-[var(--danger)] focus:opacity-100 group-hover:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
                <div className="mt-1 border-t border-[var(--line-faint)] px-1 pt-1">
                  <Link
                    href="/"
                    onClick={() => setProjectMenuOpen(false)}
                    className="t-sm on-material flex w-full items-center gap-2 rounded-[var(--radius-sm)] px-2 py-1 text-left text-[var(--text-primary)] transition-colors hover:bg-[rgba(255,255,255,0.05)]"
                  >
                    <Plus className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
                    <span>New workspace</span>
                  </Link>
                  <Link
                    href="/projects"
                    onClick={() => setProjectMenuOpen(false)}
                    className="t-sm on-material flex w-full items-center gap-2 rounded-[var(--radius-sm)] px-2 py-1 text-left text-[var(--text-secondary)] transition-colors hover:bg-[rgba(255,255,255,0.05)] hover:text-[var(--text-primary)]"
                  >
                    <FolderGit2 className="h-3.5 w-3.5" />
                    <span>View all workspaces</span>
                  </Link>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right: sandbox HUD. Reference information, not a control — so it is
            set at the lowest contrast on the bar and is not a pressable-looking
            raised object. Labels recede, values read. */}
        <div className="t-mono flex items-center gap-3 px-1 text-[var(--text-faint)]">
          {/* Honesty about the model, permanently on screen — keyed to the
              LAST TURN, which is the only one of these three facts that
              describes the answers actually on screen.

              Two earlier spellings were both wrong. `mockFallback` is a POLICY
              ("we WOULD fall back"), so the chip warned continuously while
              Gemini answered every turn. `isMock` is a CONSTRUCTION event, and
              `ChatGoogleGenerativeAI(...)` constructs perfectly well with a
              revoked key — the 401 only arrives at invoke — so a product
              serving heuristic answers on a dead key showed a green dot and no
              chip at all. It was sticky too: one mock resolution pinned the
              warning forever, and one later success cleared it while
              mock-authored replies were still on screen.

              `lastTurn.answered` is recorded in llm.client.complete, the single
              entry point, so it covers every path out — auth, capability,
              transport, no-model. `null` means no turn has run yet: a third
              state, and warning on it would be a false alarm in a new spelling.

              The mock's own text never reaches a user (llm/client.py discards
              it), so this must not say "canned text" — the honest statement is
              that no model answered. */}
          {statusError && (
            <>
              <span
                className="t-2xs flex items-center gap-1 rounded-full px-2 py-1"
                style={{ color: 'var(--caution)', background: 'var(--caution-dim)' }}
                title={statusError}
              >
                <AlertTriangle className="h-3 w-3" />
                status unread
              </span>
              <div className="h-3 w-px bg-[var(--line-faint)]" />
            </>
          )}
          {status?.model && (!status.model.configured || status.model.lastTurn?.answered === false) && (
            <>
              <span
                className="t-2xs flex items-center gap-1 rounded-full px-2 py-1"
                style={{ color: 'var(--caution)', background: 'var(--caution-dim)' }}
                title={
                  !status.model.configured
                    ? status.model.reason || 'No provider key is set.'
                    : status.model.lastTurn?.reason ||
                      'The last turn was not answered by a model. The reply came from the ' +
                        'harness fallback, which reports what it measured and does not reason.'
                }
              >
                <AlertTriangle className="h-3 w-3" />
                {!status.model.configured ? 'no model configured' : 'last answer had no model'}
              </span>
              <div className="h-3 w-px bg-[var(--line-faint)]" />
            </>
          )}
          {/* ── Mode ───────────────────────────────────────────────────────
              Build: talk to the agent, and it edits the datasets, models and
              pipelines this workspace holds. Execute: run, test and schedule
              what it has already made, with the agent absent.

              A `<select>`, not a toggle. A toggle has to be labelled with one
              of its two states and the reader has to work out which one is
              current; both words are visible here, and the one in the box is
              the one in force.

              The switch is a server write. It is not optimistic before the
              server agrees, because the mode is a PERMISSION — a UI showing
              "execute" while the server still admits the agent is exactly the
              disagreement this feature exists to remove. */}
          {activeProject && (
            <>
              <label className="flex items-center gap-2">
                <span className="t-sm text-[var(--text-muted)]">Mode</span>
                <select
                  aria-label="Workspace mode"
                  value={activeProject.mode ?? 'build'}
                  disabled={modeSaving}
                  onChange={(e) => {
                    const next = e.target.value as 'build' | 'execute';
                    setModeError(null);
                    setModeSaving(true);
                    void setMode(activeProject.id, next)
                      .catch((err: unknown) =>
                        setModeError(
                          err instanceof Error ? err.message : 'The mode could not be changed'
                        )
                      )
                      .finally(() => setModeSaving(false));
                  }}
                  className="inset-well t-sm px-2 py-1 text-[var(--text-secondary)]"
                >
                  <option value="build">build</option>
                  <option value="execute">execute</option>
                </select>
              </label>
              {/* Beside the switch, because the bench is what execute mode is
                  FOR. Not on the home screen: that screen is not scoped to a
                  workspace and the bench is. */}
              <Link
                href="/bench"
                className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1"
                title="Run and test what this workspace has produced"
              >
                Bench
              </Link>
              {/* The node designer, in BOTH modes. It writes the same draft
                  `pipeline_design.apply` writes, through `app/api/graph.py`,
                  and no route it uses consults a model — so it is the one
                  construction surface execute mode does not have to take
                  away. */}
              <Link
                href="/design"
                className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1"
                title="Edit this workspace's pipeline node by node"
              >
                Design
              </Link>
              {/* The reproduction ledger. Beside Bench and Design because it is
                  the same kind of thing — a workspace-scoped surface — and in
                  BOTH modes, because it only reads: every verdict on it was
                  decided during the run and nothing there can issue one. */}
              <Link
                href="/reproduction"
                className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1"
                title="What became of every figure the paper claimed"
              >
                Paper
              </Link>
              {/* The run inspector. In BOTH modes and beside the other
                  workspace-scoped surfaces, because it only reads: every fact
                  on it was written during a run and nothing there can change
                  one. It is the first screen that can open a run OTHER than
                  the latest — `/workflows/{id}/state` serves exactly one per
                  workspace and every earlier run had no doorway at all. */}
              <Link
                href="/inspect"
                className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1"
                title="Open any past run: graph, artifacts, evidence, obligations, failures"
              >
                Inspect
              </Link>
              {/* Signals are NOT workspace-scoped — staleness crosses
                  workspaces — so this sits beside the others but leads to a
                  global directory. It is here rather than only on the home
                  screen because "is what I am about to act on still good?" is
                  asked mid-work, not on the way in. */}
              <Link
                href="/signals"
                className="btn-ghost t-sm rounded-[var(--radius)] px-2 py-1"
                title="Figures Labrynn keeps current, and which need attention"
              >
                Signals
              </Link>
              {/* A failed switch is stated. Silently reverting the box would
                  leave the user believing the agent is off. */}
              {modeError && (
                <span className="tag tag-withheld" title={modeError}>
                  mode unchanged
                </span>
              )}
              <div className="h-3 w-px bg-[var(--line-faint)]" />
            </>
          )}

          <Stat
            icon={<HardDrive className="h-3.5 w-3.5" />}
            label="Memory"
            value={
              host?.availableRamMb != null && host?.totalRamMb != null
                ? `${(host.availableRamMb / 1024).toFixed(1)} / ${(host.totalRamMb / 1024).toFixed(1)} GB`
                : null
            }
            /* USED over total, not free over total. The bar is a magnitude and
               a magnitude has to grow as the thing it measures grows — a bar
               that shrinks while memory fills reads backwards at a glance,
               which is worse than no bar. The NUMBER stays available/total
               because that is the figure a person acts on. */
            fill={
              host?.availableRamMb != null && host?.totalRamMb
                ? (host.totalRamMb - host.availableRamMb) / host.totalRamMb
                : null
            }
          />
          <div className="h-3 w-px bg-[var(--line-faint)]" />
          <Stat
            icon={<Cpu className="h-3.5 w-3.5" />}
            label="CPU"
            value={
              host?.cpuCount != null
                ? `${host.cpuCount} cores${host.cpuPercent != null ? ` · ${Math.round(host.cpuPercent)}%` : ''}`
                : null
            }
          />
          <div className="h-3 w-px bg-[var(--line-faint)]" />
          <Stat
            icon={<Clock className="h-3.5 w-3.5" />}
            label="Sandbox"
            value={
              status?.limits
                ? `${(status.limits.maxRamMb / 1024).toFixed(0)} GB · ${status.limits.sandboxTimeoutSec}s cap`
                : null
            }
          />
        </div>
      </div>

      {/* Delete confirmation. Deleting a workspace removes its persisted runs,
          steps and findings, so it asks first rather than acting on one click.
          A blocking, irreversible task, so it dims and blurs everything behind
          it — the page is pushed back rather than merely darkened. */}
      {pendingDelete && (
        <div
          className="scrim animate-scrim-in fixed inset-0 z-50 flex items-center justify-center p-3"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-workspace-title"
          onClick={() => !deleting && setConfirmDeleteId(null)}
        >
          <div
            className="material-popover animate-sheet-in w-full max-w-sm p-4"
            onClick={(e) => e.stopPropagation()}
          >
            <h2 id="delete-workspace-title" className="t-lg on-material text-[var(--text-primary)]">
              Delete workspace
            </h2>
            <p className="t-md on-material mt-2 text-pretty text-[var(--text-secondary)]">
              <span className="text-[var(--text-primary)]">{pendingDelete.name}</span> and everything
              recorded in it — runs, steps, findings and hypotheses — will be permanently removed.
              Files already downloaded are unaffected.
            </p>

            {/* What this delete costs SOMEONE ELSE'S workspace. Deletion still
                proceeds — the rule is absolute — but not silently. Three
                distinct answers, never collapsed into one: still asking,
                nothing depends on it, and we could not find out. */}
            {dependents === undefined ? (
              <p className="t-xs on-material mt-2 flex items-center gap-1 text-[var(--text-muted)]">
                <Loader2 className="h-3 w-3 animate-spin" />
                Checking what else reads this workspace…
              </p>
            ) : dependents.warning === null ? (
              <p className="notice-warn animate-fade-in t-sm mt-2 px-2 py-2">
                I could not check whether other workspaces read this one&apos;s signals. That is
                unknown, not none.
              </p>
            ) : dependents.dependents.length > 0 ? (
              <p className="notice-warn animate-fade-in t-sm mt-2 px-2 py-2">
                {dependents.warning}{' '}
                <span className="font-mono">
                  {dependents.dependents.map((d) => d.slug).join(' · ')}
                </span>
              </p>
            ) : (
              <p className="t-xs on-material mt-2 text-[var(--text-muted)]">
                No signal in another workspace reads this one.
              </p>
            )}

            {deleteError && (
              <p className="notice-warn animate-fade-in t-sm mt-2 px-2 py-2">{deleteError}</p>
            )}

            <div className="mt-4 flex justify-end gap-2">
              <button
                onClick={() => setConfirmDeleteId(null)}
                disabled={deleting}
                className="raised t-sm rounded-[var(--radius)] px-2 py-1 text-[var(--text-secondary)] disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={() => void confirmDelete()}
                disabled={deleting}
                className="btn-danger t-sm flex items-center gap-1 px-2 py-1 disabled:opacity-50"
              >
                {deleting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Delete
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
};
