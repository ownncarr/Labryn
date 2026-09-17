'use client';

import React, { useMemo, useState } from 'react';
import { useRouter } from 'next/navigation';
import { AlertTriangle, FolderGit2, Loader2, Plus, MessageSquare, Search } from 'lucide-react';

import { useLabryn } from '@/lib/store';

/**
 * Workspace list.
 *
 * Selecting a workspace opens the shared screen directly — there is no
 * configuration step between choosing your work and seeing it. Creating one
 * goes to the composer rather than a form: a workspace is a side effect of
 * asking a question, not something you fill in first.
 *
 * This page previously hardcoded `const projects: any[] = []`, so it showed
 * "No Research Workspaces Yet" even when workspaces existed.
 */
export default function ProjectsPage() {
  const router = useRouter();
  const { projects, selectProject, projectsError, projectsLoading } = useLabryn();
  const [q, setQ] = useState('');

  const open = (id: string) => {
    selectProject(id);
    router.push('/analysis');
  };

  // At fifty-four workspaces an unfiltered list of identical rows is close to
  // useless — the switcher in the TopBar was the only way to find anything.
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (!needle) return projects;
    return projects.filter(
      (p) =>
        p.name.toLowerCase().includes(needle) ||
        (p.objective || '').toLowerCase().includes(needle)
    );
  }, [projects, q]);

  return (
    <div className="app-ground h-full w-full overflow-y-auto">
      <div className="animate-fade-in page-shell">
        <div className="mb-6 flex items-end justify-between gap-3">
          <div>
            <h1 className="t-xl text-[var(--text-primary)]">Workspaces</h1>
            <p className="t-sm mt-1 text-[var(--text-muted)]">
              Each workspace keeps its own data, findings and history.
              {projects.length > 0 ? ` ${projects.length} here.` : ''}
            </p>
          </div>
          <button
            onClick={() => router.push('/')}
            className="btn-primary flex shrink-0 items-center gap-1 px-2 py-2"
          >
            <Plus className="h-3.5 w-3.5" />
            <span className="t-sm">New workspace</span>
          </button>
        </div>

        {projects.length === 0 && projectsLoading ? (
          <div className="empty-state">
            <Loader2 className="h-4 w-4 animate-spin text-[var(--text-faint)]" />
          </div>
        ) : projects.length === 0 && projectsError ? (
          // Not the same fact as "you have none", and it sends the reader
          // somewhere completely different. This page used to offer "Start a
          // conversation" to a user whose six saved workspaces were simply
          // unreadable.
          <div className="empty-state">
            <div className="empty-state-glyph">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div className="empty-state-title">Could not load your workspaces</div>
            <p className="empty-state-body">
              {projectsError} Nothing has been lost — this list was never read. It retries
              whenever this tab regains focus.
            </p>
          </div>
        ) : projects.length === 0 ? (
          <div className="empty-state">
            <div className="empty-state-glyph">
              <FolderGit2 className="h-5 w-5" />
            </div>
            <div className="empty-state-title">No workspaces yet</div>
            <p className="empty-state-body">
              Ask a question and Labrynn creates one for you.
            </p>
            <button
              onClick={() => router.push('/')}
              className="chip-quiet mt-3 inline-flex items-center gap-1 px-3 py-1"
            >
              <MessageSquare className="h-3.5 w-3.5" />
              <span className="t-sm">Start a conversation</span>
            </button>
          </div>
        ) : (
          <>
            {/* Search, because a list this long is unusable without one. */}
            {projects.length > 8 && (
              <div className="composer-raised mb-2 flex items-center">
                <Search className="ml-2 h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]" />
                <input
                  value={q}
                  onChange={(e) => setQ(e.target.value)}
                  placeholder="Filter by name or question…"
                  className="t-sm w-full bg-transparent py-2 pl-2 pr-2 text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
                />
                {q && (
                  <span className="t-2xs shrink-0 pr-2 font-mono text-[var(--text-faint)]">
                    {shown.length}
                  </span>
                )}
              </div>
            )}

            {shown.length === 0 ? (
              <p className="t-sm px-1 py-5 text-[var(--text-muted)]">
                No workspace matches “{q}”. {projects.length} exist — this is a filter, not an
                empty list.
              </p>
            ) : (
              <div className="flex flex-col gap-1">
                {shown.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => open(p.id)}
                    className="row-quiet group flex items-center gap-2 text-left"
                  >
                    <FolderGit2 className="h-4 w-4 shrink-0 text-[var(--text-faint)] transition-colors group-hover:text-[var(--text-muted)]" />
                    <div className="min-w-0 flex-1">
                      {/* The status sits ON the name it describes. It used to
                          float ~380px to its right across an empty gap — the
                          exact fault the home screen documents fixing, never
                          fixed here. */}
                      <div className="flex items-baseline gap-2">
                        <span className="t-sm min-w-0 max-w-[60%] truncate text-[var(--text-primary)]">
                          {p.name}
                        </span>
                        <span
                          className="t-2xs flex shrink-0 items-center gap-1 text-[var(--text-faint)]"
                        >
                          <span
                            className="h-1.5 w-1.5 rounded-full"
                            style={{
                              background:
                                p.status === 'ready'
                                  ? 'var(--ok)'
                                  : p.status === 'analyzing'
                                    ? 'var(--accent)'
                                    : 'var(--text-faint)',
                            }}
                          />
                          {p.status === 'analyzing' ? 'running' : p.status}
                        </span>
                      </div>
                      <div className="t-xs truncate text-[var(--text-muted)]">
                        {p.objective || 'No objective yet'}
                        {/* The list sends a COUNT and no bodies; the open
                            workspace has bodies and no count. Reading only one
                            of them reports an active investigation as having
                            no steps. */}
                        {(p.stepCount ?? p.steps?.length)
                          ? ` · ${p.stepCount ?? p.steps.length} steps`
                          : ''}
                      </div>
                    </div>
                    {/* A right-aligned column of dates is the straight edge the
                        page needed, and it is the fact that orders the list. */}
                    <span className="t-2xs t-mono w-[10ch] shrink-0 text-right text-[var(--text-faint)]">
                      {p.createdAt ? p.createdAt.slice(0, 10) : ''}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
