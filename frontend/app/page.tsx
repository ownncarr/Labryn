'use client';

import React, { useState, useRef } from 'react';
import { useRouter } from 'next/navigation';
import {
  UploadCloud,
  ArrowRight,
  Sparkles,
  FileSpreadsheet,
  X,
  Plus,
  FolderGit2,
  Layers,
  Shield,
  Search,
  FlaskConical,
  Flame,
} from 'lucide-react';
import { useLabryn } from '@/lib/store';
import { SocraticFramingModal } from '@/components/socratic/SocraticFramingModal';

export default function WelcomePage() {
  const router = useRouter();
  const {
    projects,
    selectProject,
    updateObjective,
    runSocraticFraming,
    setIsSocraticModalOpen,
  } = useLabryn();

  const [workflowMode, setWorkflowMode] = useState<'new' | 'existing'>('new');
  const [attachedFile, setAttachedFile] = useState<{ name: string; size: number } | null>(null);
  const [prompt, setPrompt] = useState('');
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const existingWorkspaces = projects;

  const handleOpenJarvis = async () => {
    const targetPrompt = prompt.trim() || 'Understand primary drivers and form scientific hypothesis';
    updateObjective(targetPrompt);
    await runSocraticFraming(targetPrompt);
    setIsSocraticModalOpen(true);
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      setAttachedFile({ name: file.name, size: file.size });
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) {
      setAttachedFile({ name: file.name, size: file.size });
    }
  };

  const handleLaunchNewWorkflow = (e: React.FormEvent) => {
    e.preventDefault();
    if (prompt.trim()) {
      updateObjective(prompt.trim());
    }
    router.push('/analysis');
  };

  return (
    <div className="h-full w-full overflow-y-auto p-6 md:p-8 flex items-center justify-center select-text text-xs">
      <div className="w-full max-w-6xl grid grid-cols-1 lg:grid-cols-12 gap-8 my-auto py-4">
        {/* =========================================================================
            LEFT COLUMN (5 cols): What is Labrynn, Welcome, & How to Use
           ========================================================================= */}
        <div className="lg:col-span-5 space-y-6 flex flex-col justify-between">
          <div className="space-y-5">
            {/* Header */}
            <div className="space-y-2">
              <div className="flex items-center gap-3.5">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src="/logo.png"
                  alt="Labrynn"
                  className="h-10 w-auto shrink-0 drop-shadow-md"
                />
                <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-slate-100">
                  Welcome to Labrynn
                </h1>
              </div>
              <p className="text-xs text-slate-400 pt-0.5">
                An autonomous research environment for data scientists and analytical researchers.
              </p>
            </div>

            {/* What is Labrynn Card */}
            <div className="p-4 bg-[#12141a] border border-[#242735] rounded-xl space-y-2.5">
              <div className="font-medium text-slate-200 text-xs flex items-center gap-2">
                <Layers className="w-3.5 h-3.5 text-slate-400" />
                <span>What is Labrynn?</span>
              </div>
              <p className="text-[11px] text-slate-400 leading-relaxed">
                Most AI applications treat the LLM as the product. Labrynn treats the <strong className="text-slate-200 font-medium">agent harness as the product</strong>. It surrounds reasoning models with an execution environment, persistent state, context, tools, and structured workflows so it can perform real technical work rather than simply answer questions.
              </p>
            </div>

            {/* How the Flow Works (From Readme / Vision) */}
            <div className="space-y-3 pt-1">
              <div className="text-[11px] font-semibold text-slate-300 flex items-center gap-1.5 uppercase tracking-wider">
                <span>How the Workflow Progresses</span>
              </div>

              <div className="space-y-2 font-sans text-[11px]">
                {/* Step 1 */}
                <div className="flex items-start gap-3 p-2.5 bg-[#12141a] border border-[#212432] rounded-lg">
                  <div className="w-5 h-5 rounded bg-[#181b25] border border-[#282d3e] text-slate-300 font-mono flex items-center justify-center text-[10px] shrink-0 font-semibold mt-0.5">
                    1
                  </div>
                  <div>
                    <div className="font-medium text-slate-200 flex items-center gap-1.5">
                      <span>Provide or Synthesize Dataset</span>
                      <span className="text-[9px] px-1.5 py-0.2 rounded bg-amber-500/20 text-amber-300 font-mono font-semibold">
                        Foundry
                      </span>
                    </div>
                    <p className="text-[10px] text-slate-400 leading-relaxed mt-0.5">
                      Upload raw data or let Labrynn autonomously synthesize one from SEC EDGAR, FRED, or clinical registries with auditable provenance.
                    </p>
                  </div>
                </div>

                {/* Step 2 */}
                <div className="flex items-start gap-3 p-2.5 bg-[#12141a] border border-[#212432] rounded-lg">
                  <div className="w-5 h-5 rounded bg-[#181b25] border border-[#282d3e] text-slate-300 font-mono flex items-center justify-center text-[10px] shrink-0 font-semibold mt-0.5">
                    2
                  </div>
                  <div>
                    <div className="font-medium text-slate-200">Autonomous Investigation Loop</div>
                    <p className="text-[10px] text-slate-400 leading-relaxed mt-0.5">
                      The agent formulates hypotheses, executes code in a sandbox, observes results, and records evidence-backed findings.
                    </p>
                  </div>
                </div>

                {/* Step 3 */}
                <div className="flex items-start gap-3 p-2.5 bg-[#12141a] border border-[#212432] rounded-lg">
                  <div className="w-5 h-5 rounded bg-[#181b25] border border-[#282d3e] text-slate-300 font-mono flex items-center justify-center text-[10px] shrink-0 font-semibold mt-0.5">
                    3
                  </div>
                  <div>
                    <div className="font-medium text-slate-200">Data-Driven Next Directions</div>
                    <p className="text-[10px] text-slate-400 leading-relaxed mt-0.5">
                      Subsequent options emerge from evidence. If model training is appropriate, candidate algorithms are benchmarked under optional resource bounds.
                    </p>
                  </div>
                </div>

                {/* Step 4 */}
                <div className="flex items-start gap-3 p-2.5 bg-[#12141a] border border-[#212432] rounded-lg">
                  <div className="w-5 h-5 rounded bg-[#181b25] border border-[#282d3e] text-slate-300 font-mono flex items-center justify-center text-[10px] shrink-0 font-semibold mt-0.5">
                    4
                  </div>
                  <div>
                    <div className="font-medium text-slate-200">Reproducible Deliverables</div>
                    <p className="text-[10px] text-slate-400 leading-relaxed mt-0.5">
                      Extracts clean, standalone Python scripts and audit lineage so the work can be verified and rerun anywhere.
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>

          {/* Bottom Security / Sandbox Note */}
          <div className="pt-4 border-t border-[#1c1f2b] flex items-center gap-2 text-[10px] text-slate-500 font-mono">
            <Shield className="w-3.5 h-3.5 text-slate-500" />
            <span>Local Execution Sandbox • Model-Agnostic Architecture</span>
          </div>
        </div>

        {/* =========================================================================
            RIGHT COLUMN (7 cols): Workflow Action Hub (New vs. Existing)
           ========================================================================= */}
        <div className="lg:col-span-7 flex flex-col space-y-4">
          {/* Top 2 Buttons: New Workflow vs. Existing Workflows */}
          <div className="grid grid-cols-2 gap-2 p-1 bg-[#12141a] border border-[#242735] rounded-xl">
            <button
              onClick={() => setWorkflowMode('new')}
              className={`py-2.5 px-4 rounded-lg font-medium text-xs flex items-center justify-center gap-2 transition-all ${
                workflowMode === 'new'
                  ? 'bg-[#1e222e] text-slate-100 border border-[#2f3549] shadow'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-[#161822]'
              }`}
            >
              <Plus className="w-4 h-4" />
              <span>Make a New Workflow</span>
            </button>

            <button
              onClick={() => setWorkflowMode('existing')}
              className={`py-2.5 px-4 rounded-lg font-medium text-xs flex items-center justify-center gap-2 transition-all ${
                workflowMode === 'existing'
                  ? 'bg-[#1e222e] text-slate-100 border border-[#2f3549] shadow'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-[#161822]'
              }`}
            >
              <FolderGit2 className="w-4 h-4" />
              <span>Select from Existing Workflows</span>
            </button>
          </div>

          {/* Stage Container */}
          <div className="flex-1 bg-[#12141a] border border-[#242735] rounded-xl p-6 shadow-2xl space-y-5">
            {/* MODE 1: MAKE A NEW WORKFLOW (Purely Upload Dataset + Requirement) */}
            {workflowMode === 'new' && (
              <form onSubmit={handleLaunchNewWorkflow} className="space-y-5 animate-fade-in">
                <div className="space-y-1">
                  <h2 className="text-sm font-semibold text-slate-200">
                    New Investigation Workflow
                  </h2>
                  <p className="text-[11px] text-slate-400">
                    Attach your dataset and enter your requirement. The investigation loop will profile the data and formulate next actions based on findings.
                  </p>
                </div>

                {/* 1. Dataset Ingestion / Autonomous Synthesis */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <label className="block text-slate-300 font-medium text-[11px]">
                      1. Dataset (Upload File or Synthesize from World Knowledge)
                    </label>
                    <button
                      type="button"
                      onClick={() => router.push('/datasets?tab=foundry')}
                      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-amber-950/60 hover:bg-amber-900/60 border border-amber-700/50 text-amber-300 font-mono text-[10px] transition-colors cursor-pointer"
                      title="Launch Autonomous Data Foundry"
                    >
                      <Flame className="w-3 h-3 text-amber-400" />
                      <span>Data Foundry</span>
                    </button>
                  </div>

                  {!attachedFile ? (
                    <div className="space-y-2">
                      <div
                        onDragOver={(e) => {
                          e.preventDefault();
                          setDragActive(true);
                        }}
                        onDragLeave={() => setDragActive(false)}
                        onDrop={handleDrop}
                        onClick={() => fileInputRef.current?.click()}
                        className={`border-2 border-dashed rounded-lg p-6 text-center cursor-pointer transition-colors ${
                          dragActive
                            ? 'border-slate-300 bg-[#171924]'
                            : 'border-[#262a38] hover:border-[#3a4055] bg-[#161822]'
                        }`}
                      >
                        <input
                          ref={fileInputRef}
                          type="file"
                          accept=".csv,.parquet,.sqlite,.json,.jsonl"
                          onChange={handleFileChange}
                          className="hidden"
                        />

                        <div className="flex flex-col items-center gap-2">
                          <div className="w-8 h-8 rounded-full bg-[#1c202d] border border-[#2a3042] flex items-center justify-center text-slate-300">
                            <UploadCloud className="w-4 h-4" />
                          </div>
                          <div className="text-xs font-medium text-slate-200">
                            Drag and drop dataset here, or <span className="underline underline-offset-2">browse files</span>
                          </div>
                          <div className="text-[10px] text-slate-500 font-mono">
                            Evaluated in local sandbox environment
                          </div>
                        </div>
                      </div>

                      {/* Don't have a dataset? Prompt */}
                      <div className="p-2.5 bg-[#141720] border border-[#242839] rounded-lg flex items-center justify-between">
                        <div className="flex items-center gap-2 text-[11px] text-slate-300">
                          <Flame className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                          <span>Don&apos;t have a dataset? Ask Labrynn to build one from authoritative sources.</span>
                        </div>
                        <button
                          type="button"
                          onClick={() => router.push('/datasets?tab=foundry')}
                          className="text-[10px] font-medium text-amber-400 hover:text-amber-300 underline underline-offset-2 shrink-0 ml-2"
                        >
                          Launch Data Foundry &rarr;
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between p-3 bg-[#171924] border border-[#2a2f40] rounded-lg">
                      <div className="flex items-center gap-2.5">
                        <FileSpreadsheet className="w-4 h-4 text-slate-400" />
                        <div>
                          <div className="font-mono font-medium text-slate-200 text-xs">{attachedFile.name}</div>
                          <div className="text-[10px] font-mono text-slate-500">
                            {(attachedFile.size / 1024).toFixed(1)} KB • Attached
                          </div>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => setAttachedFile(null)}
                        className="p-1 text-slate-400 hover:text-slate-200 hover:bg-[#202332] rounded"
                        title="Remove file"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}
                </div>

                {/* 2. User Requirement / Prompt */}
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <label className="block text-slate-300 font-medium text-[11px]">
                      2. User Requirement / Analytical Objective
                    </label>
                    <button
                      type="button"
                      onClick={handleOpenJarvis}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-violet-950/70 hover:bg-violet-900/70 border border-violet-700/60 text-violet-300 font-mono text-[10px] transition-colors cursor-pointer"
                      title="Engage Socratic Thinking Partner"
                    >
                      <FlaskConical className="w-3 h-3 text-violet-400" />
                      <span>Formulate with Jarvis</span>
                    </button>
                  </div>
                  <textarea
                    rows={4}
                    value={prompt}
                    onChange={(e) => setPrompt(e.target.value)}
                    placeholder="Enter your requirement (e.g. understand why battery performance drops under temperature shifts, or investigate why customer retention declined)..."
                    className="w-full bg-[#161822] border border-[#262938] focus:border-slate-400 rounded-lg p-3 text-slate-200 text-xs outline-hidden placeholder:text-slate-600 resize-none font-sans leading-relaxed"
                  />
                </div>

                {/* Launch Action */}
                <div className="pt-2 flex items-center justify-end">
                  <button
                    type="submit"
                    className="px-5 py-2.5 rounded-lg bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-2 transition-colors shadow-lg"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>Begin Investigation</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </form>
            )}

            {/* MODE 2: SELECT FROM EXISTING WORKFLOWS */}
            {workflowMode === 'existing' && (
              <div className="space-y-5 animate-fade-in py-4">
                <div className="space-y-1">
                  <h2 className="text-sm font-semibold text-slate-200">
                    Existing Research Workflows
                  </h2>
                  <p className="text-[11px] text-slate-400">
                    Select a previously executed workflow to resume its investigation state, findings, and models.
                  </p>
                </div>

                {existingWorkspaces.length === 0 ? (
                  <div className="border border-dashed border-[#262a38] rounded-xl p-10 text-center flex flex-col items-center justify-center space-y-3 bg-[#151722]">
                    <div className="w-10 h-10 rounded-full bg-[#1e222e] border border-[#2b3042] flex items-center justify-center text-slate-400">
                      <FolderGit2 className="w-5 h-5" />
                    </div>
                    <div className="space-y-1 max-w-sm">
                      <div className="font-medium text-slate-200 text-xs">No Existing Workflows Found</div>
                      <p className="text-[11px] text-slate-400">
                        You have not run any workflows yet. Start by creating your first workflow.
                      </p>
                    </div>
                    <div className="pt-1">
                      <button
                        onClick={() => setWorkflowMode('new')}
                        className="px-4 py-1.5 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs inline-flex items-center gap-1.5 transition-colors"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>Make a New Workflow</span>
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {existingWorkspaces.map((ws) => (
                      <div
                        key={ws.id}
                        className="p-3 bg-[#161823] border border-[#262b3c] rounded-lg flex items-center justify-between gap-3 hover:border-slate-400 transition-colors"
                      >
                        <div className="space-y-0.5 min-w-0">
                          <div className="font-medium text-slate-100 text-xs truncate">
                            {ws.name}
                          </div>
                          <p className="text-[10px] text-slate-400 line-clamp-1">
                            {ws.objective || ws.description}
                          </p>
                          <div className="text-[9px] font-mono text-slate-500">
                            {ws.steps.length} steps • {ws.findings.length} findings • {ws.status}
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={() => {
                            selectProject(ws.id);
                            router.push('/analysis');
                          }}
                          className="px-3 py-1.5 rounded bg-[#222738] hover:bg-slate-200 hover:text-slate-900 text-slate-200 text-[11px] font-medium transition-colors shrink-0 flex items-center gap-1 cursor-pointer"
                        >
                          <span>Resume</span>
                          <ArrowRight className="w-3 h-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Jarvis Socratic Thinking Partner Modal */}
      <SocraticFramingModal onLaunchInvestigation={() => router.push('/analysis')} />
    </div>
  );
}
