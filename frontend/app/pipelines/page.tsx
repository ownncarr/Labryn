'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { Pause, Play, RotateCcw, Square } from 'lucide-react';

import SavedPipelineGraph from '@/components/workspace/SavedPipelineGraph';
import {
  controlPipelineAPI, fetchPipelineRunsAPI, fetchProjectPipelinesAPI,
  fetchProjectSourcesAPI, pipelineFailure, pipelineResults, startPipelineAPI,
  type PipelineRun, type ProjectSource, type SavedPipeline,
} from '@/lib/api';
import { useLabryn } from '@/lib/store';

type ResultTab = 'logs' | 'output' | 'issues';

export default function PipelinesPage() {
  const { activeProject } = useLabryn();
  const projectId = activeProject?.id || '';
  const [pipelines, setPipelines] = useState<SavedPipeline[]>([]);
  const [pipelineId, setPipelineId] = useState('');
  const [sources, setSources] = useState<ProjectSource[]>([]);
  const [datasetPath, setDatasetPath] = useState('');
  const [run, setRun] = useState<PipelineRun | null>(null);
  const [tab, setTab] = useState<ResultTab>('logs');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [requested, setRequested] = useState<'running' | 'paused' | 'stopped'>('running');

  useEffect(() => {
    let current = true;
    setPipelines([]);
    setPipelineId('');
    setSources([]);
    setDatasetPath('');
    setRun(null);
    setError('');
    if (!projectId) return;
    Promise.all([fetchProjectPipelinesAPI(projectId), fetchProjectSourcesAPI(projectId)])
      .then(([listing, files]) => {
        if (!current) return;
        setPipelines(listing.rows);
        setPipelineId(listing.rows[0]?.pipelineId || '');
        setSources(files);
        setDatasetPath(files.find((file) => file.attached)?.path || files.find((file) => /\.(csv|tsv|parquet|xlsx?)$/i.test(file.name))?.path || '');
        if (listing.error) setError(listing.error);
      })
      .catch((reason) => { if (current) setError(String(reason)); });
    return () => { current = false; };
  }, [projectId]);

  const pipeline = pipelines.find((entry) => entry.pipelineId === pipelineId);
  const refresh = useCallback(async () => {
    if (!pipelineId) return;
    const listing = await fetchPipelineRunsAPI(pipelineId);
    setRun(listing.rows[0] || null);
    if (listing.error) setError(listing.error);
  }, [pipelineId]);

  useEffect(() => {
    setRun(null);
    setRequested('running');
    if (!pipelineId) return;
    void refresh();
  }, [pipelineId, refresh]);

  useEffect(() => {
    if (!run || !['running', 'paused'].includes(run.status)) return;
    const timer = window.setInterval(() => { void refresh(); }, 1000);
    return () => window.clearInterval(timer);
  }, [run?.status, run?.runId, refresh]);

  const execute = async () => {
    if (!pipeline || !Array.isArray(pipeline.steps) || !pipeline.steps.length || busy) return;
    setBusy(true);
    setError('');
    try {
      const started = await startPipelineAPI(pipeline.pipelineId, {
        projectId, version: pipeline.version, ...(datasetPath ? { datasetPath } : {}),
      });
      setRun(started);
      setRequested('running');
      setTab('logs');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally { setBusy(false); }
  };

  const control = async (action: 'pause' | 'resume' | 'stop') => {
    if (!pipeline || !run || busy) return;
    setBusy(true);
    setError('');
    try {
      await controlPipelineAPI(pipeline.pipelineId, run.runId, action);
      setRequested(action === 'resume' ? 'running' : action === 'pause' ? 'paused' : 'stopped');
      await refresh();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally { setBusy(false); }
  };

  const results = run ? pipelineResults(run) : [];
  const issueRows = useMemo(() => results.filter((step) => !step.ok), [results]);
  const outputRows = results.flatMap((step) => {
    const measured = Object.entries(step.resultValues || {}).map(([key, value]) => ({ step, key, value: String(value) }));
    const files = (step.artifacts || []).map((path) => ({ step, key: 'File', value: path }));
    if (measured.length || files.length || step.output === undefined) return [...measured, ...files];
    const summary = typeof step.output === 'string' ? step.output : JSON.stringify(step.output);
    return [{ step, key: 'Result', value: summary?.slice(0, 800) || 'No output recorded' }];
  });
  const running = run?.status === 'running' || run?.status === 'paused';
  const paused = requested === 'paused' || run?.status === 'paused';
  const hasSteps = Array.isArray(pipeline?.steps) && pipeline.steps.length > 0;
  const needsDataset = !!pipeline?.steps?.some((step) => step.bindings?.length);

  return (
    <main className="flex h-[calc(100dvh-4rem)] min-h-0 w-full gap-3 overflow-hidden p-3 text-[var(--text-primary)]">
      <aside className="pane flex w-64 shrink-0 flex-col overflow-hidden max-md:w-44">
        <div className="pane-header flex items-center justify-between">
          <span className="t-xs font-semibold uppercase tracking-wider">Saved pipelines</span>
          <span className="t-2xs text-[var(--text-muted)]">{pipelines.length}</span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {!projectId && <p className="p-3 t-sm text-[var(--text-muted)]">Select a project to see its pipelines.</p>}
          {projectId && !pipelines.length && <p className="p-3 t-sm text-[var(--text-muted)]">No pipelines saved in this project.</p>}
          {pipelines.map((entry) => (
            <button key={entry.pipelineId} type="button" onClick={() => setPipelineId(entry.pipelineId)}
              className={`mb-1 w-full rounded-xl px-3 py-3 text-left t-sm transition-colors ${entry.pipelineId === pipelineId ? 'bg-white/10 text-white' : 'text-[var(--text-muted)] hover:bg-white/5'}`}>
              <span className="block truncate font-medium">{entry.name}</span>
              <span className="mt-1 block t-2xs opacity-70">v{entry.version} · {entry.steps?.length ?? 0} nodes</span>
            </button>
          ))}
        </div>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col gap-3 overflow-hidden">
        <div className="pane flex min-h-0 flex-[1_1_52%] flex-col overflow-hidden">
          <div className="pane-header flex min-h-12 flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <span className="block truncate t-sm font-semibold">{pipeline?.name || 'Select a pipeline'}</span>
              {run && <span className="t-2xs text-[var(--text-muted)]">{run.status} · {run.stepsRun || 0}/{run.stepsTotal || pipeline?.steps?.length || 0} steps</span>}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" disabled={!hasSteps || busy || running || (needsDataset && !datasetPath)} onClick={() => void execute()} className="rounded-lg bg-amber-400 px-3 py-1.5 t-sm font-semibold text-black disabled:opacity-40"><Play className="mr-1 inline h-3.5 w-3.5" />Run</button>
              <button type="button" disabled={!running || busy || requested === 'stopped'} onClick={() => void control(paused ? 'resume' : 'pause')} className="rounded-lg border border-white/15 px-3 py-1.5 t-sm disabled:opacity-40">{paused ? <Play className="mr-1 inline h-3.5 w-3.5" /> : <Pause className="mr-1 inline h-3.5 w-3.5" />}{paused ? 'Resume' : 'Pause'}</button>
              <button type="button" disabled={!running || busy || requested === 'stopped'} onClick={() => void control('stop')} className="rounded-lg border border-white/15 px-3 py-1.5 t-sm disabled:opacity-40"><Square className="mr-1 inline h-3.5 w-3.5" />Stop</button>
              <button type="button" disabled={!hasSteps || busy || running || (needsDataset && !datasetPath)} onClick={() => void execute()} className="rounded-lg border border-white/15 px-3 py-1.5 t-sm disabled:opacity-40"><RotateCcw className="mr-1 inline h-3.5 w-3.5" />Restart</button>
            </div>
          </div>
          {hasSteps && pipeline ? <SavedPipelineGraph pipeline={pipeline} fill /> : <div className="flex flex-1 items-center justify-center t-sm text-[var(--text-muted)]">{pipeline ? 'This pipeline has no executable graph.' : 'Choose a saved pipeline.'}</div>}
          {pipeline && <div className="flex items-center gap-3 border-t border-white/10 px-4 py-2 t-xs">
            <label htmlFor="pipeline-dataset" className="shrink-0 text-[var(--text-muted)]">Input data</label>
            <select id="pipeline-dataset" value={datasetPath} onChange={(event) => setDatasetPath(event.target.value)} disabled={running} className="min-w-0 max-w-md flex-1 rounded-lg bg-black/35 px-2 py-1.5">
              <option value="">{needsDataset ? 'Choose a dataset' : 'No seed file — source nodes provide data'}</option>
              {sources.filter((file) => /\.(csv|tsv|parquet|xlsx?|json)$/i.test(file.name)).map((file) => <option key={file.path} value={file.path}>{file.name}</option>)}
            </select>
            <span className="text-[var(--text-muted)]">Pause and stop take effect after the current node.</span>
          </div>}
        </div>

        <div className="pane flex min-h-0 flex-[1_1_48%] flex-col overflow-hidden">
          <div className="pane-header flex items-center gap-1">
            {(['logs', 'output', 'issues'] as const).map((name) => <button key={name} type="button" onClick={() => setTab(name)} className={`rounded-lg px-3 py-1.5 t-sm capitalize ${tab === name ? 'bg-white/10 text-white' : 'text-[var(--text-muted)] hover:bg-white/5'}`}>{name}{name === 'issues' && issueRows.length > 0 ? ` (${issueRows.length})` : ''}</button>)}
          </div>
          <div className="min-h-0 flex-1 overflow-auto p-3">
            {error && <p role="alert" className="mb-3 rounded-lg border border-amber-400/30 bg-amber-400/10 p-3 t-sm text-amber-200">{error}</p>}
            {!run && <p className="p-3 t-sm text-[var(--text-muted)]">Run this pipeline to see its {tab}.</p>}
            {run && tab === 'logs' && <table className="w-full table-fixed text-left t-sm"><thead><tr className="text-[var(--text-muted)]"><th className="w-16 p-2">#</th><th className="p-2">Node</th><th className="w-24 p-2">Status</th><th className="w-24 p-2">Time</th></tr></thead><tbody>{results.map((step) => <tr key={step.index} className="border-t border-white/10"><td className="p-2">{step.index + 1}</td><td className="truncate p-2">{step.label || step.capability}</td><td className="p-2">{step.ok ? 'Done' : 'Failed'}</td><td className="p-2">{step.durationSec === undefined ? '—' : `${step.durationSec}s`}</td></tr>)}</tbody></table>}
            {run && tab === 'output' && <>{outputRows.length > 0 ? <table className="w-full table-fixed text-left t-sm"><thead><tr className="text-[var(--text-muted)]"><th className="w-1/4 p-2">Node</th><th className="w-1/4 p-2">Output</th><th className="p-2">Recorded value</th></tr></thead><tbody>{outputRows.map(({ step, key, value }, index) => <tr key={`${step.index}:${key}:${index}`} className="border-t border-white/10"><td className="break-words p-2">{step.label || step.capability}</td><td className="break-words p-2">{key}</td><td className="break-all p-2 font-mono">{value}</td></tr>)}</tbody></table> : <p className="p-3 t-sm text-[var(--text-muted)]">No output recorded yet.</p>}</>}
            {run && tab === 'issues' && <>{issueRows.length || pipelineFailure(run) ? <table className="w-full table-fixed text-left t-sm"><thead><tr className="text-[var(--text-muted)]"><th className="w-1/4 p-2">Node</th><th className="p-2">Issue</th><th className="w-1/3 p-2">What to do</th></tr></thead><tbody>{issueRows.map((step) => <tr key={step.index} className="border-t border-white/10"><td className="break-words p-2">{step.label || step.capability}</td><td className="break-words p-2">{step.error}</td><td className="break-words p-2">{step.remediation || 'Review this node in Design.'}</td></tr>)}{!issueRows.length && pipelineFailure(run) && <tr className="border-t border-white/10"><td className="p-2">Run</td><td className="break-words p-2">{pipelineFailure(run)?.error}</td><td className="p-2">Review the server log.</td></tr>}</tbody></table> : <p className="p-3 t-sm text-[var(--text-muted)]">No execution issues recorded.</p>}</>}
          </div>
        </div>
      </section>
    </main>
  );
}
