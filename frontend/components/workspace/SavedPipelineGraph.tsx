'use client';

import { useMemo, useState } from 'react';

import GraphCanvas from '@/components/workspace/GraphCanvas';
import type { SavedPipeline } from '@/lib/api';
import type { GraphEnvelope, GraphNode } from '@/lib/graph';

export default function SavedPipelineGraph({ pipeline, fill = false }: { pipeline: SavedPipeline; fill?: boolean }) {
  const [selected, setSelected] = useState<string | null>(null);
  const steps = pipeline.steps ?? [];
  const hasRecordedLinks = steps.some((step) => step.needs?.length);
  const data = useMemo<GraphEnvelope>(() => {
    const ids = new Set(steps.map((step) => step.nodeId).filter(Boolean));
    const nodes: GraphNode[] = steps.map((step, index) => ({
      id: step.nodeId || `step-${index + 1}`,
      kind: step.nodeKind || 'step',
      title: step.label || step.capability || `Step ${index + 1}`,
      capability: step.capability || '',
      needs: (step.needs || []).filter((need) => ids.has(need)),
      credentials: [],
      ownInput: false,
      note: '',
      argNames: [],
      binding: step.bindings?.[0] || null,
      datasetArg: null,
      pinnedInput: false,
      ownInputEffective: false,
    }));
    const dependedOn = new Set(nodes.flatMap((node) => node.needs));
    return {
      projectId: pipeline.projectId,
      revision: `${pipeline.pipelineId}:${pipeline.version}`,
      graph: {
        name: pipeline.name,
        objective: '',
        nodes,
        relationships: [],
        entryNodes: nodes.filter((node) => node.needs.length === 0).map((node) => node.id),
        terminalNodes: nodes.filter((node) => !dependedOn.has(node.id)).map((node) => node.id),
      },
      problems: [],
      ready: true,
      readOnly: [],
      describe: '',
      config: { settings: {}, unenforced: {}, enforced: [], modes: [], describe: '' },
      kinds: {},
    };
  }, [pipeline, steps]);

  const active = data.graph.nodes.find((node) => node.id === selected);
  return (
    <div className={fill ? 'flex min-h-0 flex-1 flex-col overflow-hidden' : 'pane overflow-hidden'}>
      <div className="pane-header flex items-center justify-between gap-2">
        <span className="t-sm font-medium text-[var(--text-primary)]">Execution graph</span>
        <span className="t-2xs text-[var(--text-faint)]">
          {hasRecordedLinks
            ? 'Arrows are recorded input dependencies'
            : 'Steps are recorded; no input dependencies were saved'}
        </span>
      </div>
      <div className={fill ? 'min-h-0 flex-1' : 'h-72 min-h-0'}><GraphCanvas data={data} selected={selected} onSelect={setSelected} connectingFrom={null} zoom={1} /></div>
      {active && (
        <div className="border-t border-[var(--line-faint)] px-3 py-2">
          <div className="t-sm text-[var(--text-primary)]">{active.title}</div>
          <div className="t-2xs mt-1 font-mono text-[var(--text-muted)]">
            {active.capability} · {active.needs.length ? `reads ${active.needs.join(', ')}` : 'entry node'}
          </div>
        </div>
      )}
    </div>
  );
}
