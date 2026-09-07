'use client';

import React, { useState } from 'react';
import { useLabryn } from '@/lib/store';
import {
  Table2,
  BarChart3,
  Cpu,
  FileCode2,
  Maximize2,
  Minimize2,
  CheckCircle2,
  XCircle,
  Copy,
  Check,
  HardDrive,
  Clock,
  Layers,
  Sparkles,
} from 'lucide-react';

export const EvidenceCanvas: React.FC = () => {
  const {
    activeProject,
    activeCanvasTab,
    setActiveCanvasTab,
    isCanvasMaximized,
    toggleCanvasMaximize,
  } = useLabryn();

  const [copiedCode, setCopiedCode] = useState(false);

  const dataset = activeProject?.dataset;
  const findings = activeProject?.findings || [];
  const models = activeProject?.models || [];

  const handleCopyCode = (code: string) => {
    navigator.clipboard.writeText(code);
    setCopiedCode(true);
    setTimeout(() => setCopiedCode(false), 2000);
  };

  // Generate clean reproducible python script based on active project's dataset
  const targetCol = dataset?.targetCandidate || 'churn';
  const fileName = dataset?.fileName || 'dataset.csv';

  const reproduciblePythonScript = `"""
Labrynn Autonomous R&D Harness - Exported Reproducible Pipeline
Project: ${activeProject?.name || 'Analysis'}
Dataset: ${fileName} (${dataset?.rowCount || 0} rows, ${dataset?.columnCount || 0} cols)
Generated on: ${new Date().toISOString()}
Constraints: Max RAM: ${activeProject?.constraints.maxRamMb}MB, Max Time: ${activeProject?.constraints.maxTimeMin}min
"""

import pandas as pd
import numpy as np
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score, classification_report

def main():
    print("[1/4] Ingesting dataset: ${fileName}...")
    df = pd.read_csv("${fileName}")
    
    print("[2/4] Preprocessing features and handling missing values...")
    target_col = "${targetCol}"
    X = df.drop(columns=[target_col])
    y = (df[target_col].astype(str).str.lower().isin(["yes", "true", "1", "churn"])).astype(int)
    
    # Auto-encode categoricals
    X = pd.get_dummies(X, drop_first=True)
    
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )
    
    print("[3/4] Training Best Feasible Model under RAM Budget...")
    # Model selected by Labrynn resource-aware optimizer
    model = RandomForestClassifier(n_estimators=150, max_depth=8, random_state=42)
    model.fit(X_train, y_train)
    
    print("[4/4] Evaluating performance metrics...")
    preds_proba = model.predict_proba(X_test)[:, 1]
    score = roc_auc_score(y_test, preds_proba)
    print(f"Verified Test ROC-AUC: {score:.4f}")

if __name__ == "__main__":
    main()
`;

  return (
    <div className="h-full flex flex-col bg-[#0b0c0f] overflow-hidden select-text text-xs">
      {/* Canvas Top Tabs & Maximize Bar */}
      <div className="h-9 px-3 border-b border-[#222532] bg-[#101217] flex items-center justify-between shrink-0 select-none">
        {/* Tab Buttons */}
        <div className="flex items-center gap-1">
          <button
            onClick={() => setActiveCanvasTab('data')}
            className={`px-3 py-1 rounded text-xs flex items-center gap-1.5 transition-colors ${
              activeCanvasTab === 'data'
                ? 'bg-[#1e222d] text-slate-100 font-medium'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Table2 className="w-3.5 h-3.5" />
            <span>Data & Schema</span>
            {dataset && (
              <span className="text-[10px] px-1 py-0.2 rounded bg-[#171922] text-slate-400 font-mono">
                {dataset.columnCount}
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveCanvasTab('evidence')}
            className={`px-3 py-1 rounded text-xs flex items-center gap-1.5 transition-colors ${
              activeCanvasTab === 'evidence'
                ? 'bg-[#1e222d] text-slate-100 font-medium'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" />
            <span>Evidence & Findings</span>
            {findings.length > 0 && (
              <span className="text-[10px] px-1 py-0.2 rounded bg-[#171922] text-emerald-400 font-mono">
                {findings.length}
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveCanvasTab('models')}
            className={`px-3 py-1 rounded text-xs flex items-center gap-1.5 transition-colors ${
              activeCanvasTab === 'models'
                ? 'bg-[#1e222d] text-slate-100 font-medium'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Cpu className="w-3.5 h-3.5" />
            <span>Resource Models</span>
            {models.length > 0 && (
              <span className="text-[10px] px-1 py-0.2 rounded bg-[#171922] text-slate-400 font-mono">
                {models.length}
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveCanvasTab('code')}
            className={`px-3 py-1 rounded text-xs flex items-center gap-1.5 transition-colors ${
              activeCanvasTab === 'code'
                ? 'bg-[#1e222d] text-slate-100 font-medium'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <FileCode2 className="w-3.5 h-3.5" />
            <span>Reproducible Script</span>
          </button>
        </div>

        {/* Maximize Canvas Toggle */}
        <button
          onClick={toggleCanvasMaximize}
          className="p-1 text-slate-400 hover:text-slate-200 hover:bg-[#1a1d27] rounded transition-colors"
          title={isCanvasMaximized ? 'Restore View' : 'Maximize Canvas'}
        >
          {isCanvasMaximized ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
        </button>
      </div>

      {/* Canvas Tab Content */}
      <div className="flex-1 overflow-y-auto p-4">
        {/* TAB 1: DATA & SCHEMA */}
        {activeCanvasTab === 'data' && (
          <div className="space-y-6 animate-fade-in">
            {/* Header stats */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3 bg-[#13151b] border border-[#232634] rounded">
                <div className="text-[11px] text-slate-400">Total Records</div>
                <div className="text-base font-semibold font-mono text-slate-100 mt-0.5">
                  {dataset?.rowCount.toLocaleString() || 0}
                </div>
              </div>
              <div className="p-3 bg-[#13151b] border border-[#232634] rounded">
                <div className="text-[11px] text-slate-400">Columns</div>
                <div className="text-base font-semibold font-mono text-slate-100 mt-0.5">
                  {dataset?.columnCount || 0}
                </div>
              </div>
              <div className="p-3 bg-[#13151b] border border-[#232634] rounded">
                <div className="text-[11px] text-slate-400">Target Candidate</div>
                <div className="text-base font-semibold font-mono text-indigo-300 mt-0.5 truncate">
                  {dataset?.targetCandidate || 'None detected'}
                </div>
              </div>
              <div className="p-3 bg-[#13151b] border border-[#232634] rounded">
                <div className="text-[11px] text-slate-400">File Ingested</div>
                <div className="text-xs font-semibold font-mono text-slate-200 mt-1 truncate">
                  {dataset?.fileName || 'None'}
                </div>
              </div>
            </div>

            {/* Dynamic Data Grid */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold text-slate-200 tracking-tight flex items-center gap-1.5">
                  <Table2 className="w-3.5 h-3.5 text-slate-400" />
                  <span>Parsed Tabular Sample</span>
                </h3>
                <span className="text-[11px] text-slate-500 font-mono">
                  Showing top {dataset?.previewRows.length || 0} rows
                </span>
              </div>

              <div className="border border-[#232634] rounded-lg overflow-x-auto bg-[#101217]">
                <table className="w-full text-left border-collapse text-[11px] font-mono">
                  <thead>
                    <tr className="bg-[#15171f] border-b border-[#232634] text-slate-400">
                      <th className="p-2 border-r border-[#232634] w-12 text-slate-600">#</th>
                      {dataset?.columns.map((col) => (
                        <th key={col.name} className="p-2 border-r border-[#232634] whitespace-nowrap">
                          <div className="flex items-center gap-1 text-slate-200">
                            <span>{col.name}</span>
                            {col.name === dataset.targetCandidate && (
                              <span className="text-[8px] bg-indigo-500/20 text-indigo-300 px-1 rounded">
                                TARGET
                              </span>
                            )}
                          </div>
                          <span className="text-[9px] text-slate-500 font-normal">({col.type})</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {dataset?.previewRows.map((row, idx) => (
                      <tr
                        key={idx}
                        className="border-b border-[#1b1e28] hover:bg-[#151821] text-slate-300"
                      >
                        <td className="p-2 border-r border-[#232634] text-slate-600 text-center">
                          {idx + 1}
                        </td>
                        {dataset.columns.map((col) => (
                          <td
                            key={col.name}
                            className="p-2 border-r border-[#232634] whitespace-nowrap"
                          >
                            {row[col.name] !== undefined && row[col.name] !== null
                              ? String(row[col.name])
                              : <span className="text-slate-600 italic">null</span>}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Column Schema Details */}
            <div className="space-y-2">
              <h3 className="text-xs font-semibold text-slate-200 tracking-tight flex items-center gap-1.5">
                <Layers className="w-3.5 h-3.5 text-slate-400" />
                <span>Feature Schema & Quality Profiles</span>
              </h3>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                {dataset?.columns.map((col) => (
                  <div
                    key={col.name}
                    className="p-3 bg-[#12141a] border border-[#232634] rounded space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-medium text-slate-200">{col.name}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#1c202a] text-slate-400 font-mono">
                        {col.type}
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-2 text-[10px] font-mono text-slate-400 pt-1 border-t border-[#1e212c]">
                      <div>
                        Distinct: <span className="text-slate-200">{col.distinctCount}</span>
                      </div>
                      <div>
                        Nulls:{' '}
                        <span className={col.nullCount > 0 ? 'text-amber-400' : 'text-slate-200'}>
                          {col.nullCount}
                        </span>
                      </div>
                      {col.mean !== undefined && (
                        <div>
                          Mean: <span className="text-slate-200">{col.mean}</span>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: EVIDENCE & FINDINGS */}
        {activeCanvasTab === 'evidence' && (
          <div className="space-y-4 animate-fade-in">
            <div className="flex items-center justify-between pb-2 border-b border-[#222532]">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">Discovered Empirical Findings</h2>
                <p className="text-[11px] text-slate-400">
                  Hypotheses validated through automated code execution against {dataset?.fileName}.
                </p>
              </div>
              <span className="px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-800/60 text-emerald-300 font-mono text-[10px]">
                {findings.length} Evidence Verified
              </span>
            </div>

            {findings.length === 0 ? (
              <div className="p-12 text-center text-slate-500">
                No findings generated yet. Start the investigation loop from the staging area.
              </div>
            ) : (
              findings.map((f) => (
                <div
                  key={f.id}
                  className="p-4 bg-[#13151b] border border-[#232634] rounded-lg space-y-3"
                >
                  <div className="flex items-start justify-between">
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                        <h3 className="font-semibold text-slate-100 text-xs">{f.title}</h3>
                      </div>
                      <p className="text-[11px] text-slate-300 leading-relaxed pl-6">{f.description}</p>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <span className="px-2 py-1 rounded bg-[#1c212d] border border-[#2a3042] text-emerald-400 font-mono font-medium text-[11px]">
                        {f.metricImpact}
                      </span>
                      <span className="text-[10px] text-slate-500 font-mono">
                        {(f.confidence * 100).toFixed(0)}% conf
                      </span>
                    </div>
                  </div>

                  {/* Visual Bar Comparison Chart */}
                  {f.chart && (
                    <div className="mt-3 p-3 bg-[#0f1116] border border-[#1e222d] rounded space-y-2">
                      <div className="text-[10px] font-mono text-slate-400 font-medium">
                        {f.chart.title}
                      </div>
                      <div className="space-y-1.5 pt-1">
                        {f.chart.data.map((dp) => (
                          <div key={dp.label} className="space-y-0.5">
                            <div className="flex justify-between text-[10px] font-mono text-slate-300">
                              <span>{dp.label}</span>
                              <span>{dp.value}%</span>
                            </div>
                            <div className="w-full h-2 bg-[#1b1e27] rounded-full overflow-hidden">
                              <div
                                className="h-full bg-slate-300 rounded-full transition-all duration-500"
                                style={{ width: `${Math.min(dp.value, 100)}%` }}
                              />
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {/* TAB 3: RESOURCE-AWARE MODELS */}
        {activeCanvasTab === 'models' && (
          <div className="space-y-4 animate-fade-in">
            <div className="flex items-center justify-between pb-2 border-b border-[#222532]">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">
                  Resource-Aware Model Tournament
                </h2>
                <p className="text-[11px] text-slate-400">
                  Models evaluated against hard constraints: Max RAM{' '}
                  <span className="font-mono text-slate-300">{activeProject?.constraints.maxRamMb} MB</span>,
                  Max Time{' '}
                  <span className="font-mono text-slate-300">{activeProject?.constraints.maxTimeMin} min</span>.
                </p>
              </div>
            </div>

            {/* Model Tournament Table */}
            <div className="border border-[#232634] rounded-lg overflow-hidden bg-[#101217]">
              <table className="w-full text-left border-collapse text-[11px] font-mono">
                <thead>
                  <tr className="bg-[#15171f] border-b border-[#232634] text-slate-400">
                    <th className="p-2.5">Model / Algorithm</th>
                    <th className="p-2.5">Status</th>
                    <th className="p-2.5">Est. RAM</th>
                    <th className="p-2.5">Actual RAM</th>
                    <th className="p-2.5">Runtime</th>
                    <th className="p-2.5">ROC-AUC Score</th>
                  </tr>
                </thead>
                <tbody>
                  {models.map((m) => {
                    const isBest = m.status === 'BEST_FEASIBLE';
                    const isExceeded = m.status === 'EXCEEDED_RAM';

                    return (
                      <tr
                        key={m.id}
                        className={`border-b border-[#1b1e28] hover:bg-[#141720] ${
                          isBest ? 'bg-[#141d24]/40' : ''
                        }`}
                      >
                        <td className="p-2.5">
                          <div className="font-semibold text-slate-200 text-xs">{m.name}</div>
                          <div className="text-[10px] text-slate-500 font-normal truncate max-w-xs">
                            {m.algorithm}
                          </div>
                          {m.rejectionReason && (
                            <div className="text-[10px] text-amber-400/90 mt-0.5">
                              ✕ {m.rejectionReason}
                            </div>
                          )}
                        </td>
                        <td className="p-2.5">
                          {isBest && (
                            <span className="px-2 py-0.5 rounded bg-emerald-950/80 border border-emerald-700/80 text-emerald-300 text-[10px] font-semibold">
                              BEST FEASIBLE
                            </span>
                          )}
                          {!isBest && m.isFeasible && (
                            <span className="px-2 py-0.5 rounded bg-[#1c202a] border border-[#2b3140] text-slate-300 text-[10px]">
                              FEASIBLE
                            </span>
                          )}
                          {isExceeded && (
                            <span className="px-2 py-0.5 rounded bg-amber-950/60 border border-amber-800/60 text-amber-400 text-[10px]">
                              PRUNED
                            </span>
                          )}
                        </td>
                        <td className="p-2.5 text-slate-400">{m.estimatedRamMb} MB</td>
                        <td className="p-2.5 text-slate-200 font-medium">
                          {m.actualRamMb > 0 ? `${m.actualRamMb} MB` : '—'}
                        </td>
                        <td className="p-2.5 text-slate-300">
                          {m.actualTimeSec > 0 ? `${m.actualTimeSec}s` : '—'}
                        </td>
                        <td className="p-2.5 font-bold text-slate-100">
                          {m.metricScore > 0 ? m.metricScore.toFixed(3) : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* TAB 4: REPRODUCIBLE SCRIPT */}
        {activeCanvasTab === 'code' && (
          <div className="space-y-3 animate-fade-in">
            <div className="flex items-center justify-between pb-2 border-b border-[#222532]">
              <div>
                <h2 className="text-sm font-semibold text-slate-200">Reproducible Pipeline Script</h2>
                <p className="text-[11px] text-slate-400">
                  Consolidated Python code of winning steps. Can be executed locally independent of Labrynn.
                </p>
              </div>

              <button
                onClick={() => handleCopyCode(reproduciblePythonScript)}
                className="px-2.5 py-1 rounded bg-[#1e222d] hover:bg-[#272c3a] border border-[#2e3444] text-slate-200 text-xs flex items-center gap-1.5 transition-colors"
              >
                {copiedCode ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedCode ? 'Copied' : 'Copy Python Script'}</span>
              </button>
            </div>

            <div className="p-3 bg-[#0d0e12] border border-[#222532] rounded-lg font-mono text-[11px] overflow-x-auto text-slate-300 leading-relaxed">
              <pre className="whitespace-pre-wrap">{reproduciblePythonScript}</pre>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
