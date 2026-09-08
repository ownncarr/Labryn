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
} from 'lucide-react';

import { useLabryn } from '@/lib/store';

export const TopBar: React.FC = () => {
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const { projects, activeProjectId, activeProject, selectProject } = useLabryn();

  return (
    <header className="border-b border-[#222532] bg-[#0e1015] shrink-0 select-none z-30">
      {/* Top Utility Bar */}
      <div className="h-12 px-4 flex items-center justify-between text-xs">
        {/* Left: Branding (Home link) & Workspace Switcher + Settings */}
        <div className="flex items-center gap-3.5">
          <Link
            href="/"
            title="Labrynn - An autonomous research environment for data scientists and analytical researchers."
            className="flex items-center gap-2.5 hover:opacity-90 transition-opacity"
          >
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/logo.png" alt="Labrynn" className="h-7 w-auto shrink-0 drop-shadow-sm" />
            <span className="font-bold tracking-tight text-slate-100 text-base">
              Labrynn
            </span>
            <span className="hidden lg:inline text-[11px] text-slate-400 font-normal pl-2 border-l border-[#252834]">
              An autonomous research environment for data scientists and analytical researchers.
            </span>
          </Link>

          <div className="h-4 w-[1px] bg-[#222532]" />

          {/* Workspace Switcher Dropdown */}
          <div className="relative flex items-center gap-1.5">
            <button
              onClick={() => setProjectMenuOpen(!projectMenuOpen)}
              className="flex items-center gap-2 px-2.5 py-1 rounded bg-[#14161d] hover:bg-[#181b24] border border-[#252834] text-slate-300 transition-colors"
            >
              <FolderGit2 className="w-3.5 h-3.5 text-slate-400" />
              <span className="max-w-[170px] truncate font-medium">
                {activeProject?.name || 'Select Workspace'}
              </span>
              <ChevronDown className="w-3 h-3 text-slate-400" />
            </button>

            {/* Settings Icon beside Select Workspace */}
            <Link
              href="/settings"
              title="Settings"
              className="p-1.5 rounded bg-[#14161d] hover:bg-[#181b24] border border-[#252834] text-slate-400 hover:text-slate-200 transition-colors flex items-center justify-center"
            >
              <Settings className="w-3.5 h-3.5" />
            </Link>

            {projectMenuOpen && (
              <div className="absolute top-8 left-0 w-64 bg-[#14161d] border border-[#252834] rounded-lg shadow-2xl py-1 z-50 animate-fade-in text-xs">
                <div className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                  Active Research Workspaces
                </div>
                <div className="max-h-48 overflow-y-auto">
                  {projects.map((p) => (
                    <button
                      key={p.id}
                      onClick={() => {
                        selectProject(p.id);
                        setProjectMenuOpen(false);
                      }}
                      className={`w-full text-left px-3 py-2 flex items-center justify-between transition-colors ${
                        p.id === activeProjectId
                          ? 'bg-[#1e2332] text-slate-100 font-medium'
                          : 'text-slate-300 hover:bg-[#181b24] hover:text-white'
                      }`}
                    >
                      <div className="truncate font-sans">{p.name}</div>
                      {p.id === activeProjectId && (
                        <span className="w-1.5 h-1.5 rounded-full bg-violet-400 shrink-0 ml-2" />
                      )}
                    </button>
                  ))}
                </div>
                <div className="border-t border-[#222532] mt-1 pt-1 px-1">
                  <Link
                    href="/projects/new"
                    onClick={() => setProjectMenuOpen(false)}
                    className="w-full text-left px-2.5 py-1.5 rounded hover:bg-[#1b1e28] flex items-center gap-2 text-slate-200"
                  >
                    <Plus className="w-3.5 h-3.5 text-slate-400" />
                    <span>New Workspace (Advanced Config)</span>
                  </Link>
                  <Link
                    href="/projects"
                    onClick={() => setProjectMenuOpen(false)}
                    className="w-full text-left px-2.5 py-1.5 rounded hover:bg-[#1b1e28] flex items-center gap-2 text-slate-400 hover:text-slate-200"
                  >
                    <FolderGit2 className="w-3.5 h-3.5 text-slate-400" />
                    <span>View All Workspaces</span>
                  </Link>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right: System Telemetry HUD */}
        <div className="flex items-center gap-4 px-3 py-1 bg-[#13151b] border border-[#222532] rounded text-[11px] text-slate-400 font-mono">
          <div className="flex items-center gap-1.5">
            <HardDrive className="w-3.5 h-3.5 text-slate-500" />
            <span>RAM: <span className="text-slate-200">Idle</span></span>
          </div>
          <div className="h-3 w-[1px] bg-[#252834]" />
          <div className="flex items-center gap-1.5">
            <Clock className="w-3.5 h-3.5 text-slate-500" />
            <span>Compute: <span className="text-slate-200">Ready</span></span>
          </div>
          <div className="h-3 w-[1px] bg-[#252834]" />
          <div className="flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5 text-slate-500" />
            <span>Sandbox: <span className="text-slate-200">Isolated</span></span>
          </div>
        </div>
      </div>
    </header>
  );
};
