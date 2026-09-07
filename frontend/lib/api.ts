import { DatasetProfile, DynamicActionOption, Finding, ModelExperiment, OperationalConstraints } from '@/types/labryn';

// Use Next.js rewrite proxy or direct local backend
const API_BASE = '/api/backend';
const DIRECT_BACKEND = 'http://localhost:8000/api';

/**
 * Checks if the FastAPI backend is running and healthy.
 */
export async function checkBackendHealth(): Promise<boolean> {
  try {
    const res = await fetch('http://localhost:8000/health', { method: 'GET', signal: AbortSignal.timeout(1500) });
    return res.ok;
  } catch {
    return false;
  }
}

/**
 * Uploads a raw dataset file to the backend and receives full column profiling.
 */
export async function uploadDatasetToBackend(file: File, projectId?: string): Promise<DatasetProfile> {
  const formData = new FormData();
  formData.append('file', file);
  if (projectId) {
    formData.append('projectId', projectId);
  }

  const res = await fetch('http://localhost:8000/api/datasets/upload', {
    method: 'POST',
    body: formData,
  });

  if (!res.ok) {
    const err = await res.text();
    throw new Error(`Failed to upload dataset: ${err}`);
  }

  return res.json();
}

/**
 * Starts a new LangGraph research workflow.
 */
export async function startWorkflowAPI(params: {
  projectId?: string;
  objective: string;
  dataset?: DatasetProfile | null;
  constraints: OperationalConstraints;
  autonomyMode: string;
}): Promise<{ projectId: string; streamUrl: string }> {
  const res = await fetch('http://localhost:8000/api/workflows/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!res.ok) {
    throw new Error('Failed to start research workflow');
  }

  return res.json();
}

/**
 * Listens to real-time Server-Sent Events (SSE) streaming from the backend.
 */
export function connectWorkflowSSE(
  projectId: string,
  callbacks: {
    onStep?: (step: any) => void;
    onFinding?: (finding: Finding) => void;
    onActionOptions?: (options: DynamicActionOption[], models: ModelExperiment[]) => void;
    onComplete?: () => void;
    onError?: (err: any) => void;
  }
): () => void {
  const eventSource = new EventSource(`http://localhost:8000/api/workflows/${projectId}/stream`);

  eventSource.onmessage = (event) => {
    try {
      const payload = JSON.parse(event.data);
      const eventType = payload.event;
      const data = payload.data;

      if (eventType === 'step_created' && callbacks.onStep) {
        callbacks.onStep(data.step);
      } else if (eventType === 'finding_added' && callbacks.onFinding) {
        callbacks.onFinding(data.finding);
      } else if (eventType === 'action_options_ready' && callbacks.onActionOptions) {
        callbacks.onActionOptions(data.actionOptions, data.models || []);
      } else if (eventType === 'workflow_completed' && callbacks.onComplete) {
        callbacks.onComplete();
      } else if (eventType === 'error' && callbacks.onError) {
        callbacks.onError(data.message);
      }
    } catch (e) {
      console.error('Failed to parse SSE event:', e);
    }
  };

  eventSource.onerror = (err) => {
    console.warn('SSE connection disconnected or ended:', err);
    eventSource.close();
  };

  return () => {
    eventSource.close();
  };
}

/**
 * Dispatches a user-selected data-driven next action into the backend research harness.
 */
export async function dispatchWorkflowAction(projectId: string, actionId: string): Promise<any> {
  const res = await fetch(`http://localhost:8000/api/workflows/${projectId}/action`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ actionId }),
  });
  return res.json();
}

/**
 * Fetches the project workspace filesystem tree.
 */
export async function fetchWorkspaceFiles(projectId: string): Promise<any[]> {
  try {
    const res = await fetch(`http://localhost:8000/api/workspace/${projectId}/files`);
    if (!res.ok) return [];
    return res.json();
  } catch {
    return [];
  }
}

export interface LiveModelInfo {
  id: string;
  name: string;
  contextWindow?: string;
  speed?: 'Ultra Fast' | 'Fast' | 'Balanced' | 'Deep Reasoning';
  badge?: string;
  description: string;
  isChat?: boolean;
  ownedBy?: string;
}

export interface FetchLiveModelsResult {
  ok: boolean;
  platform: string;
  models: LiveModelInfo[];
  count: number;
  fetchedAt: string;
  message?: string;
}

/**
 * Fetches live models directly from the provider API using user credentials.
 */
export async function fetchLiveModelsAPI(
  platform: string,
  apiKey: string,
  endpoint?: string
): Promise<FetchLiveModelsResult> {
  // Query backend FastAPI server with failover to Next.js API route
  try {
    const res = await fetch('http://localhost:8000/api/models/fetch-live', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ platform, apiKey, endpoint }),
      signal: AbortSignal.timeout(15000),
    });

    if (res.ok) {
      return await res.json();
    }

    const errJson = await res.json().catch(() => ({}));
    const errMsg = errJson.detail || errJson.error || `HTTP ${res.status}: ${res.statusText}`;
    throw new Error(errMsg);
  } catch (backendErr: any) {
    try {
      const nextRes = await fetch('/api/models/live', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ platform, apiKey, endpoint }),
        signal: AbortSignal.timeout(15000),
      });

      if (nextRes.ok) {
        return await nextRes.json();
      }

      const nextErr = await nextRes.json().catch(() => ({}));
      throw new Error(nextErr.error || nextErr.detail || `Server error (${nextRes.status})`);
    } catch (fallbackErr: any) {
      throw new Error(backendErr.message || fallbackErr.message || 'Failed to fetch live models');
    }
  }
}

