'use client';

import React from 'react';
import { Loader2 } from 'lucide-react';

import { useLabryn } from '@/lib/store';
import { ChatPanel } from '@/components/workspace/ChatPanel';
import { AgentActivity } from '@/components/workspace/AgentActivity';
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
 */
export default function WorkspacePage() {
  const { activeProject } = useLabryn();
  const running = activeProject?.status === 'analyzing';

  return (
    <div className="app-ground flex h-full w-full flex-col overflow-hidden">
      {/* Context strip */}
      <div className="flex h-12 shrink-0 items-center gap-3 px-4">
        <span className="truncate text-[13px] font-medium text-[var(--text-primary)]">
          {activeProject?.name || 'Workspace'}
        </span>
        {activeProject?.objective && (
          <>
            <span className="h-3 w-px shrink-0 bg-[var(--line)]" />
            <span className="hidden min-w-0 flex-1 truncate text-[12.5px] text-[var(--text-muted)] md:block">
              {activeProject.objective}
            </span>
          </>
        )}

        {running && (
          <span className="raised ml-auto flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-[11.5px] text-[var(--text-secondary)]">
            <Loader2 className="h-3 w-3 animate-spin" />
            Investigating
          </span>
        )}
      </div>

      {/* Floating panes */}
      <div className="flex min-h-0 flex-1 flex-col gap-3 px-3 pb-3 lg:flex-row">
        <div className="pane min-h-0 flex-1 lg:w-1/2 lg:flex-none">
          <ChatPanel />
        </div>

        <div className="flex min-h-0 flex-1 flex-col gap-3 lg:w-1/2 lg:flex-none">
          <div className="pane min-h-0 flex-1">
            <AgentActivity />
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
