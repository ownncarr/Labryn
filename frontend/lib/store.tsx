'use client';

import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  AutonomyMode,
  DatasetProfile,
  HypothesisChallenge,
  InvestigationStep,
  OperationalConstraints,
  Project,
  SocraticFraming,
} from '@/types/labryn';

interface LabrynnContextType {
  projects: Project[];
  activeProjectId: string;
  activeProject: Project | null;
  activeCanvasTab: 'data' | 'evidence' | 'models' | 'code' | 'hypotheses' | 'brief';
  setActiveCanvasTab: (tab: 'data' | 'evidence' | 'models' | 'code' | 'hypotheses' | 'brief') => void;
  isStreamMaximized: boolean;
  isCanvasMaximized: boolean;
  toggleStreamMaximize: () => void;
  toggleCanvasMaximize: () => void;
  createProject: (name: string, description: string) => string;
  createProjectAsync: (name: string, objective?: string) => Promise<string>;
  deleteProject: (id: string) => Promise<void>;
  selectProject: (id: string) => void;
  updateDataset: (dataset: DatasetProfile) => void;
  updateObjective: (objective: string) => void;
  updateConstraints: (constraints: OperationalConstraints) => void;
  updateAutonomyMode: (mode: AutonomyMode) => void;
  startInvestigation: () => void;
  executeNextAction: (actionId: string) => void;
  submitCustomPrompt: (prompt: string) => void;
  resetActiveProjectDataset: () => void;
  synthesizeDataset: (objective: string) => Promise<DatasetProfile>;
  // Socratic Thinking Partner (Jarvis Mode)
  socraticFraming: SocraticFraming | null;
  hypothesisChallenge: HypothesisChallenge | null;
  isSocraticModalOpen: boolean;
  setIsSocraticModalOpen: (open: boolean) => void;
  runSocraticFraming: (objective?: string, intuition?: string) => Promise<SocraticFraming | null>;
  runHypothesisChallenge: (hypothesis: string) => Promise<HypothesisChallenge | null>;
  saveFramingAnswer: (questionId: string, answer: string, notes?: string) => void;
  applyFramingToProject: () => void;
}

export type LabrynContextType = LabrynnContextType;

const DEFAULT_PROJECT_ID = 'proj-initial';

// A blank workspace. This used to ship a fictional "Customer Churn Analysis"
// project with a pre-written objective, which made every new install look like
// it already had work in it.
const initialDefaultProject: Project = {
  id: DEFAULT_PROJECT_ID,
  name: 'Untitled workspace',
  description: '',
  createdAt: new Date().toISOString(),
  autonomyMode: 'autonomous',
  constraints: {
    maxRamMb: 1024,
    maxTimeMin: 10,
    hardware: 'CPU Only',
  },
  dataset: null,
  objective: '',
  status: 'idle',
  steps: [],
  findings: [],
  nextActionOptions: [],
  models: [],
};

const LabrynnContext = createContext<LabrynnContextType | null>(null);
export const LabrynContext = LabrynnContext;

export function LabrynnProvider({ children }: { children: React.ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string>('');
  const [activeCanvasTab, setActiveCanvasTab] = useState<'data' | 'evidence' | 'models' | 'code' | 'hypotheses' | 'brief'>('data');
  const [isStreamMaximized, setIsStreamMaximized] = useState(false);
  const [isCanvasMaximized, setIsCanvasMaximized] = useState(false);
  const [socraticFraming, setSocraticFraming] = useState<SocraticFraming | null>(null);
  const [hypothesisChallenge, setHypothesisChallenge] = useState<HypothesisChallenge | null>(null);
  const [isSocraticModalOpen, setIsSocraticModalOpen] = useState(false);

  const activeProject = projects.find((p) => p.id === activeProjectId) || projects[0] || null;

  // Load persisted workspaces from the backend once on mount. Without this the
  // SQLite store was write-only from the UI's point of view: projects survived
  // restarts on disk but never reappeared in the switcher.
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { listProjectsAPI } = await import('@/lib/api');
        const rows = await listProjectsAPI();
        if (cancelled || rows.length === 0) return;
        setProjects((local) => {
          const byId = new Map<string, Project>();
          for (const r of rows) {
            byId.set(r.id, {
              ...initialDefaultProject,
              ...r,
              nextActionOptions: [],
              models: [],
            } as Project);
          }
          // Keep any local-only workspace the user is mid-way through.
          for (const l of local) {
            if (!byId.has(l.id) && (l.steps.length > 0 || l.objective)) byId.set(l.id, l);
          }
          return Array.from(byId.values());
        });
        setActiveProjectId((cur) => (rows.some((r: Project) => r.id === cur) ? cur : rows[0].id));
      } catch {
        // Backend offline: keep the local workspace rather than blanking the UI.
      } finally {
        if (!cancelled) setHydrated(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  /** Create a workspace that exists in SQLite, not just in React state. */
  const createProjectAsync = async (name: string, objective = ''): Promise<string> => {
    const { createProjectAPI } = await import('@/lib/api');
    const row = await createProjectAPI(name, objective);
    const proj: Project = { ...initialDefaultProject, ...row, id: row.id } as Project;
    setProjects((prev) => [proj, ...prev.filter((p) => p.id !== row.id)]);
    setActiveProjectId(row.id);
    return row.id;
  };

  const createProject = (name: string, description: string): string => {
    const newId = `proj-${Date.now().toString(36)}`;
    const newProj: Project = {
      id: newId,
      name,
      description,
      createdAt: new Date().toISOString(),
      autonomyMode: 'autonomous',
      constraints: {
        maxRamMb: 1024,
        maxTimeMin: 10,
        hardware: 'CPU Only',
      },
      dataset: null,
      objective: '',
      status: 'idle',
      steps: [],
      findings: [],
      nextActionOptions: [],
      models: [],
    };

    setProjects((prev) => [newProj, ...prev]);
    setActiveProjectId(newId);
    return newId;
  };

  const deleteProject = async (id: string): Promise<void> => {
    // Remove server-side first; if that fails we keep the workspace rather than
    // hiding a project that still exists in the database.
    const { deleteProjectAPI } = await import('@/lib/api');
    await deleteProjectAPI(id);

    setProjects((prev) => {
      const remaining = prev.filter((p) => p.id !== id);
      if (id === activeProjectId) {
        // Empty string is a valid state: no workspace open.
        setActiveProjectId(remaining[0]?.id ?? '');
      }
      return remaining;
    });
  };

  const selectProject = (id: string) => {
    setActiveProjectId(id);
    setIsStreamMaximized(false);
    setIsCanvasMaximized(false);
  };

  const updateDataset = (dataset: DatasetProfile) => {
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              dataset,
              status: 'idle',
              steps: [],
              findings: [],
              nextActionOptions: [],
              models: [],
            }
          : p
      )
    );
  };

  const updateObjective = (objective: string) => {
    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, objective } : p))
    );
  };

  const updateConstraints = (constraints: OperationalConstraints) => {
    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, constraints } : p))
    );
  };

  const updateAutonomyMode = (autonomyMode: AutonomyMode) => {
    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, autonomyMode } : p))
    );
  };

  const startInvestigation = async () => {
    if (!activeProject || !activeProject.dataset) return;

    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, status: 'analyzing', steps: [], findings: [] } : p))
    );

    try {
      const { checkBackendHealth, startWorkflowAPI, connectWorkflowSSE } = await import('@/lib/api');
      const isBackendLive = await checkBackendHealth();

      if (isBackendLive) {
        // Real Backend LangGraph Execution
        await startWorkflowAPI({
          projectId: activeProjectId,
          objective: activeProject.objective || 'Identify high variance drivers and evaluate feasible model alternatives.',
          dataset: activeProject.dataset,
          constraints: activeProject.constraints,
          autonomyMode: activeProject.autonomyMode,
        });

        // Listen to live SSE Stream
        connectWorkflowSSE(activeProjectId, {
          onStep: (step) => {
            setProjects((prev) =>
              prev.map((p) =>
                p.id === activeProjectId
                  ? { ...p, steps: [...p.steps.filter((s) => s.id !== step.id), step] }
                  : p
              )
            );
          },
          onFinding: (finding) => {
            setProjects((prev) =>
              prev.map((p) =>
                p.id === activeProjectId
                  ? { ...p, findings: [...p.findings.filter((f) => f.id !== finding.id), finding] }
                  : p
              )
            );
          },
          onActionOptions: (actionOptions, models) => {
            setProjects((prev) =>
              prev.map((p) =>
                p.id === activeProjectId
                  ? { ...p, nextActionOptions: actionOptions, models: models.length ? models : p.models }
                  : p
              )
            );
          },
          onSynthesis: (synthesis) => {
            setProjects((prev) =>
              prev.map((p) => (p.id === activeProjectId ? { ...p, synthesis } : p))
            );
          },
          onResearchState: (researchProgramState) => {
            setProjects((prev) =>
              prev.map((p) => (p.id === activeProjectId ? { ...p, researchProgramState } : p))
            );
          },
          onComplete: () => {
            setProjects((prev) =>
              prev.map((p) => (p.id === activeProjectId ? { ...p, status: 'ready' } : p))
            );
            setActiveCanvasTab('brief');
          },
          onError: (err) => {
            console.warn('Backend SSE notice:', err);
          },
        });
        return;
      }
    } catch (e) {
      console.error('Failed to start investigation:', e);
    }

    // No backend, no investigation. Labrynn previously fabricated a complete
    // run in the browser here — invented steps, stdout, findings and model
    // scores — and rendered it through the same components as real results,
    // so a dead backend looked like a successful analysis. Surface the failure.
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              status: 'idle',
              steps: [
                {
                  id: `step-${Date.now()}`,
                  timestamp: new Date().toTimeString().split(' ')[0],
                  type: 'OBSERVATION',
                  title: 'Backend unreachable',
                  description:
                    'Could not reach the Labrynn backend at http://localhost:8000, so no analysis was run. ' +
                    'Start it with: cd backend && ./run.sh (or uvicorn app.main:app --port 8000).',
                } as InvestigationStep,
              ],
              findings: [],
              nextActionOptions: [],
              models: [],
            }
          : p
      )
    );
  };

  const executeNextAction = (actionId: string) => {
    if (!activeProject) return;
    const action = activeProject.nextActionOptions.find((a) => a.id === actionId);
    if (!action) return;

    // Dispatch and report what actually happened. This previously fired the
    // request fire-and-forget with an empty catch, then unconditionally
    // appended a fabricated success step ("Exit code: 0") whether or not the
    // backend ever ran anything.
    const timeStr = new Date().toTimeString().split(' ')[0];
    const pendingId = `step-${Date.now()}`;

    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              status: 'analyzing',
              steps: [
                ...p.steps,
                {
                  id: pendingId,
                  timestamp: timeStr,
                  type: 'EXECUTION',
                  title: `Dispatching: ${action.title}`,
                  description: action.rationale,
                } as InvestigationStep,
              ],
              nextActionOptions: p.nextActionOptions.filter((a) => a.id !== actionId),
            }
          : p
      )
    );

    import('@/lib/api')
      .then(({ dispatchWorkflowAction }) => dispatchWorkflowAction(activeProjectId, actionId))
      .then(() => {
        // Results arrive over the existing SSE stream; leave the step as the
        // record of the dispatch rather than claiming an outcome here.
        setProjects((prev) =>
          prev.map((p) =>
            p.id === activeProjectId
              ? {
                  ...p,
                  steps: p.steps.map((s) =>
                    s.id === pendingId
                      ? { ...s, title: `Queued: ${action.title}`, description: `${action.rationale} — accepted by the harness; results will stream in.` }
                      : s
                  ),
                }
              : p
          )
        );
      })
      .catch((err) => {
        setProjects((prev) =>
          prev.map((p) =>
            p.id === activeProjectId
              ? {
                  ...p,
                  status: 'ready',
                  steps: p.steps.map((s) =>
                    s.id === pendingId
                      ? {
                          ...s,
                          title: `Failed: ${action.title}`,
                          description: `The harness rejected or could not receive this action: ${String(err?.message || err)}`,
                        }
                      : s
                  ),
                  // Put the option back so the user can retry.
                  nextActionOptions: [...p.nextActionOptions, action],
                }
              : p
          )
        );
      });
  };

  const submitCustomPrompt = (prompt: string) => {
    if (!activeProject || !prompt.trim()) return;

    // Actually run the user's direction. This previously appended a step with
    // invented telemetry (peakRamMb: 190, durationSec: 1.2) for work that was
    // never dispatched anywhere.
    updateObjective(prompt.trim());
    void startInvestigation();
  };

  const resetActiveProjectDataset = () => {
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              dataset: null,
              status: 'idle',
              steps: [],
              findings: [],
              nextActionOptions: [],
              models: [],
            }
          : p
      )
    );
    setActiveCanvasTab('data');
  };

  const toggleStreamMaximize = () => {
    setIsStreamMaximized((prev) => !prev);
    setIsCanvasMaximized(false);
  };

  const toggleCanvasMaximize = () => {
    setIsCanvasMaximized((prev) => !prev);
    setIsStreamMaximized(false);
  };

  const runSocraticFraming = async (objectiveText?: string, intuitionText?: string): Promise<SocraticFraming | null> => {
    const targetObjective = objectiveText || activeProject?.objective || 'Understand the primary drivers of variance';
    try {
      const { fetchSocraticFramingAPI } = await import('@/lib/api');
      const framing = await fetchSocraticFramingAPI({
        objective: targetObjective,
        dataset: activeProject?.dataset || null,
        scientistIntuition: intuitionText,
      });
      setSocraticFraming(framing);
      return framing;
    } catch (err) {
      console.warn('Failed to fetch socratic framing from backend:', err);
      // Deterministic fallback if backend is momentarily offline
      const fallbackFraming: SocraticFraming = {
        session_id: `soc-${Date.now().toString(36)}`,
        objective: targetObjective,
        recommended_focus: 'Explore competing mechanistic explanations before fitting high-capacity non-linear models.',
        questions: [
          {
            id: 'q-intent',
            category: 'intent',
            question: 'What is the ultimate discovery goal of this research session?',
            rationale: 'Distinguishing mechanistic explanation from predictive classification guides model complexity.',
            suggested_options: [
              'Explain the underlying causal mechanism',
              'Build the highest-accuracy predictive classifier',
              'Discover unobserved subgroups or clusters',
              'Identify optimal operational intervention points',
            ],
          },
          {
            id: 'q-threshold',
            category: 'threshold',
            question: 'What would count as a meaningful scientific or operational discovery?',
            rationale: 'Pre-specifying effect sizes prevents over-indexing on statistically significant noise.',
            suggested_options: [
              'A persistent >15% divergence across cohorts (p < 0.001)',
              'A baseline model achieving ROC-AUC > 0.85 under 1GB RAM',
              'Identifying a single dominant bottleneck driving >40% of variance',
            ],
          },
          {
            id: 'q-falsification',
            category: 'falsification',
            question: 'What specific observations would convince you that your primary suspicion is wrong?',
            rationale: 'Falsification criteria are the hallmark of real scientific discovery versus confirmation bias.',
            suggested_options: [
              'If the relationship disappears when controlling for account tenure or time',
              'If high-performing cohorts exhibit the exact same pattern without negative impact',
              'If variance is explained entirely by seasonal or periodic cycles',
            ],
          },
          {
            id: 'q-confounder',
            category: 'confounder',
            question: "Which unmeasured or latent variables could create a spurious relationship?",
            rationale: 'Detecting confounders early prevents deploying models with label leakage.',
            suggested_options: [
              'Simultaneous policy changes or pricing shifts',
              'Survivorship bias in older cohorts',
              'Data recording latency / asynchronous logging',
            ],
          },
        ],
      };
      setSocraticFraming(fallbackFraming);
      return fallbackFraming;
    }
  };

  const runHypothesisChallenge = async (hypothesis: string): Promise<HypothesisChallenge | null> => {
    try {
      const { challengeHypothesisAPI } = await import('@/lib/api');
      const challenge = await challengeHypothesisAPI({
        hypothesis,
        dataset: activeProject?.dataset || null,
      });
      setHypothesisChallenge(challenge);
      setProjects((prev) =>
        prev.map((p) => {
          if (p.id !== activeProjectId) return p;
          const currentChallenges = p.researchSession?.hypothesisChallenges || [];
          return {
            ...p,
            researchSession: {
              ...(p.researchSession || { objective: p.objective }),
              hypothesisChallenges: [
                ...currentChallenges.filter((c) => c.primary_hypothesis !== hypothesis),
                challenge,
              ],
            },
          };
        })
      );
      return challenge;
    } catch (err) {
      console.warn('Failed to challenge hypothesis:', err);
      return null;
    }
  };

  const saveFramingAnswer = (questionId: string, answer: string, notes?: string) => {
    setSocraticFraming((prev) => {
      if (!prev) return null;
      return {
        ...prev,
        questions: prev.questions.map((q) =>
          q.id === questionId ? { ...q, user_selected_option: answer, user_notes: notes } : q
        ),
      };
    });
  };

  const applyFramingToProject = () => {
    if (!socraticFraming) return;
    setProjects((prev) =>
      prev.map((p) => {
        if (p.id !== activeProjectId) return p;
        return {
          ...p,
          objective: socraticFraming.objective,
          researchSession: {
            ...(p.researchSession || { objective: socraticFraming.objective }),
            objective: socraticFraming.objective,
            socraticFraming,
          },
        };
      })
    );
    setIsSocraticModalOpen(false);
  };

  const synthesizeDataset = async (objective: string): Promise<DatasetProfile> => {
    const { synthesizeDatasetAPI } = await import('@/lib/api');
    const result = await synthesizeDatasetAPI(objective, activeProjectId);
    const profileWithLineage: DatasetProfile = {
      ...result.profile,
      lineage: result.lineage,
    };
    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              dataset: profileWithLineage,
              objective: p.objective || objective,
              status: 'ready',
            }
          : p
      )
    );
    return profileWithLineage;
  };

  return (
    <LabrynnContext.Provider
      value={{
        projects,
        activeProjectId,
        activeProject,
        activeCanvasTab,
        setActiveCanvasTab,
        isStreamMaximized,
        isCanvasMaximized,
        toggleStreamMaximize,
        toggleCanvasMaximize,
        createProject,
        createProjectAsync,
        deleteProject,
        selectProject,
        updateDataset,
        updateObjective,
        updateConstraints,
        updateAutonomyMode,
        startInvestigation,
        executeNextAction,
        submitCustomPrompt,
        resetActiveProjectDataset,
        synthesizeDataset,
        socraticFraming,
        hypothesisChallenge,
        isSocraticModalOpen,
        setIsSocraticModalOpen,
        runSocraticFraming,
        runHypothesisChallenge,
        saveFramingAnswer,
        applyFramingToProject,
      }}
    >
      {children}
    </LabrynnContext.Provider>
  );
}

export const LabrynProvider = LabrynnProvider;

export function useLabrynn() {
  const context = useContext(LabrynnContext);
  if (!context) {
    throw new Error('useLabrynn must be used within a LabrynnProvider');
  }
  return context;
}

export const useLabryn = useLabrynn;
