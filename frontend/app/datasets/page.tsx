'use client';

import React, { useState, useRef, useEffect } from 'react';
import Link from 'next/link';
import Papa from 'papaparse';
import {
  Database,
  UploadCloud,
  Table2,
  Layers,
  ArrowRight,
  FileSpreadsheet,
  AlertCircle,
  X,
  Flame,
  Globe2,
} from 'lucide-react';
import { AutonomousDataFoundry } from '@/components/datasets/AutonomousDataFoundry';

interface ParsedColumn {
  name: string;
  type: string;
  nulls: number;
  distinct: number;
}

export default function DatasetsPage() {
  const [activeTab, setActiveTab] = useState<'upload' | 'connect' | 'foundry'>('upload');
  const [parsedFile, setParsedFile] = useState<{
    name: string;
    size: number;
    rows: any[];
    columns: ParsedColumn[];
  } | null>(null);
  const [targetColumn, setTargetColumn] = useState<string | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      if (params.get('tab') === 'foundry') {
        setActiveTab('foundry');
      }
    }
  }, []);

  const processCsvText = (text: string, fileName: string, fileSize: number) => {
    setErrorMsg(null);
    Papa.parse(text, {
      header: true,
      dynamicTyping: true,
      skipEmptyLines: true,
      complete: (results) => {
        if (results.data && results.data.length > 0) {
          const rawRows = results.data as Record<string, any>[];
          const colNames = Object.keys(rawRows[0] || {});

          const cols: ParsedColumn[] = colNames.map((name) => {
            let nullCount = 0;
            const distinctSet = new Set<string>();

            rawRows.forEach((r) => {
              const v = r[name];
              if (v === null || v === undefined || v === '') {
                nullCount++;
              } else {
                distinctSet.add(String(v));
              }
            });

            // Inferred simple type
            const nonNullValues = rawRows.map((r) => r[name]).filter((v) => v !== null && v !== undefined && v !== '');
            const numericValues = nonNullValues.filter((v) => !isNaN(Number(v)));
            const isNum = numericValues.length / (nonNullValues.length || 1) > 0.85;

            return {
              name,
              type: isNum ? 'numeric' : distinctSet.size <= 3 ? 'categorical' : 'text',
              nulls: nullCount,
              distinct: distinctSet.size,
            };
          });

          setParsedFile({
            name: fileName,
            size: fileSize,
            rows: rawRows.slice(0, 10),
            columns: cols,
          });

          // Set default target if found
          const candidate = cols.find((c) =>
            ['target', 'churn', 'label', 'status', 'outcome', 'converted'].includes(c.name.toLowerCase())
          );
          if (candidate) setTargetColumn(candidate.name);
        } else {
          setErrorMsg('No readable rows found in the uploaded file.');
        }
      },
      error: (err: Error) => {
        setErrorMsg(`Failed to parse CSV: ${err.message}`);
      },
    });
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (event) => {
      const text = event.target?.result as string;
      processCsvText(text, file.name, file.size);
    };
    reader.readAsText(file);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (event) => {
      const text = event.target?.result as string;
      processCsvText(text, file.name, file.size);
    };
    reader.readAsText(file);
  };

  return (
    <div className="h-full w-full overflow-y-auto p-6 flex flex-col items-center select-text text-xs">
      <div className="w-full max-w-5xl space-y-6 animate-fade-in">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#222532] pb-4">
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-slate-100">
              Dataset Ingestion &amp; Feature Schema
            </h1>
            <p className="text-[11px] text-slate-400">
              Attach data sources, inspect schema distributions, or autonomously synthesize datasets from world knowledge.
            </p>
          </div>

          <Link
            href="/analysis"
            className="px-4 py-2 rounded bg-slate-200 hover:bg-white text-slate-900 font-medium text-xs flex items-center gap-1.5 transition-colors shadow"
          >
            <span>Proceed to Analysis</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        {/* Ingestion Dropzone & Connector & Data Foundry Tabs */}
        <div className="p-4 bg-[#12141a] border border-[#222532] rounded-lg space-y-4">
          <div className="flex items-center justify-between border-b border-[#1c1f2b] pb-2">
            <div className="flex items-center gap-2">
              <button
                onClick={() => setActiveTab('upload')}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
                  activeTab === 'upload'
                    ? 'bg-[#1e222d] text-slate-100 border border-[#2e3444]'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <UploadCloud className="w-3.5 h-3.5" />
                <span>Upload File</span>
              </button>
              <button
                onClick={() => setActiveTab('foundry')}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
                  activeTab === 'foundry'
                    ? 'bg-amber-950/80 text-amber-200 border border-amber-700/80 shadow-sm'
                    : 'text-slate-400 hover:text-amber-300'
                }`}
              >
                <Flame className="w-3.5 h-3.5 text-amber-400" />
                <span>Autonomous Synthesis (Data Foundry)</span>
                <span className="text-[9px] px-1.5 py-0.2 rounded bg-amber-500/20 text-amber-300 font-mono font-semibold">
                  NEW
                </span>
              </button>
              <button
                onClick={() => setActiveTab('connect')}
                className={`px-3 py-1.5 rounded text-xs font-medium transition-colors flex items-center gap-1.5 ${
                  activeTab === 'connect'
                    ? 'bg-[#1e222d] text-slate-100 border border-[#2e3444]'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                <Database className="w-3.5 h-3.5" />
                <span>Database Connection</span>
              </button>
            </div>
            <span className="text-[10px] text-slate-500 font-mono">
              {activeTab === 'foundry' ? 'SEC EDGAR • FRED • Registries' : 'Max Upload: 2.0 GB'}
            </span>
          </div>

          {activeTab === 'upload' ? (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              onClick={() => fileInputRef.current?.click()}
              className={`border-2 border-dashed rounded-lg p-7 text-center cursor-pointer transition-colors ${
                dragActive
                  ? 'border-slate-300 bg-[#161924]'
                  : 'border-[#262938] hover:border-[#3a4055] bg-[#151821]'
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
                <div className="w-10 h-10 rounded-full bg-[#1e222e] border border-[#2b3142] flex items-center justify-center text-slate-300">
                  <UploadCloud className="w-5 h-5" />
                </div>
                <div className="text-xs font-medium text-slate-200">
                  Drag and drop local dataset here, or <span className="underline underline-offset-2">browse filesystem</span>
                </div>
                <div className="text-[10px] text-slate-500 font-mono">
                  Supported: CSV, Parquet, SQLite, JSONL (Evaluated locally with zero telemetry leakage)
                </div>
              </div>
            </div>
          ) : activeTab === 'connect' ? (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 font-medium mb-1">Database Type</label>
                <select className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 outline-hidden">
                  <option>PostgreSQL Database</option>
                  <option>Snowflake Data Warehouse</option>
                  <option>Google BigQuery</option>
                  <option>Amazon Redshift</option>
                </select>
              </div>
              <div>
                <label className="block text-slate-400 font-medium mb-1">Connection URI / DSN</label>
                <input
                  type="password"
                  placeholder="postgresql://user:password@localhost:5432/analytics"
                  className="w-full bg-[#161821] border border-[#272b3a] rounded p-2 text-slate-200 font-mono outline-hidden placeholder:text-slate-600"
                />
              </div>
            </div>
          ) : (
            <AutonomousDataFoundry
              onDatasetReady={(profile) => {
                if (profile.previewRows && profile.previewRows.length > 0) {
                  setParsedFile({
                    name: profile.fileName,
                    size: profile.fileSize,
                    rows: profile.previewRows,
                    columns: profile.columns.map((c) => ({
                      name: c.name,
                      type: c.type,
                      nulls: c.nullCount,
                      distinct: c.distinctCount,
                    })),
                  });
                  if (profile.targetCandidate) {
                    setTargetColumn(profile.targetCandidate);
                  }
                }
              }}
            />
          )}

          {errorMsg && (
            <div className="p-3 bg-red-950/40 border border-red-900/60 rounded text-red-300 text-xs flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}
        </div>

        {/* Dataset Preview or Clean Empty State */}
        {parsedFile ? (
          <div className="space-y-6 animate-fade-in">
            {/* Stats Bar */}
            <div className="grid grid-cols-4 gap-3">
              <div className="p-3 bg-[#12141a] border border-[#222532] rounded">
                <div className="text-[11px] text-slate-400">File Ingested</div>
                <div className="text-sm font-semibold font-mono text-slate-100 mt-0.5 truncate">{parsedFile.name}</div>
              </div>
              <div className="p-3 bg-[#12141a] border border-[#222532] rounded">
                <div className="text-[11px] text-slate-400">Sample Records</div>
                <div className="text-base font-semibold font-mono text-slate-100 mt-0.5">{parsedFile.rows.length}</div>
              </div>
              <div className="p-3 bg-[#12141a] border border-[#222532] rounded">
                <div className="text-[11px] text-slate-400">Features Detected</div>
                <div className="text-base font-semibold font-mono text-slate-100 mt-0.5">{parsedFile.columns.length}</div>
              </div>
              <div className="p-3 bg-[#12141a] border border-[#222532] rounded">
                <div className="text-[11px] text-slate-400">Target Column</div>
                <div className="text-sm font-semibold font-mono text-indigo-300 mt-0.5 truncate">
                  {targetColumn || 'Not designated'}
                </div>
              </div>
            </div>

            {/* Dynamic Table Preview */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5 font-semibold text-slate-200 text-xs">
                  <Table2 className="w-3.5 h-3.5 text-slate-400" />
                  <span>Tabular Data Sample</span>
                </div>
                <button
                  onClick={() => setParsedFile(null)}
                  className="text-slate-400 hover:text-slate-200 text-[11px] flex items-center gap-1"
                >
                  <X className="w-3 h-3" />
                  <span>Clear Dataset</span>
                </button>
              </div>

              <div className="border border-[#222532] rounded-lg overflow-x-auto bg-[#101217]">
                <table className="w-full text-left border-collapse font-mono text-[11px]">
                  <thead>
                    <tr className="bg-[#15171f] border-b border-[#222532] text-slate-400">
                      <th className="p-2 border-r border-[#222532] text-slate-600 w-10">#</th>
                      {parsedFile.columns.map((c) => (
                        <th key={c.name} className="p-2 border-r border-[#222532] whitespace-nowrap">
                          <div className="flex items-center gap-1.5 text-slate-200">
                            <span>{c.name}</span>
                            {c.name === targetColumn && (
                              <span className="text-[8px] bg-indigo-500/20 text-indigo-300 px-1 rounded font-semibold">
                                TARGET
                              </span>
                            )}
                          </div>
                          <span className="text-[9px] text-slate-500 font-normal">({c.type})</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {parsedFile.rows.map((r, i) => (
                      <tr key={i} className="border-b border-[#1b1e28] hover:bg-[#141720] text-slate-300">
                        <td className="p-2 border-r border-[#222532] text-slate-600 text-center">{i + 1}</td>
                        {parsedFile.columns.map((c) => (
                          <td key={c.name} className="p-2 border-r border-[#222532] whitespace-nowrap">
                            {r[c.name] !== undefined && r[c.name] !== null ? String(r[c.name]) : '—'}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Feature Schema & Target Selector */}
            <div className="space-y-2">
              <div className="font-semibold text-slate-200 text-xs">Feature Schema &amp; Target Variable</div>
              <div className="border border-[#222532] rounded-lg overflow-hidden bg-[#101217]">
                <table className="w-full text-left border-collapse text-[11px] font-mono">
                  <thead>
                    <tr className="bg-[#15171f] border-b border-[#222532] text-slate-400">
                      <th className="p-2.5">Feature Name</th>
                      <th className="p-2.5">Inferred Type</th>
                      <th className="p-2.5">Missing Values</th>
                      <th className="p-2.5">Cardinality</th>
                      <th className="p-2.5">Target Variable Designation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {parsedFile.columns.map((c) => (
                      <tr key={c.name} className="border-b border-[#1b1e28] hover:bg-[#141720]">
                        <td className="p-2.5 font-semibold text-slate-200">{c.name}</td>
                        <td className="p-2.5">
                          <span className="px-1.5 py-0.5 rounded bg-[#1c202a] text-slate-400 text-[10px]">
                            {c.type}
                          </span>
                        </td>
                        <td className="p-2.5">
                          {c.nulls > 0 ? (
                            <span className="text-amber-400">{c.nulls} nulls</span>
                          ) : (
                            <span className="text-slate-500">0 nulls</span>
                          )}
                        </td>
                        <td className="p-2.5 text-slate-400">{c.distinct} unique</td>
                        <td className="p-2.5">
                          <button
                            onClick={() => setTargetColumn(c.name)}
                            className={`px-2.5 py-1 rounded text-[10px] font-medium transition-colors ${
                              targetColumn === c.name
                                ? 'bg-indigo-950/80 border border-indigo-700/80 text-indigo-300'
                                : 'bg-[#161821] hover:bg-[#1f2330] border border-[#272b3a] text-slate-400 hover:text-slate-200'
                            }`}
                          >
                            {targetColumn === c.name ? '● Primary Target' : 'Designate as Target'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : activeTab === 'foundry' ? null : (
          /* Clean Empty State */
          <div className="border border-dashed border-[#262a38] rounded-xl p-12 text-center flex flex-col items-center justify-center space-y-3 bg-[#111319]">
            <div className="w-12 h-12 rounded-full bg-[#181b25] border border-[#272c3d] flex items-center justify-center text-slate-400">
              <Database className="w-6 h-6" />
            </div>
            <div className="space-y-1 max-w-sm">
              <div className="font-semibold text-slate-200 text-sm">No Dataset Attached</div>
              <p className="text-[11px] text-slate-400">
                Upload a dataset file (.csv, .parquet, .sqlite), connect to a database, or let Labrynn synthesize one from authoritative world data.
              </p>
              <div className="pt-2">
                <button
                  type="button"
                  onClick={() => setActiveTab('foundry')}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-amber-950/70 hover:bg-amber-900/70 border border-amber-700/60 text-amber-200 font-medium text-xs transition-colors"
                >
                  <Flame className="w-3.5 h-3.5 text-amber-400" />
                  <span>Synthesize with Autonomous Data Foundry</span>
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
