'use client';

import React from 'react';
import Link from 'next/link';
import { AlertTriangle, Compass, Loader2 } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { ChatPanel } from '@/components/workspace/ChatPanel';
import { AgentActivity } from '@/components/workspace/AgentActivity';
import { Brief } from '@/components/workspace/Brief';
import { SourcesPanel } from '@/components/workspace/SourcesPanel';
import { SocraticFramingModal } from '@/components/socratic/SocraticFramingModal';

/**
 * The shared workspace.
 *
 *   ┌───────────────────┬───────────────────┐
 *   │                   │  Agent activity   │
 *   │   Conversation    │  (logo + build)   │
 *   │                   ├───────────────────┤
 *   │                   │  Sources          │
 *   └───────────────────┴───────────────────┘
 *
 * 50/50 vertically; the right column splits 50/50 horizontally. Each region is
 * a floating pane on a darker ground rather than a flush pane divided by a
 * rule — the gap and the cast shadow are what make the layout read as layered
 * instead of flat.
 *
 * Hierarchy: exactly one region is emphasised at a time, and it is whatever
 * the agent is doing right now. While a run is in flight the activity pane
 * lifts off the ground and carries a travelling hairline on its lip; when
 * nothing is running every pane sits at the same height, because emphasising
 * everything emphasises nothing.
 */
/** Two views of the same run: what it is DOING, and what it CONCLUDED.
 *
 * `activeCanvasTab` has existed in the store since the beginning and no
 * component read it — including the `setActiveCanvasTab('brief')` the store
 * fires when a run completes, which pointed at a tab that did not exist. This
 * is that tab. The strip is the same segmented control the Sources panel uses,
 * so the workspace has one switching gesture rather than two. */
const RIGHT_TABS = [
  { id: 'activity' as const, label: 'Activity' },
  { id: 'brief' as const, label: 'Brief' },
];

export default function WorkspacePage() {
  const {
    activeProject,
    setIsSocraticModalOpen,
    socraticFraming,
    runSocraticFraming,
    projects,
    projectsError,
    projectsLoading,
    activeCanvasTab,
    setActiveCanvasTab,
  } = useLabryn();
  const running = activeProject?.status === 'analyzing';
  const showBrief = activeCanvasTab === 'brief';
  const rightTabs = (
    <div
      className="tab-strip ml-auto grid w-fit shrink-0 grid-cols-2"
      role="tablist"
      style={
        {
          '--tab-count': RIGHT_TABS.length,
          '--tab-index': showBrief ? 1 : 0,
        } as React.CSSProperties
      }
    >
      <span className="tab-indicator" aria-hidden />
      {RIGHT_TABS.map((t) => (
        <button
          key={t.id}
          role="tab"
          aria-selected={showBrief === (t.id === 'brief')}
          data-active={showBrief === (t.id === 'brief')}
          onClick={() => setActiveCanvasTab(t.id === 'brief' ? 'brief' : 'data')}
          className="tab t-sm px-3 py-1"
        >
          {t.label}
        </button>
      ))}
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
      <div className="app-ground flex h-full w-full items-center justify-center p-6">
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
              <Link href="/" className="chip-quiet mt-3 inline-flex px-3.5 py-1.5">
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
                the switcher above.
              </p>
            </>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="app-ground flex h-full w-full flex-col overflow-hidden">
      {/* Context strip. Answers "where am I" in one line and then gets out of
          the way — the workspace name is the only thing set at full contrast. */}
      <div className="flex h-12 shrink-0 items-center gap-3 px-4">
        <span className="t-md truncate font-medium text-[var(--text-primary)]">
          {activeProject?.name || 'Workspace'}
        </span>
        {activeProject?.objective && (
          <>
            <span className="h-3 w-px shrink-0 bg-[var(--line)]" />
            <span className="t-sm hidden min-w-0 flex-1 truncate text-[var(--text-muted)] md:block">
              {activeProject.objective}
            </span>
          </>
        )}

        {/* The framing modal had no way to be opened — nothing in the app ever
            set `isSocraticModalOpen`, so a whole feature was unreachable. */}
        <button
          onClick={() => {
            setIsSocraticModalOpen(true);
            if (!socraticFraming) void runSocraticFraming();
          }}
          className="btn-ghost t-xs ml-auto flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[var(--text-muted)]"
        >
          <Compass className="h-3 w-3" />
          Frame the question
        </button>

        {/* Status. Running is a lit, breathing dot on a raised chip; idle is a
            bare word at the lowest contrast on the screen. The difference in
            weight between the two states is the point. */}
        <span
          className={`flex shrink-0 items-center gap-2 rounded-full ${
            running
              ? 'raised px-2.5 py-1 text-[var(--text-secondary)]'
              : 'px-1 text-[var(--text-faint)]'
          } t-xs`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              running ? 'animate-breathe bg-[var(--accent)]' : 'bg-[var(--text-faint)]'
            }`}
          />
          {running ? 'Investigating' : 'Idle'}
        </span>
      </div>

      {/* Floating panes */}
      <div className="flex min-h-0 flex-1 flex-col gap-3 px-3 pb-3 lg:flex-row">
        <div className="pane min-h-0 flex-1 lg:w-1/2 lg:flex-none">
          <ChatPanel />
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-3 lg:w-1/2 lg:flex-none">
          {/* The Brief is the output surface, so when it is open it takes the
              larger share of the column; Sources keeps enough height to stay
              usable. Activity is a log and does not need the extra room. */}
          <div
            className={`pane min-h-0 ${showBrief ? 'flex-[2]' : 'flex-1'} ${running ? 'pane-active pane-rail' : ''}`}
          >
            {showBrief ? <Brief tabs={rightTabs} /> : <AgentActivity tabs={rightTabs} />}
          </div>
          <div className="pane min-h-0 flex-1">
            <SourcesPanel />
          </div>
        </div>
      </div>

      <SocraticFramingModal />
    </div>
  );
}
