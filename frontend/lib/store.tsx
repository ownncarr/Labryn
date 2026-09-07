'use client';

import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  AutonomyMode,
  DatasetProfile,
  InvestigationStep,
  OperationalConstraints,
  Project,
} from '@/types/labryn';
import { generateDynamicInvestigation } from '@/lib/analysisEngine';

interface LabrynContextType {
  projects: Project[];
  activeProjectId: string;
  activeProject: Project | null;
  activeCanvasTab: 'data' | 'evidence' | 'models' | 'code';
  setActiveCanvasTab: (tab: 'data' | 'evidence' | 'models' | 'code') => void;
  isStreamMaximized: boolean;
  isCanvasMaximized: boolean;
  toggleStreamMaximize: () => void;
  toggleCanvasMaximize: () => void;
  createProject: (name: string, description: string) => string;
  selectProject: (id: string) => void;
  updateDataset: (dataset: DatasetProfile) => void;
  updateObjective: (objective: string) => void;
  updateConstraints: (constraints: OperationalConstraints) => void;
  updateAutonomyMode: (mode: AutonomyMode) => void;
  startInvestigation: () => void;
  executeNextAction: (actionId: string) => void;
  submitCustomPrompt: (prompt: string) => void;
  resetActiveProjectDataset: () => void;
}

const DEFAULT_PROJECT_ID = 'proj-initial';

const initialDefaultProject: Project = {
  id: DEFAULT_PROJECT_ID,
  name: 'Customer Churn Analysis',
  description: 'Autonomous cohort variance and baseline churn classifier',
  createdAt: new Date().toISOString(),
  autonomyMode: 'autonomous',
  constraints: {
    maxRamMb: 1024,
    maxTimeMin: 10,
    hardware: 'CPU Only',
  },
  dataset: null,
  objective: 'Investigate the primary drivers of churn and evaluate feasible baseline models under 1GB RAM.',
  status: 'idle',
  steps: [],
  findings: [],
  nextActionOptions: [],
  models: [],
};

const LabrynContext = createContext<LabrynContextType | null>(null);

export function LabrynProvider({ children }: { children: React.ReactNode }) {
  const [projects, setProjects] = useState<Project[]>([initialDefaultProject]);
  const [activeProjectId, setActiveProjectId] = useState<string>(DEFAULT_PROJECT_ID);
  const [activeCanvasTab, setActiveCanvasTab] = useState<'data' | 'evidence' | 'models' | 'code'>('data');
  const [isStreamMaximized, setIsStreamMaximized] = useState(false);
  const [isCanvasMaximized, setIsCanvasMaximized] = useState(false);

  const activeProject = projects.find((p) => p.id === activeProjectId) || projects[0] || null;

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

  const startInvestigation = () => {
    if (!activeProject || !activeProject.dataset) return;

    setProjects((prev) =>
      prev.map((p) => (p.id === activeProjectId ? { ...p, status: 'analyzing' } : p))
    );

    // Simulate agent loop execution
    setTimeout(() => {
      const generated = generateDynamicInvestigation(
        activeProject.dataset!,
        activeProject.objective || 'Identify high variance drivers and evaluate feasible model alternatives.',
        activeProject.constraints
      );

      setProjects((prev) =>
        prev.map((p) =>
          p.id === activeProjectId
            ? {
                ...p,
                status: 'ready',
                steps: generated.steps,
                findings: generated.findings,
                nextActionOptions: generated.nextActions,
                models: generated.models,
              }
            : p
        )
      );
      setActiveCanvasTab('evidence');
    }, 600);
  };

  const executeNextAction = (actionId: string) => {
    if (!activeProject) return;
    const action = activeProject.nextActionOptions.find((a) => a.id === actionId);
    if (!action) return;

    const timeStr = new Date().toTimeString().split(' ')[0];
    const newStep: InvestigationStep = {
      id: `step-${Date.now()}`,
      timestamp: timeStr,
      type: 'EXECUTION',
      title: `Executing: ${action.title}`,
      description: action.rationale,
      codeSnippet: `# Running targeted step: ${action.title}\nimport pandas as pd\nprint("[Sandbox]: Task complete under constraint ${action.estimatedRamMb} MB")`,
      stdout: `[Harness Worker]: Step successfully executed. Recorded 1 observation. Exit code: 0.`,
      peakRamMb: action.estimatedRamMb,
      durationSec: Math.round(action.estimatedTimeSec / 5),
    };

    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              steps: [...p.steps, newStep],
              nextActionOptions: p.nextActionOptions.filter((a) => a.id !== actionId),
            }
          : p
      )
    );
  };

  const submitCustomPrompt = (prompt: string) => {
    if (!activeProject || !prompt.trim()) return;

    const timeStr = new Date().toTimeString().split(' ')[0];
    const newStep: InvestigationStep = {
      id: `step-${Date.now()}`,
      timestamp: timeStr,
      type: 'HYPOTHESIS',
      title: `User Directed: ${prompt}`,
      description: `Dispatched hypothesis based on user intervention. Formulating tests against available columns.`,
      peakRamMb: 190,
      durationSec: 1.2,
    };

    setProjects((prev) =>
      prev.map((p) =>
        p.id === activeProjectId
          ? {
              ...p,
              steps: [...p.steps, newStep],
            }
          : p
      )
    );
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

  return (
    <LabrynContext.Provider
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
        selectProject,
        updateDataset,
        updateObjective,
        updateConstraints,
        updateAutonomyMode,
        startInvestigation,
        executeNextAction,
        submitCustomPrompt,
        resetActiveProjectDataset,
      }}
    >
      {children}
    </LabrynContext.Provider>
  );
}

export function useLabryn() {
  const context = useContext(LabrynContext);
  if (!context) {
    throw new Error('useLabryn must be used within a LabrynProvider');
  }
  return context;
}
