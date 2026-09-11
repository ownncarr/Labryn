'use client';

import React from 'react';
import Link from 'next/link';
import { AlertTriangle, Compass, FileCode2, Loader2, Plus } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { ChatPanel } from '@/components/workspace/ChatPanel';
import { AgentActivity } from '@/components/workspace/AgentActivity';
import { Brief } from '@/components/workspace/Brief';
import { SourcesPanel } from '@/components/workspace/SourcesPanel';
import { KnowledgePanel } from '@/components/workspace/KnowledgePanel';
import type { Project } from '@/types/labryn';

/**
 * The investigation screen.
 *
 *   ┌──────────────┬────────────────────────┬─────────────────┐
 *   │              │                        │ Activity/Brief/ │
 *   │ Investigat-  │      the transcript    │ Code            │
 *   │ ions         │                        ├─────────────────┤
 *   │              │                        │ Source          │
 *   │ + new        │                        │                 │
 *   └──────────────┴────────────────────────┴─────────────────┘
 *
 * Three rails, in the reference's proportions: the list of investigations is
 * narrow because it is navigation, the transcript takes the majority because it
 * is the work, and the right rail is wide enough for a column table without
 * competing with the middle.
 *
 * Each region is a floating pane on a darker ground rather than a flush panel
 * divided by a rule — the gap and the cast shadow are what make the layout read
 * as layered instead of flat.
 *
 * Hierarchy: exactly one region is emphasised at a time, and it is whatever the
 * agent is doing right now. While a run is in flight the activity pane lifts
 * off the ground and carries a travelling hairline on its lip; when nothing is
 * running every pane sits at the same height, because emphasising everything
 * emphasises nothing.
 */
/** Four views of one workspace: what the run is DOING, what it CONCLUDED, the
 * code — which the harness redacts server-side, so that tab says so rather
 * than pretending the panel is empty — and what Labrynn has READ from the
 * world, which until now no screen in the product could show at all.
 *
 * `activeCanvasTab` has existed in the store since the beginning and no
 * component read it — including the `setActiveCanvasTab('brief')` the store
 * fires when a run completes, which pointed at a tab that did not exist. */
const RIGHT_TABS = [
  { id: 'activity' as const, label: 'Activity' },
  { id: 'brief' as const, label: 'Brief' },
  { id: 'code' as const, label: 'Code' },
  { id: 'knowledge' as const, label: 'Knowledge' },
] as const;

/** "today 15:31" / "yesterday 11:02" / "8 Sep" — the reference's own three
 *  forms. Reads the row's real `createdAt` and nothing else; an unparseable
 *  timestamp renders as nothing rather than as a guess. */
function whenLabel(iso: string): string {
  const t = new Date(iso.includes('T') ? iso : iso.replace(' ', 'T'));
  if (Number.isNaN(t.getTime())) return '';
  const hhmm = `${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}`;
  const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((day(new Date()) - day(t)) / 86_400_000);
  if (days === 0) return `today ${hhmm}`;
  if (days === 1) return `yesterday ${hhmm}`;
  return t.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}

const InvestigationRow: React.FC<{ project: Project; active: boolean; onSelect: () => void }> = ({
  project,
  active,
  onSelect,
}) => {
  const running = project.status === 'analyzing';
  const steps = project.steps?.length ?? 0;
  return (
    <li>
      <button
        onClick={onSelect}
        aria-current={active ? 'true' : undefined}
        className="row-quiet block w-full text-left"
        style={
          active
            ? {
                background: 'var(--surface-2)',
                borderLeft: '2px solid var(--projected)',
                borderRadius: '0 var(--radius) var(--radius) 0',
              }
            : undefined
        }
      >
        <span className="t-sm line-clamp-2 block text-[var(--text-secondary)]">
          {project.objective?.trim() || project.name}
        </span>
        <span className="mt-1 flex items-baseline gap-2">
          <span className="t-mono truncate text-[var(--text-faint)]">
            {whenLabel(project.createdAt)}
          </span>
          {running ? (
            <span className="t-mono ml-auto shrink-0" style={{ color: 'var(--projected)' }}>
              running
            </span>
          ) : (
            steps > 0 && (
              <span className="t-mono ml-auto shrink-0 text-[var(--text-faint)]">
                {steps} step{steps === 1 ? '' : 's'}
              </span>
            )
          )}
        </span>
      </button>
    </li>
  );
};

export default function WorkspacePage() {
  const {
    activeProject,
    projects,
    projectsError,
    projectsLoading,
    activeCanvasTab,
    setActiveCanvasTab,
    selectProject,
  } = useLabryn();
  const running = activeProject?.status === 'analyzing';
  // The store still writes 'data' on a workspace switch and 'brief' when a run
  // completes, and both are legitimate senders. Anything that is not brief or
  // code is the Activity tab.
  const tab = RIGHT_TABS.some((t) => t.id === activeCanvasTab && t.id !== 'activity')
    ? (activeCanvasTab as (typeof RIGHT_TABS)[number]['id'])
    : 'activity';
  const tabIndex = RIGHT_TABS.findIndex((t) => t.id === tab);
  const rightTabs = (
    <div
      className="tab-strip ml-auto grid w-fit shrink-0"
      role="tablist"
      style={
        {
          // Derived, not `grid-cols-N`. The column count and `--tab-count`
          // were the same number written twice, one line apart.
          gridTemplateColumns: `repeat(${RIGHT_TABS.length}, minmax(0, 1fr))`,
          '--tab-count': RIGHT_TABS.length,
          '--tab-index': tabIndex,
        } as React.CSSProperties
      }
    >
      <span className="tab-indicator" aria-hidden />
      {RIGHT_TABS.map((t, i) => (
        <button
          key={t.id}
          role="tab"
          aria-selected={i === tabIndex}
          data-active={i === tabIndex}
          onClick={() => setActiveCanvasTab(t.id)}
          className="tab t-sm px-2 py-1"
        >
          {t.label}
        </button>
      ))}
    </div>
  );

  // The list rail is navigation, and it is present whether or not a workspace
  // is open — which is the difference between "you have nothing" and "nothing
  // is open".
  const rail = (
    <div className="pane hidden min-h-0 w-[17rem] shrink-0 flex-col lg:flex">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <span className="t-md font-medium text-[var(--text-primary)]">Investigations</span>
        {projects.length > 0 && (
          <span className="t-mono ml-auto text-[var(--text-faint)]">{projects.length}</span>
        )}
        {projectsLoading && (
          <Loader2 className="ml-auto h-3 w-3 animate-spin text-[var(--text-faint)]" />
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {projectsError ? (
          <p className="t-sm px-1" style={{ color: 'var(--caution)' }}>
            {projectsError} This list is unread, not empty — it retries whenever this tab
            regains focus.
          </p>
        ) : projects.length === 0 ? (
          <p className="t-sm px-1 text-[var(--text-muted)]">
            {projectsLoading ? 'Reading the list…' : 'No investigations yet.'}
          </p>
        ) : (
          <ol className="space-y-1">
            {projects.map((p) => (
              <InvestigationRow
                key={p.id}
                project={p}
                active={p.id === activeProject?.id}
                onSelect={() => selectProject(p.id)}
              />
            ))}
          </ol>
        )}
      </div>
      {/* Pinned: the one action this rail exists to offer. A question is what
          creates an investigation, so it goes where questions are asked rather
          than minting an empty workspace here. */}
      <div className="shrink-0 border-t border-[var(--line-faint)] p-2">
        <Link
          href="/"
          className="raised t-sm flex w-full items-center justify-center gap-2 rounded-[var(--radius)] px-3 py-2 text-[var(--text-secondary)]"
        >
          <Plus className="h-3.5 w-3.5" />
          New investigation
        </Link>
      </div>
    </div>
  );

  // No open workspace is THREE different facts, and this screen used to render
  // the same thing for all of them: a pristine three-pane workspace inviting
  // the user to "ask a question to begin". With fifty workspaces on disk and a
  // 500 on `GET /api/projects`, that is the product telling a returning user
  // they are a new one. Nothing here is a spinner-only state either — a reader
  // must always be able to tell which of the three they are looking at.
  if (!activeProject) {
    return (
      <div className="app-ground flex h-full w-full gap-2 overflow-hidden p-3">
        {rail}
        <div className="pane flex min-h-0 flex-1 items-center justify-center">
          <div className="empty-state max-w-[46ch]">
            {projectsLoading ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
                <span className="empty-state-title">Opening your workspace…</span>
                <p className="empty-state-body">Reading the workspace list from the harness.</p>
              </>
            ) : projectsError ? (
              <>
                <span className="empty-state-glyph">
                  <AlertTriangle className="h-5 w-5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">Could not open your workspace</span>
                <p className="empty-state-body">
                  {projectsError} This list is unread, not empty — nothing has been lost. It
                  retries whenever this tab regains focus.
                </p>
              </>
            ) : projects.length === 0 ? (
              <>
                <span className="empty-state-glyph">
                  <Compass className="h-5 w-5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">No workspaces yet</span>
                <p className="empty-state-body">
                  Ask a question on the home screen and Labrynn creates one for you.
                </p>
                <Link href="/" className="chip-quiet mt-2 inline-flex px-3 py-1">
                  <span className="t-sm">Start a question</span>
                </Link>
              </>
            ) : (
              <>
                <span className="empty-state-glyph">
                  <Compass className="h-5 w-5" strokeWidth={1.5} />
                </span>
                <span className="empty-state-title">No workspace open</span>
                <p className="empty-state-body">
                  The workspace you were last in is not in the list any more. Pick one from
                  the rail on the left.
                </p>
              </>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="app-ground flex h-full w-full flex-col gap-2 overflow-hidden p-3 lg:flex-row">
      {rail}

      <div className="pane min-h-0 flex-1">
        <ChatPanel />
      </div>

      <div className="flex min-h-0 flex-1 flex-col gap-2 lg:w-[25rem] lg:flex-none">
        <div
          className={`pane min-h-0 flex-[3] ${running ? 'pane-active pane-rail' : ''}`}
        >
          {tab === 'brief' ? (
            <Brief tabs={rightTabs} />
          ) : tab === 'code' ? (
            <CodePane tabs={rightTabs} />
          ) : tab === 'knowledge' ? (
            <KnowledgePanel tabs={rightTabs} />
          ) : (
            <AgentActivity tabs={rightTabs} />
          )}
        </div>
        <div className="pane min-h-0 flex-[2]">
          <SourcesPanel />
        </div>
      </div>
    </div>
  );
}

/**
 * The Code tab.
 *
 * The reference shows one, and the harness has no code to put in it: the
 * generated analysis script is pipeline internals and is redacted server-side,
 * so it is on no response this client can read (`InvestigationStep.codeSnippet`
 * is typed `never` for exactly that reason). A tab that renders an empty frame
 * would read as "nothing ran"; this one says which of the two it is.
 */
const CodePane: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => (
  <div className="flex h-full min-h-0 flex-col">
    <div className="pane-header flex shrink-0 items-center gap-2">
      <span className="t-sm font-medium text-[var(--text-secondary)]">Code</span>
      {tabs}
    </div>
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="empty-state">
        <span className="empty-state-glyph">
          <FileCode2 className="h-5 w-5" strokeWidth={1.5} />
        </span>
        <span className="empty-state-title">The code is not sent to the browser</span>
        <p className="empty-state-body">
          Analysis scripts run inside the sandbox and are redacted server-side, so this
          client never receives one. What each script produced is under Activity, verbatim.
        </p>
      </div>
    </div>
  </div>
);
