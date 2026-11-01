'use client';

import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  HelpCircle,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  X as XIcon,
} from 'lucide-react';

import { Markdown } from '@/components/workspace/Markdown';
import { useLabryn } from '@/lib/store';
import { gateWording, isNotSupported, isUnverified } from '@/lib/verdict';
import type { SavedModel } from '@/lib/api';
import type {
  Finding,
  ResearchProgramState,
  ResearchSynthesis,
  StepChart,
} from '@/types/labryn';

/**
 * The Brief — what the run actually concluded.
 *
 * This is the product's output surface and until now it did not exist. A run
 * would finish having produced five findings, three rejected explanations, an
 * open question, a model tournament and a 5-part synthesis with sixty-one
 * evidence traces — and the workspace showed a column of identical activity
 * lines beside an empty transcript. The store even switched `activeCanvasTab`
 * to 'brief' on completion; no component read it, so nothing happened.
 *
 * Everything here is MEASURED. Nothing is inferred, nothing is rounded up, and
 * a section with nothing in it says so rather than being hidden — "we ruled
 * nothing out" is a fact about a run, not an empty div.
 *
 * Sources, in order of freshness:
 *   live SSE (`project.findings`, `project.synthesis`, `project.researchProgramState`)
 *   then `GET /api/projects/{id}/synthesis` and `/research-state`, which the
 *   frontend had clients for and never called.
 */

/** A verdict, in luminance. Colour is spent on caution only. */
const Chip: React.FC<{ tone?: 'plain' | 'caution'; icon?: React.ReactNode; children: React.ReactNode }> = ({
  tone = 'plain',
  icon,
  children,
}) => (
  <span
    className="t-2xs flex shrink-0 items-center gap-1 rounded-[var(--radius-sm)] px-1 py-1"
    style={
      tone === 'caution'
        ? { color: 'var(--caution)', background: 'var(--caution-dim)' }
        : { color: 'var(--text-primary)', background: 'rgba(255,255,255,0.09)' }
    }
  >
    {icon}
    {children}
  </span>
);

const Section: React.FC<{ title: string; count?: number; empty?: string; children?: React.ReactNode }> = ({
  title,
  count,
  empty,
  children,
}) => (
  <section>
    <div className="mb-1 flex items-baseline gap-2">
      <span className="t-eyebrow">{title}</span>
      {typeof count === 'number' && (
        <span className="t-2xs font-mono text-[var(--text-faint)]">{count}</span>
      )}
    </div>
    {count === 0 && empty ? (
      <p className="t-sm text-[var(--text-muted)]">{empty}</p>
    ) : (
      children
    )}
  </section>
);

/** The finding's own chart, as bars made of the grey ramp. The numbers are the
 *  point, so every bar is labelled with its value rather than needing an axis. */
const Bars: React.FC<{ chart: StepChart }> = ({ chart }) => {
  const max = Math.max(...chart.data.map((d) => Math.abs(d.value)), 0) || 1;
  return (
    <div className="mt-2 space-y-1">
      <div className="t-2xs text-[var(--text-faint)]">{chart.title}</div>
      {chart.data.slice(0, 8).map((d, i) => (
        <div key={`${d.label}-${i}`} className="flex items-center gap-2">
          <span className="t-2xs w-[9ch] shrink-0 truncate text-[var(--text-muted)]">{d.label}</span>
          <span className="inset-well h-2 min-w-0 flex-1 overflow-hidden rounded-full">
            <span
              className="block h-full rounded-full bg-[rgba(255,255,255,0.30)]"
              style={{ width: `${Math.min(100, (Math.abs(d.value) / max) * 100)}%` }}
            />
          </span>
          <span className="t-2xs w-[7ch] shrink-0 text-right font-mono text-[var(--text-faint)]">
            {Math.abs(d.value) >= 1000 ? d.value.toFixed(0) : d.value.toFixed(3)}
          </span>
        </div>
      ))}
    </div>
  );
};

const FindingCard: React.FC<{ finding: Finding }> = ({ finding }) => {
  const gate = finding.gate;
  const withheld = !!gate && !gate.safe;
  const notSupported = isNotSupported(finding.title);
  // Two independent facts, so two chips. The fact-checker's `Unverified:`
  // qualifier used to be invisible here, and `Unverified: Supported: …` would
  // still render as a plain confirmation.
  const unverified = isUnverified(finding.title);
  return (
    <div className="raised rounded-[var(--radius)] px-2 py-2">
      <div className="flex items-start gap-2">
        <span className="t-md min-w-0 flex-1 text-[var(--text-primary)]">{finding.title}</span>
        {unverified && (
          <Chip tone="caution" icon={<ShieldAlert className="h-2.5 w-2.5" />}>
            not certified
          </Chip>
        )}
        {withheld ? (
          <Chip tone="caution" icon={<ShieldAlert className="h-2.5 w-2.5" />}>
            {gate!.blocking_count} unsupported
          </Chip>
        ) : notSupported ? (
          <Chip icon={<XIcon className="h-2.5 w-2.5" />}>not supported</Chip>
        ) : gate ? (
          <Chip icon={<Check className="h-2.5 w-2.5" />}>supported</Chip>
        ) : (
          /* `gate` is optional BY DESIGN — absent on every path the gate has
             not run on yet. Falling through to "supported" stamped a finding
             with a verdict the backend never issued, purely because its title
             began with no negative word. Not-yet-judged reads as itself. */
          <Chip icon={<HelpCircle className="h-2.5 w-2.5" />}>not yet judged</Chip>
        )}
      </div>

      {withheld ? (
        <p className="t-sm mt-1" style={{ color: 'var(--caution)' }}>
          {gate!.summary} — the text of this finding is withheld until it is supported.
        </p>
      ) : (
        <Markdown text={finding.description} className="mt-1 t-sm text-[var(--text-secondary)]" />
      )}

      {finding.metricImpact && (
        <p className="t-2xs mt-1 font-mono text-[var(--text-faint)]">{finding.metricImpact}</p>
      )}
      {finding.chart && finding.chart.data?.length > 0 && <Bars chart={finding.chart} />}

      <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-[var(--line-faint)] pt-1">
        {finding.columnRef && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">{finding.columnRef}</span>
        )}
        {typeof finding.confidence === 'number' && (
          <span className="t-2xs text-[var(--text-muted)]">
            {/* LABELLED. This row used to read `confidence 0.10 · 7 claims
                verified · confidence 1.00` — two different numbers, both bare,
                one contradicting the other. */}
            finding confidence {finding.confidence.toFixed(2)}
          </span>
        )}
        {gate && !withheld && (
          <span
            className="t-2xs flex items-center gap-1"
            style={{ color: gate.certifiable ? 'var(--text-muted)' : 'var(--caution)' }}
          >
            {gate.certifiable ? (
              <ShieldCheck className="h-3 w-3" />
            ) : (
              <ShieldAlert className="h-3 w-3" />
            )}
            {/* `not certifiable` was a field name on screen. The gate's own
                summary says what it found; failing that, what the state means. */}
            {gate.certifiable ? gateWording(gate) : gate.summary || 'figures not traced to a measurement here'}
          </span>
        )}
        {/* A claim recorded AFTER the feature was first tested is a narrative,
            not a prediction, and the harness knows which it was. */}
        {finding.preRegistration?.some((r) => r.preRegistered === false) && (
          <span className="t-2xs" style={{ color: 'var(--caution)' }}>
            recorded after the first test — not pre-registered
          </span>
        )}
      </div>
    </div>
  );
};

export const Brief: React.FC<{ tabs?: React.ReactNode }> = ({ tabs }) => {
  const { activeProject } = useLabryn();
  const projectId = activeProject?.id;

  const [synthesis, setSynthesis] = useState<ResearchSynthesis | null>(null);
  const [state, setState] = useState<ResearchProgramState | null>(null);
  const [models, setModels] = useState<SavedModel[]>([]);
  const [loading, setLoading] = useState(false);
  // Never one message for two facts: "could not read" is not "nothing here".
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const { fetchResearchSynthesisAPI, fetchResearchStateAPI, fetchAllModelsAPI } = await import(
        '@/lib/api'
      );
      const [s, st, ms] = await Promise.all([
        fetchResearchSynthesisAPI(projectId),
        fetchResearchStateAPI(projectId),
        fetchAllModelsAPI(),
      ]);
      setSynthesis(s);
      setState(st);
      setModels(ms.rows.filter((m) => m.projectId === projectId));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The brief could not be read.');
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  // On open, and again the moment a run finishes — `status` leaving 'analyzing'
  // is the signal, so the tab the store switches to is already populated.
  useEffect(() => {
    setSynthesis(null);
    setState(null);
    setModels([]);
    void load();
  }, [load, activeProject?.status === 'analyzing']);

  // Live SSE beats a fetched copy: both carry the same shape, and during a run
  // the streamed one is newer than anything this component asked for.
  const synth = activeProject?.synthesis ?? synthesis;
  const prog = activeProject?.researchProgramState ?? state;
  // ONE list, and the count is its length.
  //
  // Two persistence paths disagree for the same workspace: `GET /api/projects`
  // reads the findings TABLE (4 rows for `proj-e65a318f`) while `/synthesis`
  // and `/research-state` read the run-state BLOB (5). The missing row is
  // `Supported: 'support_tickets' vs 'churned' (r = -0.338)` — the finding that
  // answers the workspace's own objective. Reading the LIST from one source and
  // the COUNT from the other put "5 findings" beside "WHAT I FOUND 4" on one
  // screen and hid the headline result entirely.
  //
  // Backend is fixing which source is authoritative. Until it lands, take the
  // union keyed by id: it can never be shorter than either source, so no
  // finding is dropped, and when the two sources converge it equals both.
  const findings = React.useMemo(() => {
    const byId = new Map<string, Finding>();
    for (const f of [...(synth?.what_i_found ?? []), ...(prog?.findings ?? []), ...(activeProject?.findings ?? [])]) {
      if (!byId.has(f.id)) byId.set(f.id, f);
    }
    return [...byId.values()];
  }, [synth, prog, activeProject?.findings]);
  const ruledOut = synth?.what_i_ruled_out ?? prog?.rejected_explanations ?? [];
  const uncertain = synth?.what_im_uncertain_about ?? prog?.unresolved_questions ?? [];
  const next = synth?.what_i_recommend_testing_next ?? activeProject?.nextActionOptions ?? [];
  const evidence = synth?.evidence_traces ?? [];
  const nothingYet = !loading && !error && !synth && !prog && findings.length === 0;

  const counts: [string, number | undefined][] = [
    // The tile counts the list that is on screen. `prog.findings_count` counts
    // a different collection and disagreed with it.
    ['findings', findings.length],
    // STEPS, not experiments. Both available numbers are step counts: live,
    // `proj-6898357c` reports `experiments_count: 15` and has exactly 15 steps,
    // of which one is an OBSERVATION — and the local fallback counts PROFILE
    // and HYPOTHESIS rows too. Neither is a count of experiments, so neither is
    // labelled as one.
    ['steps', prog?.experiments_count ?? activeProject?.steps.length],
    ['ruled out', prog?.rejected_explanations_count ?? ruledOut.length],
    ['open questions', prog?.unresolved_questions_count ?? uncertain.length],
    ['models', prog?.models_count ?? models.length],
    ['artifacts', prog?.artifacts_count],
  ];

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="pane-header flex shrink-0 items-center gap-2">
        <span className="t-sm font-medium text-[var(--text-secondary)]">Brief</span>
        {loading && <Loader2 className="h-3 w-3 animate-spin text-[var(--text-faint)]" />}
        {synth?.generated_at && !loading && (
          <span className="t-2xs font-mono text-[var(--text-faint)]">
            read {synth.generated_at.slice(11, 16)}
          </span>
        )}
        <button
          onClick={() => void load()}
          title="Re-read the brief"
          className="btn-ghost ml-auto p-1 text-[var(--text-faint)]"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
        {tabs}
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-3">
        {error ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <AlertTriangle className="h-4.5 w-4.5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Could not read the brief</span>
            <p className="empty-state-body">
              {error} Nothing has been lost — this is unread, not empty.
            </p>
          </div>
        ) : nothingYet ? (
          <div className="empty-state">
            <span className="empty-state-glyph">
              <Sparkles className="h-4.5 w-4.5" strokeWidth={1.5} />
            </span>
            <span className="empty-state-title">Nothing concluded yet</span>
            <p className="empty-state-body">
              When a run finishes, what it found, what it ruled out and what it is still
              unsure of are written here — with the evidence each one rests on.
            </p>
          </div>
        ) : (
          <>
            {/* What the run was for, and its shape in six numbers. */}
            {(synth?.objective || activeProject?.objective) && (
              <p className="t-md text-[var(--text-primary)]">
                {synth?.objective || activeProject?.objective}
              </p>
            )}
            <div className="grid grid-cols-3 gap-px overflow-hidden rounded-[var(--radius)] border border-[var(--line-faint)] bg-[var(--line-faint)]">
              {counts.map(([label, n]) => (
                <div key={label} className="bg-[var(--surface-1)] px-2 py-2">
                  <div className="t-md font-mono text-[var(--text-primary)]">
                    {typeof n === 'number' ? n : '—'}
                  </div>
                  <div className="t-2xs text-[var(--text-muted)]">{label}</div>
                </div>
              ))}
            </div>

            <Section
              title="What I found"
              count={findings.length}
              empty="No hypothesis survived its test in this run."
            >
              <div className="space-y-2">
                {findings.map((f) => (
                  <FindingCard key={f.id} finding={f} />
                ))}
              </div>
            </Section>

            <Section
              title="What I ruled out"
              count={ruledOut.length}
              empty="Nothing was tested and rejected — every hypothesis this run raised survived, which is itself worth knowing."
            >
              <div className="space-y-1">
                {ruledOut.map((r) => (
                  <div key={r.id} className="row-quiet ">
                    <div className="t-sm text-[var(--text-secondary)]">{r.hypothesis_statement}</div>
                    <div className="t-2xs mt-1 text-[var(--text-muted)]">{r.rejection_reason}</div>
                    {r.counter_evidence && (
                      <div className="t-2xs mt-1 font-mono text-[var(--text-faint)]">
                        {r.counter_evidence}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Section>

            <Section
              title="What I am not sure about"
              count={uncertain.length}
              empty="No open question was recorded for this run."
            >
              <div className="space-y-1">
                {uncertain.map((q) => (
                  <div key={q.id} className="row-quiet ">
                    <div className="flex items-baseline gap-2">
                      <HelpCircle className="h-3 w-3 shrink-0 translate-y-0.5 text-[var(--text-faint)]" />
                      <span className="t-sm min-w-0 flex-1 text-[var(--text-secondary)]">
                        {q.question}
                      </span>
                      {q.severity && (
                        <Chip tone={q.severity === 'CRITICAL' ? 'caution' : 'plain'}>
                          {q.severity.toLowerCase()}
                        </Chip>
                      )}
                    </div>
                    <div className="t-2xs mt-1 pl-4 text-[var(--text-muted)]">
                      {q.why_uncertain}
                    </div>
                    {q.potential_confounders?.length > 0 && (
                      <div className="t-2xs mt-1 pl-4 font-mono text-[var(--text-faint)]">
                        {q.potential_confounders.join(' · ')}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Section>

            {models.length > 0 && (
              <Section title="Models trained" count={models.length}>
                <div className="space-y-1">
                  {models.map((m) => (
                    <div key={m.id} className="row-quiet flex items-baseline gap-2 ">
                      <span className="t-sm min-w-0 flex-1 truncate text-[var(--text-secondary)]">
                        {m.name || m.algorithm}
                      </span>
                      {/* A missing number is shown as missing. The metric name
                          travels with the score, because a bare 0.189 means
                          nothing without the test it came from. */}
                      <span className="t-2xs shrink-0 font-mono text-[var(--text-faint)]">
                        {typeof m.metricScore === 'number'
                          ? m.metricScore.toFixed(3)
                          : m.rejectionReason
                            ? 'not run'
                            : '—'}
                      </span>
                    </div>
                  ))}
                  {models[0]?.metricName && (
                    <p className="t-2xs px-2 pt-1 text-[var(--text-faint)]">
                      {models[0].metricName}
                    </p>
                  )}
                </div>
              </Section>
            )}

            <Section title="What I would test next" count={next.length} empty="No next step was proposed.">
              <div className="space-y-1">
                {next.map((a) => (
                  <div key={a.id} className="row-quiet ">
                    <div className="t-sm text-[var(--text-secondary)]">{a.title}</div>
                    <div className="t-2xs mt-1 text-[var(--text-muted)]">
                      {a.rationale}
                    </div>
                  </div>
                ))}
              </div>
            </Section>

            {/* The evidence, kept behind a disclosure because it is long and
                because it is the thing you open when you doubt a number. */}
            {(evidence.length > 0 || synth?.verifiable_stdout_summary) && (
              <Section title="Evidence" count={evidence.length}>
                <details>
                  <summary className="t-sm cursor-pointer list-none text-[var(--text-muted)] transition-colors hover:text-[var(--text-secondary)]">
                    {evidence.filter((e) => e.is_verified).length} of {evidence.length} traces
                    matched the sandbox output — show them
                  </summary>
                  <div className="mt-1 space-y-1">
                    {evidence.slice(0, 20).map((e, i) => (
                      <div key={i} className="inset-well px-2 py-1">
                        <div className="flex items-baseline gap-2">
                          <span className="t-2xs min-w-0 flex-1 text-[var(--text-secondary)]">
                            {e.fact_statement}
                          </span>
                          {e.is_verified ? (
                            <Check className="h-3 w-3 shrink-0 text-[var(--text-muted)]" />
                          ) : (
                            <XIcon className="h-3 w-3 shrink-0" style={{ color: 'var(--caution)' }} />
                          )}
                        </div>
                        {e.raw_snippet && (
                          <pre className="t-2xs mt-1 max-h-32 overflow-y-auto overflow-x-hidden whitespace-pre-wrap [overflow-wrap:anywhere] font-mono text-[var(--text-faint)]">
                            {e.raw_snippet}
                          </pre>
                        )}
                      </div>
                    ))}
                    {evidence.length > 20 && (
                      <p className="t-2xs text-[var(--text-faint)]">
                        {evidence.length - 20} more not shown.
                      </p>
                    )}
                  </div>
                </details>
              </Section>
            )}
          </>
        )}
      </div>
    </div>
  );
};
