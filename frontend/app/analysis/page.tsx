'use client';

import React from 'react';
import Link from 'next/link';
import { AlertTriangle, Compass, FileText, Loader2, MessageSquare, Plus, ScrollText, X } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { ChatPanel } from '@/components/workspace/ChatPanel';
import { FileViewer } from '@/components/workspace/FileViewer';
import { AgentActivity } from '@/components/workspace/AgentActivity';
import { Brief } from '@/components/workspace/Brief';
import { SourcesPanel } from '@/components/workspace/SourcesPanel';
import { KnowledgePanel } from '@/components/workspace/KnowledgePanel';
import { WorkspaceFiles } from '@/components/workspace/WorkspaceFiles';
import { RunReport } from '@/components/workspace/RunReport';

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
/* A FIFTH TAB WAS TRIED HERE AND TAKEN BACK OUT. The reproduction protocol
 * went in as `Paper` and the strip overflowed its 25rem rail: `Knowledge`
 * disappeared entirely, `Code` was clipped mid-word, and the claim column was
 * crushed until "Adelie sample size" rendered as "A". A reproduction is a
 * document-scale artifact — nine claims, each with the paper's own method — and
 * it lives at `/reproduction` where it has the width to be read. */
/* THE CODE TAB IS GONE. It could never show anything: generated analysis code
 * is pipeline internals, redacted server-side, and `InvestigationStep.codeSnippet`
 * is typed `never` for exactly that reason — so the tab existed to render a
 * permanent empty state explaining its own emptiness. Three tabs that all have
 * something to show beat four where one is an apology.
 *
 * The boundary it described has not moved: scripts run inside Labrynn and are
 * not sent to this client. That is stated where it belongs — in the product's
 * own account of itself — rather than occupying a tab. */
const RIGHT_TABS = [
  { id: 'activity' as const, label: 'Activity' },
  { id: 'brief' as const, label: 'Brief' },
  { id: 'knowledge' as const, label: 'Knowledge' },
] as const;

/** "today 15:31" / "yesterday 11:02" / "8 Sep" — the reference's own three
 *  forms. Reads the row's real `createdAt` and nothing else; an unparseable
 *  timestamp renders as nothing rather than as a guess. */

export default function WorkspacePage() {
  const {
    activeProject,
    projects,
    projectsError,
    projectsLoading,
    activeCanvasTab,
    setActiveCanvasTab,
    openFiles,
    activeFile,
    openFile,
    closeFile,
    showTranscript,
    reportOpen,
    openReport,
    runState,
  } = useLabryn();
  const current = openFiles.find((f) => f.path === activeFile) ?? null;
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
      className="tab-strip grid w-fit shrink-0"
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

  // The rail is the OPEN WORKSPACE, as files.
  //
  // It used to be a second list of investigations, duplicating the workspace
  // switcher in the top bar: two places to choose a project, neither of which
  // told you what was in one. Switching lives in the navbar now and this shows
  // what the selected workspace CONTAINS — which is the thing that was missing,
  // and the thing a user cannot otherwise see.
  const rail = (
    <div className="pane hidden min-h-0 w-[17rem] shrink-0 flex-col lg:flex">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <span className="t-md truncate font-medium text-[var(--text-primary)]">
          {activeProject?.name || 'Workspace'}
        </span>
        {projectsLoading && (
          <Loader2 className="ml-auto h-3 w-3 shrink-0 animate-spin text-[var(--text-faint)]" />
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {projectsError ? (
          <p className="t-sm px-1" style={{ color: 'var(--caution)' }}>
            {projectsError} This is unread, not empty — it retries whenever this tab
            regains focus.
          </p>
        ) : activeProject ? (
          <WorkspaceFiles
            projectId={activeProject.id}
            // Refetched while a run is in flight, so files appear as the
            // investigation writes them — which is the point of showing them.
            revision={activeProject.steps?.length ?? 0}
          />
        ) : (
          <p className="t-sm px-1 text-[var(--text-muted)]">
            {projectsLoading
              ? 'Reading the list…'
              : projects.length > 0
                ? 'Choose a workspace from the switcher above to see its files.'
                : 'No investigations yet.'}
          </p>
        )}
      </div>

      {/* THE CONTEXT BREAKDOWN USED TO LIVE HERE AND NO LONGER DOES.
          It rendered under the file list the moment a run made its first model
          call — twelve labelled rows of token accounting — and on a rail this
          narrow it pushed the files out of view. So opening a workspace showed
          you its files, and asking a question replaced them with a budget
          report you had not asked for.

          The rail answers one question: what is in this workspace. Where the
          window went is a real question and a different one, and it belongs
          somewhere it is not competing with the files for the same column.
          `ContextPanel` is unchanged and still exported for that. */}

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

      {/* THE EDITOR AREA, in the VS Code sense: the transcript is the first tab
          and files opened from the rail join it. The transcript cannot be
          closed, so it is a mode rather than a member of the list — the work
          always has somewhere to be. */}
      <div className="pane flex min-h-0 flex-1 flex-col">
        {/* ALWAYS SHOWN NOW. The strip used to appear only once a file was
            opened; the Report is a permanent second view of the workspace —
            the run's deliverable as a document — so the strip is always there
            and Chat | Report are its fixed members. Files join on the right. */}
        <div className="file-tabs">
          <button
            type="button"
            onClick={showTranscript}
            data-active={activeFile === null && !reportOpen}
            className="file-tab"
            title="The conversation"
          >
            <MessageSquare className="h-3 w-3 shrink-0" strokeWidth={1.5} />
            <span className="truncate">Chat</span>
          </button>
          <button
            type="button"
            onClick={openReport}
            data-active={reportOpen}
            className="file-tab"
            title="The latest run: answer, what was established, what remains open, why it stopped, next action"
          >
            <ScrollText className="h-3 w-3 shrink-0" strokeWidth={1.5} />
            <span className="truncate">Report</span>
            {runState?.runStatus && !reportOpen && (
              <span
                className="state-dot"
                style={{
                  background:
                    runState.runStatus === 'complete' ? 'var(--measured)' : 'var(--caution)',
                }}
                aria-hidden
              />
            )}
          </button>
            {openFiles.map((f) => (
              <span
                key={f.path}
                data-active={activeFile === f.path}
                className="file-tab"
              >
                <button
                  type="button"
                  onClick={() => openFile(f)}
                  className="flex min-w-0 items-center gap-1.5"
                  title={f.path}
                >
                  <FileText className="h-3 w-3 shrink-0" strokeWidth={1.5} />
                  <span className="truncate">{f.name}</span>
                </button>
                <button
                  type="button"
                  onClick={() => closeFile(f.path)}
                  className="file-tab-close"
                  aria-label={`Close ${f.name}`}
                >
                  <X className="h-3 w-3" strokeWidth={2} />
                </button>
              </span>
            ))}
        </div>

        {/* THE TRANSCRIPT IS NEVER UNMOUNTED, only hidden. It holds the
            composer's draft, the scroll position and a live SSE subscription;
            swapping it out to show a file would throw all three away and put
            the user back at the bottom of an empty box when they closed the
            tab. */}
        <div className={`min-h-0 flex-1 ${activeFile || reportOpen ? 'hidden' : 'flex flex-col'}`}>
          <ChatPanel />
        </div>
        {reportOpen && !activeFile && <RunReport />}
        {activeFile && current && (
          // KEYED BY PATH. Switching tabs then gives a fresh viewer rather
          // than one component re-reading into state the last file left
          // behind — which is how a reader briefly sees the previous file's
          // text under the new file's name.
          <FileViewer key={current.path} projectId={activeProject.id} file={current} />
        )}
      </div>

      {/* 25rem -> 21rem. The transcript is the work and the rails are context,
          so the width goes to the middle: this is ~64px each of extra measure
          for both the question and the answer, which is what stopped them
          wrapping early. */}
      <div className="flex min-h-0 flex-1 flex-col gap-2 lg:w-[21rem] lg:flex-none">
        <div
          className={`pane min-h-0 flex-[3] ${running ? 'pane-active pane-rail' : ''}`}
        >
          {tab === 'brief' ? (
            <Brief tabs={rightTabs} />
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

