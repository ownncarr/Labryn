export type AutonomyMode = 'autonomous' | 'supervised' | 'step-by-step';

export type ColumnDataType = 'numeric' | 'categorical' | 'datetime' | 'boolean' | 'text';

export interface ColumnProfile {
  name: string;
  type: ColumnDataType;
  sampleValues: (string | number | boolean)[];
  nullCount: number;
  distinctCount: number;
  min?: number;
  max?: number;
  mean?: number;
}

export interface DatasetProfile {
  fileName: string;
  fileSize: number;
  rowCount: number;
  columnCount: number;
  columns: ColumnProfile[];
  previewRows: Record<string, any>[];
  targetCandidate?: string;
}

export interface OperationalConstraints {
  maxRamMb: number;
  maxTimeMin: number;
  hardware: 'CPU Only' | 'GPU Accelerated';
}

export type StepType = 'PROFILE' | 'HYPOTHESIS' | 'EXECUTION' | 'OBSERVATION' | 'FINDING';

export interface ChartDataPoint {
  label: string;
  value: number;
  comparisonValue?: number;
}

export interface StepChart {
  title: string;
  type: 'bar' | 'distribution' | 'comparison';
  data: ChartDataPoint[];
}

export interface InvestigationStep {
  id: string;
  timestamp: string;
  type: StepType;
  title: string;
  description: string;
  codeSnippet?: string;
  stdout?: string;
  peakRamMb?: number;
  durationSec?: number;
  chart?: StepChart;
}

export interface Finding {
  id: string;
  title: string;
  description: string;
  metricImpact: string;
  confidence: number;
  columnRef: string;
  chart?: StepChart;
}

export interface DynamicActionOption {
  id: string;
  title: string;
  rationale: string;
  actionType: 'DEEP_DIVE' | 'MODEL_TRAIN' | 'CLEAN_DATA' | 'FEATURE_ENGINEERING';
  targetColumn?: string;
  estimatedRamMb: number;
  estimatedTimeSec: number;
}

export interface ModelExperiment {
  id: string;
  name: string;
  algorithm: string;
  featuresUsed: number;
  estimatedRamMb: number;
  actualRamMb: number;
  estimatedTimeSec: number;
  actualTimeSec: number;
  metricName: string;
  metricScore: number;
  isFeasible: boolean;
  rejectionReason?: string;
  status: 'BEST_FEASIBLE' | 'FEASIBLE' | 'EXCEEDED_RAM' | 'TIMEOUT';
}

export interface Project {
  id: string;
  name: string;
  description: string;
  createdAt: string;
  autonomyMode: AutonomyMode;
  constraints: OperationalConstraints;
  dataset: DatasetProfile | null;
  objective: string;
  status: 'idle' | 'profiling' | 'analyzing' | 'ready';
  steps: InvestigationStep[];
  findings: Finding[];
  nextActionOptions: DynamicActionOption[];
  models: ModelExperiment[];
}
