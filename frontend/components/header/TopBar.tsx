'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import {
  FolderGit2,
  Plus,
  Cpu,
  Clock,
  HardDrive,
  ChevronDown,
  Settings,
  Trash2,
  Loader2,
} from 'lucide-react';

import { useLabryn } from '@/lib/store';

export const TopBar: React.FC = () => {
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const { projects, activeProjectId, activeProject, selectProject, deleteProject } = useLabryn();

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
    <header className="pane-header shrink-0 select-none z-30">
      {/* Top Utility Bar */}
      <div className="h-12 px-4 flex items-center justify-between text-xs">
        {/* Left: Branding (Home link) & Workspace Switcher + Settings */}
        <div className="flex items-center gap-3.5">
          <Link
            href="/"
            title="Labrynn"
            className="flex items-center gap-2.5 hover:opacity-90 transition-opacity"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/logo.png" alt="Labrynn" className="h-7 w-auto shrink-0 drop-shadow-sm" />
            <span className="font-semibold tracking-tight text-[var(--text-primary)] text-[15px]">
              Labrynn
            </span>
          </Link>

          <div className="h-4 w-[1px] bg-[#222532]" />

          {/* Workspace Switcher Dropdown */}
          <div className="relative flex items-center gap-1.5">
            <button
              onClick={() => setProjectMenuOpen(!projectMenuOpen)}
              className="raised flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-[var(--text-secondary)]"
            >
              <FolderGit2 className="w-3.5 h-3.5 text-[var(--text-secondary)]" />
              <span className="max-w-[170px] truncate font-medium">
                {activeProject?.name || 'Select Workspace'}
              </span>
              <ChevronDown className="w-3 h-3 text-[var(--text-secondary)]" />
            </button>

            {/* Settings Icon beside Select Workspace */}
            <Link
              href="/settings"
              title="Settings"
              className="raised p-1.5 rounded-lg text-[var(--text-secondary)] hover:text-[var(--text-primary)] flex items-center justify-center"
            >
              <Settings className="w-3.5 h-3.5" />
            </Link>

            {projectMenuOpen && (
              <div className="pane absolute top-9 left-0 w-64 py-1 z-50 animate-fade-in text-xs">
                <div className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Active Research Workspaces
                </div>
                <div className="max-h-48 overflow-y-auto">
                  {projects.map((p) => (
                    <div
                      key={p.id}
                      className={`group flex items-center transition-colors ${
                        p.id === activeProjectId
                          ? 'bg-[var(--surface-3)] text-[var(--text-primary)] font-medium'
                          : 'text-[var(--text-secondary)] hover:bg-[var(--surface-3)]'
                      }`}
                    >
                      <button
                        onClick={() => {
                          selectProject(p.id);
                          setProjectMenuOpen(false);
                        }}
                        className="flex min-w-0 flex-1 items-center justify-between px-3 py-2 text-left"
                      >
                        <span className="truncate font-sans">{p.name}</span>
                        {p.id === activeProjectId && (
                          <span className="ml-2 h-1.5 w-1.5 shrink-0 rounded-full bg-violet-400" />
                        )}
                      </button>
                      <button
                        onClick={() => setConfirmDeleteId(p.id)}
                        title={`Delete "${p.name}"`}
                        aria-label={`Delete workspace ${p.name}`}
                        className="mr-1.5 shrink-0 rounded p-1.5 text-[var(--text-muted)] opacity-0 transition-all hover:bg-[#2a1a1e] hover:text-red-300 focus:opacity-100 group-hover:opacity-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
                <div className="border-t border-[var(--line)] mt-1 pt-1 px-1">
                  <Link
                    href="/projects/new"
                    onClick={() => setProjectMenuOpen(false)}
                    className="w-full text-left px-2.5 py-1.5 rounded hover:bg-[var(--surface-3)] flex items-center gap-2 text-[var(--text-primary)]"
                  >
                    <Plus className="w-3.5 h-3.5 text-[var(--text-secondary)]" />
                    <span>New Workspace (Advanced Config)</span>
                  </Link>
                  <Link
                    href="/projects"
                    onClick={() => setProjectMenuOpen(false)}
                    className="w-full text-left px-2.5 py-1.5 rounded hover:bg-[var(--surface-3)] flex items-center gap-2 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    <FolderGit2 className="w-3.5 h-3.5 text-[var(--text-secondary)]" />
                    <span>View All Workspaces</span>
                  </Link>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right: System Telemetry HUD */}
        <div className="raised flex items-center gap-4 px-3 py-1.5 rounded-lg text-[11px] text-[var(--text-secondary)] font-mono">
          <div className="flex items-center gap-1.5">
            <HardDrive className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span>RAM: <span className="text-[var(--text-primary)]">Idle</span></span>
          </div>
          <div className="h-3 w-[1px] bg-[#252834]" />
          <div className="flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span>Compute: <span className="text-[var(--text-primary)]">Ready</span></span>
          </div>
          <div className="h-3 w-[1px] bg-[#252834]" />
          <div className="flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span>Sandbox: <span className="text-[var(--text-primary)]">Local subprocess</span></span>
          </div>
        </div>
      </div>

      {/* Delete confirmation. Deleting a workspace removes its persisted runs,
          steps and findings, so it asks first rather than acting on one click. */}
      {pendingDelete && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
          role="dialog"
          aria-modal="true"
          onClick={() => !deleting && setConfirmDeleteId(null)}
        >
          <div
            className="pane w-full max-w-sm p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <h2 className="text-[15px] font-semibold text-[var(--text-primary)]">Delete workspace</h2>
            <p className="mt-2 text-[13px] leading-relaxed text-[var(--text-secondary)]">
              <span className="text-[var(--text-primary)]">{pendingDelete.name}</span> and everything recorded in
              it — runs, steps, findings and hypotheses — will be permanently removed. Files already
              downloaded are unaffected.
            </p>

            {deleteError && (
              <p className="mt-3 rounded-lg border border-amber-900/40 bg-amber-950/20 px-3 py-2 text-[12px] text-amber-200/90">
                {deleteError}
              </p>
            )}

            <div className="mt-5 flex justify-end gap-2">
              <button
                onClick={() => setConfirmDeleteId(null)}
                disabled={deleting}
                className="rounded-lg border border-[var(--line-strong)] px-3 py-1.5 text-[12.5px] text-[var(--text-secondary)] transition-colors hover:bg-[var(--surface-3)] disabled:opacity-50"
              >
                Cancel
              </button>
              <button
                onClick={() => void confirmDelete()}
                disabled={deleting}
                className="flex items-center gap-1.5 rounded-lg bg-red-900/80 px-3 py-1.5 text-[12.5px] font-medium text-red-50 transition-colors hover:bg-red-800/80 disabled:opacity-50"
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
