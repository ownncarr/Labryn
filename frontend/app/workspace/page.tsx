'use client';

import React, { useState } from 'react';
import {
  FolderCode,
  Folder,
  FileCode2,
  Copy,
  Check,
  Download,
  Terminal,
  Layers,
  ChevronDown,
} from 'lucide-react';

export default function WorkspacePage() {
  const [selectedFile, setSelectedFile] = useState<string | null>(null);

  // Clean filesystem tree matching Section 19 of the Vision Document
  const fileTree = [
    { name: 'data', type: 'dir', children: [] },
    { name: 'experiments', type: 'dir', children: [] },
    { name: 'models', type: 'dir', children: [] },
    { name: 'scripts', type: 'dir', children: [] },
    { name: 'plots', type: 'dir', children: [] },
    { name: 'reports', type: 'dir', children: [] },
  ];

  return (
    <div className="h-full w-full flex bg-[#0c0d10] select-text text-xs overflow-hidden">
      {/* Left Pane: Filesystem Tree (~25%) */}
      <div className="w-64 h-full border-r border-[#222532] bg-[#0f1116] flex flex-col shrink-0">
        <div className="h-9 px-3 border-b border-[#222532] bg-[#12141a] flex items-center justify-between shrink-0 select-none">
          <div className="flex items-center gap-2">
            <FolderCode className="w-3.5 h-3.5 text-slate-400" />
            <span className="font-semibold text-slate-200 text-xs">Workspace Filesystem</span>
          </div>
          <span className="text-[10px] font-mono text-slate-500">/workspace</span>
        </div>

        {/* Tree List */}
        <div className="flex-1 overflow-y-auto p-3 space-y-2 font-mono text-[11px]">
          {fileTree.map((dir) => (
            <div key={dir.name} className="space-y-1">
              <div className="flex items-center gap-1.5 text-slate-400 font-medium select-none py-0.5">
                <ChevronDown className="w-3 h-3 text-slate-500" />
                <Folder className="w-3.5 h-3.5 text-slate-400" />
                <span>{dir.name}/</span>
              </div>
              <div className="pl-5 text-[10px] text-slate-600 italic">
                (empty)
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Right Pane: Code & Artifact Viewer (~75%) */}
      <div className="flex-1 h-full bg-[#0b0c0f] flex flex-col items-center justify-center text-center p-8">
        <div className="border border-dashed border-[#222532] rounded-xl p-12 max-w-md space-y-3 bg-[#111319]">
          <div className="w-12 h-12 rounded-full bg-[#181a24] border border-[#262b3a] flex items-center justify-center text-slate-400 mx-auto">
            <FileCode2 className="w-6 h-6" />
          </div>
          <div className="font-semibold text-slate-200 text-sm">No Artifact Selected</div>
          <p className="text-[11px] text-slate-400 leading-relaxed">
            As autonomous investigations run, reproducible Python scripts, experiment logs, and visual plots will be stored in the workspace and viewable here.
          </p>
        </div>
      </div>
    </div>
  );
}
