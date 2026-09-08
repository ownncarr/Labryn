'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  FolderGit2,
  Cpu,
  HardDrive,
  Clock,
  Shield,
  Sliders,
  ChevronRight,
  ArrowLeft,
  CheckCircle2,
  Terminal,
  HelpCircle,
  FileCode,
  Sparkles,
  FlaskConical,
} from 'lucide-react';
import { useLabryn } from '@/lib/store';
import { SocraticFramingModal } from '@/components/socratic/SocraticFramingModal';

export default function NewProjectPage() {
  const router = useRouter();
  const { createProject, updateObjective, runSocraticFraming, setIsSocraticModalOpen } = useLabryn();

  // Step tabs
  const [activeSection, setActiveSection] = useState<'general' | 'compute' | 'sandbox' | 'governance'>('general');

  // Form State
  const [projectName, setProjectName] = useState('');
  const [domainCategory, setDomainCategory] = useState('Tabular Predictive Analytics');
  const [description, setDescription] = useState('');
  const [tags, setTags] = useState('');

  // Compute Constraints
  const [ramBudget, setRamBudget] = useState('1024');
  const [cpuCores, setCpuCores] = useState('4');
  const [timeBudget, setTimeBudget] = useState('15');
  const [hardware, setHardware] = useState('CPU Only (Deterministic)');

  // Sandbox & Environment
  const [sandboxType, setSandboxType] = useState('Local Subprocess with setrlimit');
  const [networkPolicy, setNetworkPolicy] = useState('Fully Air-Gapped (Zero Outbound)');
  const [pythonVersion, setPythonVersion] = useState('Python 3.11+ (Local Virtualenv)');

  // Governance & Advanced
  const [autonomyLevel, setAutonomyLevel] = useState('Supervised');
  const [maxHypothesisDepth, setMaxHypothesisDepth] = useState('5');
  const [failureStrategy, setFailureStrategy] = useState('Auto-debug with error traces');
  const [retentionPolicy, setRetentionPolicy] = useState('Save clean pipeline & winning artifacts');

  const handleCreate = (e: React.FormEvent) => {
    e.preventDefault();
    const name = projectName.trim() || 'Custom Research Workspace';
    createProject(name, description.trim());
    if (description.trim()) {
      updateObjective(description.trim());
    }
    router.push('/analysis');
  };

  const handleOpenJarvis = async () => {
    const targetObj = description.trim() || projectName.trim() || 'Understand primary phenomenon and formulate causal hypothesis';
    await runSocraticFraming(targetObj);
    setIsSocraticModalOpen(true);
  };

  return (
    <div className="h-full w-full overflow-y-auto p-6 flex flex-col items-center select-text text-xs">
      <div className="w-full max-w-4xl space-y-6 animate-fade-in">
        {/* Breadcrumb & Header */}
        <div className="flex items-center justify-between border-b border-[#222532] pb-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-slate-400 text-[11px]">
              <Link href="/projects" className="hover:text-slate-200 flex items-center gap-1">
                <ArrowLeft className="w-3 h-3" />
                <span>Projects</span>
              </Link>
              <span>/</span>
              <span className="text-slate-200">New Project Wizard</span>
            </div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Create Research Workspace
            </h1>
          </div>

          <button
            onClick={handleCreate}
            className="px-4 py-2 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 transition-colors shadow"
          >
            <span>Initialize Project</span>
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* Wizard Multi-Section Nav */}
        <div className="grid grid-cols-4 gap-2 bg-[#12141a] p-1.5 border border-[#222532] rounded-lg">
          <button
            type="button"
            onClick={() => setActiveSection('general')}
            className={`p-2.5 rounded text-left transition-colors flex items-center gap-2 ${
              activeSection === 'general'
                ? 'bg-[#1a1d27] border border-[#2d3244] text-slate-100'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <FolderGit2 className="w-4 h-4 text-slate-400" />
            <div>
              <div className="font-medium text-xs">1. General</div>
              <div className="text-[10px] text-slate-500">Metadata & Domain</div>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setActiveSection('compute')}
            className={`p-2.5 rounded text-left transition-colors flex items-center gap-2 ${
              activeSection === 'compute'
                ? 'bg-[#1a1d27] border border-[#2d3244] text-slate-100'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <HardDrive className="w-4 h-4 text-slate-400" />
            <div>
              <div className="font-medium text-xs">2. Compute Budget</div>
              <div className="text-[10px] text-slate-500">RAM, Time, CPU</div>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setActiveSection('sandbox')}
            className={`p-2.5 rounded text-left transition-colors flex items-center gap-2 ${
              activeSection === 'sandbox'
                ? 'bg-[#1a1d27] border border-[#2d3244] text-slate-100'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Terminal className="w-4 h-4 text-slate-400" />
            <div>
              <div className="font-medium text-xs">3. Sandboxing</div>
              <div className="text-[10px] text-slate-500">Environment & Isolation</div>
            </div>
          </button>

          <button
            type="button"
            onClick={() => setActiveSection('governance')}
            className={`p-2.5 rounded text-left transition-colors flex items-center gap-2 ${
              activeSection === 'governance'
                ? 'bg-[#1a1d27] border border-[#2d3244] text-slate-100'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Sliders className="w-4 h-4 text-slate-400" />
            <div>
              <div className="font-medium text-xs">4. Governance</div>
              <div className="text-[10px] text-slate-500">Autonomy & Recovery</div>
            </div>
          </button>
        </div>

        {/* Section Contents */}
        <div className="p-6 bg-[#12141a] border border-[#222532] rounded-lg space-y-6">
          {/* SECTION 1: GENERAL */}
          {activeSection === 'general' && (
            <div className="space-y-4 animate-fade-in">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">General Workspace Information</h2>
                <p className="text-[11px] text-slate-400">
                  Establish the context, domain category, and organizational metadata for this investigation.
                </p>
              </div>

              <div className="space-y-3 pt-2">
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Project Name / Identifier *</label>
                  <input
                    type="text"
                    required
                    value={projectName}
                    onChange={(e) => setProjectName(e.target.value)}
                    placeholder="e.g. Q3 Customer Retention or Battery Cell Impedance Study"
                    className="w-full bg-[#161821] border border-[#262938] focus:border-slate-400 rounded px-3 py-2 text-slate-200 outline-hidden placeholder:text-slate-600"
                  />
                </div>

                <div>
                  <label className="block text-slate-300 font-medium mb-1">Analytical Domain Category</label>
                  <select
                    value={domainCategory}
                    onChange={(e) => setDomainCategory(e.target.value)}
                    className="w-full bg-[#161821] border border-[#262938] focus:border-slate-400 rounded px-3 py-2 text-slate-200 outline-hidden"
                  >
                    <option>Tabular Predictive Analytics</option>
                    <option>Root-Cause Failure Diagnosis</option>
                    <option>Time-Series & Forecasting</option>
                    <option>Engineering Simulation & Parametric Optimization</option>
                    <option>Scientific Exploration & Experimentation</option>
                  </select>
                </div>

                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="block text-slate-300 font-medium">Research Problem Statement / Discovery Intent</label>
                    <button
                      type="button"
                      onClick={handleOpenJarvis}
                      className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded bg-violet-950/70 hover:bg-violet-900/70 border border-violet-700/60 text-violet-300 font-mono text-[10px] transition-colors cursor-pointer"
                      title="Socratic Thinking Partner"
                    >
                      <FlaskConical className="w-3 h-3 text-violet-400" />
                      <span>Socratic Framing (Jarvis Mode)</span>
                    </button>
                  </div>
                  <textarea
                    rows={3}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                    placeholder="Describe what you want to discover or understand (e.g. why battery performance drops under temperature shifts, or explain root causes of churn)..."
                    className="w-full bg-[#161821] border border-[#262938] focus:border-slate-400 rounded px-3 py-2 text-slate-200 outline-hidden placeholder:text-slate-600 resize-none"
                  />
                </div>

                <div>
                  <label className="block text-slate-300 font-medium mb-1">Tags (Comma-separated)</label>
                  <input
                    type="text"
                    value={tags}
                    onChange={(e) => setTags(e.target.value)}
                    placeholder="e.g. churn, q3, production, baseline-ml"
                    className="w-full bg-[#161821] border border-[#262938] focus:border-slate-400 rounded px-3 py-2 text-slate-200 outline-hidden placeholder:text-slate-600 font-mono"
                  />
                </div>
              </div>
            </div>
          )}

          {/* SECTION 2: COMPUTE & RESOURCE CONSTRAINTS */}
          {activeSection === 'compute' && (
            <div className="space-y-4 animate-fade-in">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">Operational Resource Budget</h2>
                <p className="text-[11px] text-slate-400">
                  Labrynn will enforce these physical hardware bounds and reject models that exceed them.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="flex items-center gap-1.5 text-slate-300 font-medium">
                    <HardDrive className="w-4 h-4 text-slate-400" />
                    <span>Memory Allocation Ceiling (RAM Limit)</span>
                  </div>
                  <p className="text-[10px] text-slate-500">
                    Maximum resident memory allowed for data manipulation and training.
                  </p>
                  <div className="flex gap-1.5 pt-1.5">
                    {['512', '1024', '2048', '4096', '8192'].map((val) => (
                      <button
                        type="button"
                        key={val}
                        onClick={() => setRamBudget(val)}
                        className={`flex-1 py-1.5 rounded font-mono text-[11px] border transition-colors ${
                          ramBudget === val
                            ? 'bg-[#222736] border-slate-400 text-slate-100 font-medium'
                            : 'border-[#262938] text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        {Number(val) >= 1024 ? `${Number(val) / 1024} GB` : `${val} MB`}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="flex items-center gap-1.5 text-slate-300 font-medium">
                    <Clock className="w-4 h-4 text-slate-400" />
                    <span>Investigation Time Budget</span>
                  </div>
                  <p className="text-[10px] text-slate-500">
                    Hard execution timeout per autonomous investigation session.
                  </p>
                  <div className="flex gap-1.5 pt-1.5">
                    {['5', '10', '15', '30', '60'].map((val) => (
                      <button
                        type="button"
                        key={val}
                        onClick={() => setTimeBudget(val)}
                        className={`flex-1 py-1.5 rounded font-mono text-[11px] border transition-colors ${
                          timeBudget === val
                            ? 'bg-[#222736] border-slate-400 text-slate-100 font-medium'
                            : 'border-[#262938] text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        {val} min
                      </button>
                    ))}
                  </div>
                </div>

                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="flex items-center gap-1.5 text-slate-300 font-medium">
                    <Cpu className="w-4 h-4 text-slate-400" />
                    <span>CPU Thread Allocation</span>
                  </div>
                  <select
                    value={cpuCores}
                    onChange={(e) => setCpuCores(e.target.value)}
                    className="w-full bg-[#191c26] border border-[#2b2f3e] rounded p-2 text-slate-200 outline-hidden font-mono"
                  >
                    <option value="1">1 Core (Minimal background)</option>
                    <option value="2">2 Cores (Balanced)</option>
                    <option value="4">4 Cores (Recommended)</option>
                    <option value="8">8 Cores (High performance parallel)</option>
                  </select>
                </div>

                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="flex items-center gap-1.5 text-slate-300 font-medium">
                    <Shield className="w-4 h-4 text-slate-400" />
                    <span>Compute Acceleration Target</span>
                  </div>
                  <select
                    value={hardware}
                    onChange={(e) => setHardware(e.target.value)}
                    className="w-full bg-[#191c26] border border-[#2b2f3e] rounded p-2 text-slate-200 outline-hidden"
                  >
                    <option>CPU Only (Deterministic)</option>
                    <option>Apple Silicon Metal (MPS)</option>
                    <option>NVIDIA CUDA Acceleration</option>
                  </select>
                </div>
              </div>
            </div>
          )}

          {/* SECTION 3: SANDBOX & ISOLATION */}
          {activeSection === 'sandbox' && (
            <div className="space-y-4 animate-fade-in">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">Sandbox Isolation & Environment</h2>
                <p className="text-[11px] text-slate-400">
                  Control how the agent executes code safely on your machine.
                </p>
              </div>

              <div className="space-y-3 pt-2">
                <div>
                  <label className="block text-slate-300 font-medium mb-1">Execution Sandbox Engine</label>
                  <div className="grid grid-cols-3 gap-2">
                    {[
                      { id: 'Local Subprocess with setrlimit', desc: 'Lightweight, low overhead OS resource limits' },
                      { id: 'Docker Containerized Sandbox', desc: 'Complete container filesystem isolation' },
                      { id: 'In-Process Python Worker', desc: 'Fastest initialization, minimal security barrier' },
                    ].map((sb) => (
                      <button
                        type="button"
                        key={sb.id}
                        onClick={() => setSandboxType(sb.id)}
                        className={`p-3 rounded border text-left transition-colors ${
                          sandboxType === sb.id
                            ? 'bg-[#202534] border-slate-400 text-slate-100'
                            : 'bg-[#151821] border-[#252834] text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        <div className="font-medium text-xs text-slate-200">{sb.id}</div>
                        <div className="text-[10px] text-slate-500 mt-1">{sb.desc}</div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3 pt-2">
                  <div>
                    <label className="block text-slate-300 font-medium mb-1">Network Outbound Access</label>
                    <select
                      value={networkPolicy}
                      onChange={(e) => setNetworkPolicy(e.target.value)}
                      className="w-full bg-[#161821] border border-[#262938] rounded p-2 text-slate-200 outline-hidden"
                    >
                      <option>Fully Air-Gapped (Zero Outbound)</option>
                      <option>Whitelisted Package Repositories Only (PyPI)</option>
                      <option>Local Network / Database Connection Allowed</option>
                    </select>
                  </div>

                  <div>
                    <label className="block text-slate-300 font-medium mb-1">Python Runtime Environment</label>
                    <input
                      type="text"
                      value={pythonVersion}
                      onChange={(e) => setPythonVersion(e.target.value)}
                      className="w-full bg-[#161821] border border-[#262938] rounded p-2 text-slate-200 font-mono text-xs outline-hidden"
                    />
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* SECTION 4: AGENT GOVERNANCE & ADVANCED */}
          {activeSection === 'governance' && (
            <div className="space-y-4 animate-fade-in">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">Agent Autonomy & Governance</h2>
                <p className="text-[11px] text-slate-400">
                  Define decision thresholds, hypothesis tree limits, and human-in-the-loop checkpoints.
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="font-medium text-slate-300">Autonomy Protocol</div>
                  <p className="text-[10px] text-slate-500">
                    Defines whether the agent requires approval before running models or heavy scripts.
                  </p>
                  <select
                    value={autonomyLevel}
                    onChange={(e) => setAutonomyLevel(e.target.value)}
                    className="w-full bg-[#191c26] border border-[#2b2f3e] rounded p-2 text-slate-200 outline-hidden mt-1"
                  >
                    <option>Supervised (Approve significant model trainings)</option>
                    <option>Autonomous (Full autonomous exploration within budget)</option>
                    <option>Step-by-Step (Require approval for every hypothesis)</option>
                  </select>
                </div>

                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="font-medium text-slate-300">Max Hypothesis Tree Depth</div>
                  <p className="text-[10px] text-slate-500">
                    Controls how deeply the agent can branch sub-hypotheses.
                  </p>
                  <select
                    value={maxHypothesisDepth}
                    onChange={(e) => setMaxHypothesisDepth(e.target.value)}
                    className="w-full bg-[#191c26] border border-[#2b2f3e] rounded p-2 text-slate-200 outline-hidden mt-1 font-mono"
                  >
                    <option value="3">3 Levels (Fast overview)</option>
                    <option value="5">5 Levels (Balanced depth)</option>
                    <option value="8">8 Levels (Exhaustive R&amp;D investigation)</option>
                  </select>
                </div>

                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="font-medium text-slate-300">Failure Recovery & Self-Healing</div>
                  <select
                    value={failureStrategy}
                    onChange={(e) => setFailureStrategy(e.target.value)}
                    className="w-full bg-[#191c26] border border-[#2b2f3e] rounded p-2 text-slate-200 outline-hidden mt-1"
                  >
                    <option>Auto-debug with error traces (Up to 3 retries)</option>
                    <option>Halt and request user guidance on error</option>
                    <option>Log error and skip to alternative hypothesis</option>
                  </select>
                </div>

                <div className="space-y-1.5 p-3 bg-[#151821] border border-[#252834] rounded">
                  <div className="font-medium text-slate-300">Artifact Retention Policy</div>
                  <select
                    value={retentionPolicy}
                    onChange={(e) => setRetentionPolicy(e.target.value)}
                    className="w-full bg-[#191c26] border border-[#2b2f3e] rounded p-2 text-slate-200 outline-hidden mt-1"
                  >
                    <option>Save clean pipeline &amp; winning artifacts</option>
                    <option>Retain complete audit trail and all intermediary scripts</option>
                    <option>Ephemerally execute without storing raw runs</option>
                  </select>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Footer controls */}
        <div className="flex items-center justify-between border-t border-[#222532] pt-4">
          <Link
            href="/projects"
            className="px-3 py-1.5 rounded hover:bg-[#191c25] text-slate-400 hover:text-slate-200 transition-colors"
          >
            Cancel
          </Link>

          <button
            onClick={handleCreate}
            className="px-5 py-2 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-2 transition-colors shadow"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>Create &amp; Configure Workspace</span>
          </button>
        </div>
      </div>

      {/* Jarvis Socratic Thinking Partner Modal */}
      <SocraticFramingModal onLaunchInvestigation={() => router.push('/analysis')} />
    </div>
  );
}
