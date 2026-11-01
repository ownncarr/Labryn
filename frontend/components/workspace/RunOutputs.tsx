'use client';

import React, { useEffect, useState } from 'react';
import Image from 'next/image';

import { DataTable, parseTable, type Parsed } from '@/components/workspace/DataTable';
import { BACKEND, fetchWorkspaceFileAPI, type WorkspaceFile } from '@/lib/api';
import { useLabryn } from '@/lib/store';

export const RunOutputs: React.FC<{
  projectId: string;
  runId: string;
  files: WorkspaceFile[];
}> = ({ projectId, runId, files }) => {
  const { openFile } = useLabryn();
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [table, setTable] = useState<{ path: string; data: Parsed } | null>(null);
  const visible = files.filter((file) => /\.(png|csv|tsv)$/i.test(file.name)).slice(0, 12);
  const selected = visible[Math.min(selectedIndex, visible.length - 1)];
  const selectedName = selected?.name ?? '';
  const tablePath = selected && /\.(csv|tsv)$/i.test(selectedName) && selected.size <= 100_000
    ? selected.path : null;

  useEffect(() => {
    if (!tablePath) return;
    let cancelled = false;
    fetchWorkspaceFileAPI(projectId, tablePath)
      .then((result) => {
        const data = parseTable(result.content, selectedName);
        if (!cancelled && data) setTable({ path: tablePath, data });
      })
      .catch(() => { if (!cancelled) setTable(null); });
    return () => { cancelled = true; };
  }, [projectId, tablePath, selectedName]);

  if (!selected) return null;

  return (
    <section className="card min-w-0 overflow-hidden" aria-label="Run outputs">
      <div className="pane-header flex min-w-0 flex-wrap items-center justify-between gap-2">
        <span className="t-md font-medium text-[var(--text-primary)]">Run outputs</span>
        <span className="t-2xs font-mono text-[var(--text-faint)]">{runId} · {files.length} files</span>
      </div>
      <div className="flex flex-wrap gap-1 border-b border-[var(--border)] p-2" role="tablist" aria-label="Run figures and tables">
        {visible.map((file, index) => (
          <button
            key={file.path}
            type="button"
            role="tab"
            aria-selected={index === selectedIndex}
            onClick={() => setSelectedIndex(index)}
            className={`t-xs max-w-full truncate rounded-[var(--radius)] px-2 py-1.5 ${
              index === selectedIndex
                ? 'bg-[var(--surface-3)] text-[var(--text-primary)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            }`}
            title={file.name}
          >
            {file.name}
          </button>
        ))}
      </div>
      <div role="tabpanel" className="min-w-0">
        {selected.name.toLowerCase().endsWith('.png') ? (
          <div className="relative h-72 min-w-0 bg-white sm:h-96">
            <Image
              unoptimized
              fill
              sizes="100vw"
              src={`${BACKEND}/api/workspace/${projectId}/plot?path=${encodeURIComponent(selected.path)}`}
              alt={selected.name.replace(/\.png$/i, '').replace(/[_-]/g, ' ')}
              className="object-contain p-3"
            />
          </div>
        ) : table?.path === selected.path ? (
          <div className="max-h-80 min-w-0 overflow-auto">
            <DataTable data={table.data} name={selected.name} />
          </div>
        ) : (
          <p className="t-sm p-3 text-[var(--text-muted)]">Open the file to inspect its full contents.</p>
        )}
      </div>
      <div className="flex min-w-0 items-center justify-between gap-2 px-3 py-2">
        <p className="t-2xs min-w-0 text-[var(--text-muted)]">
          Saved by this run; check its caveats before relying on these outputs.
        </p>
        <button
          type="button"
          onClick={() => openFile({ path: selected.path, name: selected.name })}
          className="t-xs shrink-0 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
        >
          Open file
        </button>
      </div>
      {files.length > visible.length && (
        <p className="t-2xs px-3 pb-2 text-[var(--text-muted)]">
          {files.length - visible.length} more outputs are available in the workspace rail.
        </p>
      )}
    </section>
  );
};
