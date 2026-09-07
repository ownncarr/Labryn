'use client';

import React from 'react';
import Link from 'next/link';
import {
  FolderGit2,
  Plus,
  ArrowRight,
  Database,
  Search,
  FolderPlus,
} from 'lucide-react';

export default function ProjectsPage() {
  const projects: any[] = [];

  return (
    <div className="h-full w-full overflow-y-auto p-6 flex flex-col items-center select-text text-xs">
      <div className="w-full max-w-5xl space-y-6 animate-fade-in">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222532] pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Research Workspaces
            </h1>
            <p className="text-[11px] text-slate-400">
              Manage isolated investigation environments with dedicated compute limits, datasets, and experiment histories.
            </p>
          </div>

          <Link
            href="/projects/new"
            className="px-3.5 py-1.5 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 transition-colors shadow"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>New Workspace</span>
          </Link>
        </div>

        {/* Empty State */}
        {projects.length === 0 ? (
          <div className="border border-dashed border-[#262a38] rounded-xl p-12 text-center flex flex-col items-center justify-center space-y-3 bg-[#111319]">
            <div className="w-12 h-12 rounded-full bg-[#181b25] border border-[#272c3d] flex items-center justify-center text-slate-400">
              <FolderGit2 className="w-6 h-6" />
            </div>
            <div className="space-y-1 max-w-sm">
              <div className="font-semibold text-slate-200 text-sm">No Research Workspaces Yet</div>
              <p className="text-[11px] text-slate-400">
                Create your first workspace with custom compute constraints, sandbox isolation, and autonomy governance.
              </p>
            </div>
            <div className="pt-2">
              <Link
                href="/projects/new"
                className="px-4 py-2 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs inline-flex items-center gap-1.5 transition-colors shadow"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Create Workspace</span>
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-3">
            {/* Populated workspace cards will appear here when connected to backend */}
          </div>
        )}
      </div>
    </div>
  );
}
