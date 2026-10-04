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
  authority_score: number | null;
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
  // Measured validation outcomes. Replaced verified_field_pct /
  // conflicting_observations_resolved / look_ahead_leakage_detected, which the
  // backend deleted because they defaulted to flattering constants nobody
  // computed — the frontend kept declaring them non-optional, so TypeScript
  // never warned that every read was hitting a hardcoded fallback.
  validations: string[];
  requirements?: DatasetRequirements | null;
  markdown_documentation: string;
}

export interface DatasetProfile {
  fileName: string;
  fileSize: number;
  rowCount: number;
  columnCount: number;
  columns: ColumnProfile[];
  previewRows: Record<string, unknown>[];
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

/**
 * Mirrors AntiHallucinationEngine GateResult.to_dict() on the backend.
 * `safe` is the only field a caller should branch on; the verdicts explain why.
 */
export interface GateClaimVerdict {
  kind: string;
  text: string;
  span: number[];
  verdict: string;
  reason: string;
  supporting_ref: string | null;
  blocks: boolean;
  /** Names something in this data that nothing measured here settles.
   *  Does NOT block, and DOES deny certification -- 22% of stored gate
   *  results were refused on this alone while it was unserialised. */
  unresolved: boolean;
  /** WHOSE figure a grounded claim rests on: "reported" (a source this run
   *  read states it and no measurement here carries it), "reproduced" (both
   *  do), "measured" (this run computed it). Null for anything not grounded.
   *  Disclosure only -- it blocks nothing and certifies nothing. */
  provenance: string | null;
}

export interface GateResult {
  /** Nothing blocked. True even when nothing was checkable — do not branch on it. */
  safe: boolean;
  /** Safe AND at least one claim was actually checked. Branch on this. */
  certifiable: boolean;
  /** No checkable claim was found in the text. */
  vacuous: boolean;
  /**
   * Share of the claims actually judged that reached recorded evidence, 0..1.
   * 0 means something blocked, or nothing grounded — never "we did not look".
   *
   * OPTIONAL, because the backend has two gate serializers and only one emits
   * it. Live, right now: `GET /api/projects` returns 14 finding gates, 7 with
   * no `confidence` key; `GET /api/projects/proj-6898357c/messages` returns 45
   * gates and NONE of them carry it. Declared non-optional, `gate.confidence
   * .toFixed(2)` type-checked and threw `Cannot read properties of undefined`
   * during render, unmounting the whole conversation panel.
   *
   * Absent is not 0. Read it only through `gateWording` in lib/verdict.ts,
   * which says "not reported" for the missing case and never prints 0.00 for
   * it — 0.00 is a real reading meaning "nothing reached evidence".
   */
  confidence?: number;
  summary: string;
  /** Claims EXAMINED — not claims that held. `verdicts` says which held;
   *  see `gateWording` in lib/verdict.ts, which is the only place either
   *  number is turned into words. */
  claims_checked: number;
  blocking_count: number;
  /** Which finding this gate ran on. On the wire on every live gate row
   *  (/gate-results, /messages, /research-state); it was undeclared. */
  finding_id?: string | null;
  verdicts: GateClaimVerdict[];
}

export interface InvestigationStep {
  id: string;
  timestamp: string;
  type: StepType;
  title: string;
  description: string;
  /** Never sent by the API: the generated analysis code is pipeline
   *  internals and is redacted server-side. Kept in the type only
   *  because older persisted steps may still carry the key. */
  codeSnippet?: never;
  stdout?: string;
  peakRamMb?: number;
  durationSec?: number;
  chart?: StepChart;
  factCheck?: FactCheckAudit;
  /** Absent on every path the gate has not run on yet — render as before. */
  gate?: GateResult | null;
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
  /** Absent on every path the gate has not run on yet — render as before. */
  gate?: GateResult | null;
  /** Per-hypothesis pre-registration status, with the step indices that decide
   *  it. `preRegistered: false` means the claim was recorded AFTER the feature
   *  was first tested — a narrative, not a prediction. */
  preRegistration?: {
    key: string;
    hypothesis: string;
    falsifier: string;
    feature: string;
    source: string;
    registeredAtStep: number | null;
    firstTestedAtStep: number | null;
    tested: boolean;
    preRegistered: boolean | null;
    matchedBy?: string | null;
  }[] | null;
  /** Tests run outside the multiple-comparisons denominator, so any corrected
   *  p-value shown alongside this finding is a floor, not the true rate. */
  uncountedTests?: {
    source: string;
    step: number;
    detected_call_sites: number;
    counted_in_denominator: boolean;
    detail: string;
  }[] | null;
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
  hypotheses: Record<string, unknown>[];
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
  /** HOW MANY, on rows that came from the workspace LIST — which no longer
   *  carries the bodies (17.7 MB and 7.3 s before it stopped). Absent on the
   *  open workspace, where `steps` is populated and is the thing to count.
   *  So: `stepCount ?? steps.length`, never one or the other alone. */
  stepCount?: number | null;
  findingCount?: number | null;
  nextActionOptions: DynamicActionOption[];
  models: ModelExperiment[];
  /** `build` (talk to the agent) or `execute` (run and schedule what it made,
   *  with the agent absent). Optional because a response from a build before
   *  the column existed does not carry it, and absent means build — every
   *  workspace has been in build mode. */
  mode?: 'build' | 'execute';
  researchSession?: ResearchSession;
  researchProgramState?: ResearchProgramState;
  /** Where the window went on the most recent call. Refreshed once per
   *  step while a run is live, and replaced by the final shape when it
   *  ends. Absent before the first model call — which is a different
   *  fact from a call that used no tokens, so it is not defaulted. */
  contextUsage?: ContextUsage;
  synthesis?: ResearchSynthesis;
  /** How the LAST run ended, as `workflow_completed` reported it. Kept so a
   *  screen can ask "did it deliver" after the stream closed — the handler
   *  used to read `runStatus` for one sentence and discard it. */
  lastOutcome?: RunOutcome | null;
}


/** How a run ENDED, as the harness reports it on `workflow_completed`.
 *
 * The backend ships all of this and the client used to drop every field: the
 * completion handler closed the socket and set the workspace to `ready`,
 * whatever had actually happened. So a run that hit its step ceiling having
 * grounded nothing — `runStatus: 'failed'`, with a written explanation of what
 * was missing — was indistinguishable on screen from one that answered.
 *
 * The backend's own comment beside that emit names the rule this broke: "A
 * refusal nobody can read is the same as no refusal."
 */
export interface RunOutcome {
  /** `complete`, `partial`, `failed` — NOT the same question as "did the
   *  stream end". A run can end tidily and still have established nothing. */
  runStatus: string | null;
  /** The door the run left by: `finished`, `max_steps`, `ungrounded`,
   *  `uncertified`, `unanswerable`, `budget_exhausted`, … */
  stoppedReason: string | null;
  /** One sentence naming the cause, plus whatever the harness recorded about
   *  it — for an ungrounded run, what it would have needed in order to answer. */
  stoppedExplanation: string | null;
  stepCount: number | null;
  findingCount: number | null;
  /** Present when the run could have been saved as a re-runnable pipeline, or
   *  says why it could not. */
  pipelineId?: string | null;
  pipelineNote?: string | null;
}

/** One category's share of the prompt that was actually sent. */
export interface ContextCategory {
  label: string;
  title: string;
  tokens: number;
  stableTokens: number;
  volatileTokens: number;
  blocks: number;
  /** 0..1 of the window. */
  share: number;
}

/** Cumulative spend for the RUN, as against `window` which is per call. */
export interface RunSpend {
  tokens: number;
  calls: number;
  ceiling: number | null;
  maxCalls: number | null;
  remaining: number | null;
  share: number | null;
  /** False when the provider reported no usage and this is an estimate. */
  measured: boolean;
  cacheReadTokens?: number | null;
}

/** Where the window went on the call just assembled.
 *
 * The engine's own docstring makes the case for the per-category rows: a run
 * that fills a million-token window with tool specifications and one that fills
 * it with measured observations are in completely different states, and both
 * report 96%. The total alone cannot tell them apart.
 *
 * Arrives on the `context_usage_updated` event, once per step. The backend has
 * emitted it since the panel was written; the client dropped every frame
 * because its handler chain never mentioned the event.
 */
export interface ContextUsage {
  window: number | null;
  windowSource: string | null;
  /** True when a real token counter produced these, false when estimated. */
  exact: boolean;
  categories: ContextCategory[];
  contentTokens: number;
  stableTokens: number;
  volatileTokens: number;
  outputReserve: number;
  compactionReserve: number;
  usedTokens: number;
  freeTokens: number;
  share: number;
  overWindow: boolean;
  spend: RunSpend;
}
