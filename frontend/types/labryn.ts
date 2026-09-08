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

export interface InformationSource {
  name: string;
  source_type: string;
  authority_score: number;
  records_extracted: number;
  citation_url?: string;
}

export interface EntityResolutionRecord {
  raw_entity: string;
  canonical_entity: string;
  ticker?: string;
  matched_sources: string[];
}

export interface DatasetRequirements {
  target_domain: string;
  entity_type: string;
  temporal_window: string;
  granularity: string;
  required_features: string[];
  derived_metrics: string[];
  validation_criteria: string[];
}

export interface DatasetLineageReport {
  dataset_name: string;
  created_at: string;
  total_records: number;
  total_columns: number;
  sources: InformationSource[];
  entity_resolutions: EntityResolutionRecord[];
  transformations: string[];
  verified_field_pct: number;
  conflicting_observations_resolved: number;
  look_ahead_leakage_detected: boolean;
  markdown_documentation: string;
}

export interface DatasetProfile {
  fileName: string;
  fileSize: number;
  rowCount: number;
  columnCount: number;
  columns: ColumnProfile[];
  previewRows: Record<string, any>[];
  targetCandidate?: string;
  filePath?: string;
  lineage?: DatasetLineageReport;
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

export interface EvidenceTrace {
  source: string;
  fact_statement: string;
  raw_snippet: string;
  is_verified: boolean;
}

export interface FactCheckAudit {
  status:
    | 'VERIFIED_EMPIRICAL_FACT'
    | 'VALIDATED_NOVELTY'
    | 'POTENTIAL_FALSE_POSITIVE'
    | 'POTENTIAL_FALSE_NEGATIVE'
    | 'HALLUCINATION_DETECTED';
  isTruthCertified: boolean;
  hallucinationScore: number;
  noveltyScore: number;
  evidenceSummary: string;
  reconciliationNotes?: string;
  evidenceChain?: EvidenceTrace[];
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
  factCheck?: FactCheckAudit;
}

export interface Finding {
  id: string;
  title: string;
  description: string;
  metricImpact: string;
  confidence: number;
  columnRef: string;
  chart?: StepChart;
  factCheck?: FactCheckAudit;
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
  metricScore: number | null;
  isFeasible: boolean;
  rejectionReason?: string;
  status: 'BEST_FEASIBLE' | 'FEASIBLE' | 'EXCEEDED_RAM' | 'TIMEOUT';
}

export type SocraticQuestionCategory = 'intent' | 'threshold' | 'prior_belief' | 'falsification' | 'confounder';

export interface SocraticQuestion {
  id: string;
  category: SocraticQuestionCategory;
  question: string;
  rationale: string;
  suggested_options: string[];
  user_selected_option?: string;
  user_notes?: string;
}

export interface SocraticFraming {
  session_id: string;
  objective: string;
  questions: SocraticQuestion[];
  recommended_focus: string;
}

export interface CompetingHypothesis {
  id: string;
  name: string;
  statement: string;
  underlying_mechanism: string;
  risk_of_false_attribution: string;
  falsification_test: string;
  support_score?: number;
  status?: 'SUPPORTED' | 'DISPROVEN' | 'UNDER_TEST';
}

export interface HypothesisChallenge {
  primary_hypothesis: string;
  credibility_verdict: 'STRONGLY_SUPPORTED' | 'PLAUSIBLE_BUT_CONFOUNDED' | 'WEAKLY_SUPPORTED' | string;
  critical_vulnerabilities: string[];
  competing_hypotheses: CompetingHypothesis[];
  discrimination_experiment: string;
}

export interface ResearchSession {
  objective: string;
  scientistIntuition?: string;
  socraticFraming?: SocraticFraming;
  hypothesisChallenges?: HypothesisChallenge[];
  abandonedHypotheses?: { id: string; name: string; reason: string; abandonedAt: string }[];
  openQuestions?: string[];
  proposedNextExperiments?: string[];
}

export interface RejectedExplanation {
  id: string;
  hypothesis_statement: string;
  rejection_reason: string;
  falsification_test: string;
  counter_evidence: string;
  falsified_in_step_id?: string;
  confidence_in_rejection: number;
}

export interface UnresolvedQuestion {
  id: string;
  question: string;
  why_uncertain: string;
  potential_confounders: string[];
  recommended_probe: string;
  severity: 'CRITICAL' | 'MODERATE' | 'INFORMATIONAL';
}

export interface AssumptionDependency {
  conclusion_id: string;
  conclusion_title: string;
  assumptions: string[];
  vulnerability_level: 'HIGH' | 'MEDIUM' | 'LOW';
}

export interface ResearchSynthesis {
  objective: string;
  generated_at: string;
  what_i_found: Finding[];
  evidence_traces: EvidenceTrace[];
  verifiable_stdout_summary: string;
  what_i_ruled_out: RejectedExplanation[];
  what_im_uncertain_about: UnresolvedQuestion[];
  what_i_recommend_testing_next: DynamicActionOption[];
}

export interface ResearchProgramState {
  project_id: string;
  objective: string;
  created_at: string;
  last_updated: string;
  hypotheses_count: number;
  experiments_count: number;
  datasets_count: number;
  findings_count: number;
  rejected_explanations_count: number;
  unresolved_questions_count: number;
  models_count: number;
  artifacts_count: number;
  hypotheses: Record<string, any>[];
  findings: Finding[];
  rejected_explanations: RejectedExplanation[];
  unresolved_questions: UnresolvedQuestion[];
  assumption_graph: AssumptionDependency[];
  latest_synthesis?: ResearchSynthesis;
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
  researchSession?: ResearchSession;
  researchProgramState?: ResearchProgramState;
  synthesis?: ResearchSynthesis;
}

