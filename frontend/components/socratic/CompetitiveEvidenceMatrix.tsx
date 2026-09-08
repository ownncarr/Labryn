'use client';

import React, { useState } from 'react';
import { useLabryn } from '@/lib/store';
import {
  ShieldAlert,
  HelpCircle,
  FlaskConical,
  Scale,
  Sparkles,
  ArrowRight,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Sliders,
  Play,
  Layers,
} from 'lucide-react';
import { CompetingHypothesis, HypothesisChallenge } from '@/types/labryn';

interface CompetitiveEvidenceMatrixProps {
  onDispatchExperiment?: (experimentDescription: string) => void;
}

export const CompetitiveEvidenceMatrix: React.FC<CompetitiveEvidenceMatrixProps> = ({
  onDispatchExperiment,
}) => {
  const {
    activeProject,
    hypothesisChallenge,
    runHypothesisChallenge,
    submitCustomPrompt,
  } = useLabryn();

  const [inputHypothesis, setInputHypothesis] = useState(
    hypothesisChallenge?.primary_hypothesis || 'Variable support_tickets causes customer churn'
  );
  const [loading, setLoading] = useState(false);
  const [activeHypothesisDetail, setActiveHypothesisDetail] = useState<CompetingHypothesis | null>(null);

  const handleChallenge = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputHypothesis.trim()) return;
    setLoading(true);
    await runHypothesisChallenge(inputHypothesis.trim());
    setLoading(false);
  };

  const handleDispatch = (desc: string) => {
    if (onDispatchExperiment) {
      onDispatchExperiment(desc);
    } else {
      submitCustomPrompt(`Discrimination Experiment: ${desc}`);
    }
  };

  // Fallback initial challenge state if not yet invoked
  const challenge: HypothesisChallenge = hypothesisChallenge || {
    primary_hypothesis: inputHypothesis,
    credibility_verdict: 'PLAUSIBLE_BUT_CONFOUNDED',
    critical_vulnerabilities: [
      'Assumes direct linear causality without controlling for interaction latency.',
      'Potential for survivorship bias if terminated records are excluded.',
      "May exhibit Simpson's paradox across disparate account sizes.",
    ],
    competing_hypotheses: [
      {
        id: 'comp-1',
        name: 'Hypothesis B: Latent Usage Decay',
        statement: 'The observed effect is driven by prior activity decline rather than the stated variable.',
        underlying_mechanism: 'Pre-existing disengagement precedes the observed trigger by several billing cycles.',
        risk_of_false_attribution: 'High if interaction latency is not lagged.',
        falsification_test: 'Cross-tabulate trigger occurrence against 30-day pre-trigger login trajectories.',
        support_score: 0.68,
        status: 'UNDER_TEST',
      },
      {
        id: 'comp-2',
        name: "Hypothesis C: Subgroup Simpson's Paradox",
        statement: 'The relationship is positive in aggregate but inverts or vanishes across enterprise tiers.',
        underlying_mechanism: 'Heterogeneous cohort dynamics mask opposing effects.',
        risk_of_false_attribution: 'Severe if global average masks high-value enterprise divergence.',
        falsification_test: 'Stratify sample across customer tiers and compute separate per-cohort coefficients.',
        support_score: 0.81,
        status: 'SUPPORTED',
      },
      {
        id: 'comp-3',
        name: 'Hypothesis D: Temporal / Seasonal Confounder',
        statement: 'Both variables covary with calendar time or contract renewal anniversaries.',
        underlying_mechanism: 'Periodic accounting boundaries induce artificial correlation.',
        risk_of_false_attribution: 'Extreme if data spans multiple quarters without seasonal differencing.',
        falsification_test: 'Perform time-differencing and test autocorrelation on residual errors.',
        support_score: 0.35,
        status: 'DISPROVEN',
      },
    ],
    discrimination_experiment:
      'Run a stratified cross-tabulation and lag-regression sandbox script to test whether the primary hypothesis holds after controlling for Usage Decay and Cohort Tier.',
  };

  const getVerdictBadge = (verdict: string) => {
    switch (verdict) {
      case 'STRONGLY_SUPPORTED':
        return (
          <span className="px-2.5 py-0.5 rounded bg-emerald-950/80 border border-emerald-700/80 text-emerald-300 font-mono text-[10px] font-semibold flex items-center gap-1.5">
            <CheckCircle2 className="w-3 h-3 text-emerald-400" />
            <span>Strongly Supported</span>
          </span>
        );
      case 'WEAKLY_SUPPORTED':
        return (
          <span className="px-2.5 py-0.5 rounded bg-rose-950/80 border border-rose-700/80 text-rose-300 font-mono text-[10px] font-semibold flex items-center gap-1.5">
            <XCircle className="w-3 h-3 text-rose-400" />
            <span>Weakly Supported</span>
          </span>
        );
      case 'PLAUSIBLE_BUT_CONFOUNDED':
      default:
        return (
          <span className="px-2.5 py-0.5 rounded bg-amber-950/80 border border-amber-700/80 text-amber-300 font-mono text-[10px] font-semibold flex items-center gap-1.5">
            <AlertTriangle className="w-3 h-3 text-amber-400" />
            <span>Plausible But Confounded</span>
          </span>
        );
    }
  };

  return (
    <div className="space-y-4 animate-fade-in text-slate-200 text-xs">
      {/* Top Header & Hypothesis Input Form */}
      <div className="p-4 bg-[#12141a] border border-[#232737] rounded-lg space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Scale className="w-4 h-4 text-violet-400" />
            <h2 className="text-sm font-semibold tracking-tight text-slate-100">
              Competitive Evidence Matrix &amp; Hypothesis Space
            </h2>
          </div>
          <span className="text-[10px] font-mono text-slate-400">
            Non-Sycophantic Hypothesis Testing
          </span>
        </div>

        <form onSubmit={handleChallenge} className="flex gap-2">
          <input
            type="text"
            value={inputHypothesis}
            onChange={(e) => setInputHypothesis(e.target.value)}
            placeholder="State a causal hypothesis (e.g. Variable X causes Y, or Feature A drives churn)..."
            className="flex-1 bg-[#161822] border border-[#272b3c] focus:border-violet-400 rounded px-3 py-1.5 text-slate-200 text-xs outline-hidden placeholder:text-slate-500 font-sans"
          />
          <button
            type="submit"
            disabled={loading || !inputHypothesis.trim()}
            className="px-3.5 py-1.5 rounded bg-violet-600 hover:bg-violet-500 text-white font-medium flex items-center gap-1.5 transition-colors disabled:opacity-50 shrink-0 shadow-xs"
          >
            {loading ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Sparkles className="w-3.5 h-3.5" />
            )}
            <span>Challenge with Jarvis</span>
          </button>
        </form>
      </div>

      {/* Credibility Verdict & Critical Vulnerabilities Card */}
      <div className="p-4 bg-[#141620] border border-[#262b3c] rounded-lg space-y-3">
        <div className="flex items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="text-[10px] font-mono text-slate-400 uppercase tracking-wider font-semibold">
              Primary Hypothesis Tested:
            </div>
            <div className="text-xs font-medium text-slate-100 italic">
              &ldquo;{challenge.primary_hypothesis}&rdquo;
            </div>
          </div>
          <div className="shrink-0">{getVerdictBadge(challenge.credibility_verdict)}</div>
        </div>

        {/* Vulnerabilities Callout */}
        <div className="p-3 bg-[#191c28] border border-[#2a3044] rounded-md space-y-1.5">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-amber-300">
            <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
            <span>Critical Epistemic Vulnerabilities Uncovered:</span>
          </div>
          <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-5 font-sans">
            {challenge.critical_vulnerabilities.map((v, i) => (
              <li key={i}>{v}</li>
            ))}
          </ul>
        </div>
      </div>

      {/* The Evidence Matrix Table (Hypothesis A vs Competing Explanations) */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Layers className="w-3.5 h-3.5 text-slate-400" />
            <span>Competing Explanations Matrix ({challenge.competing_hypotheses.length})</span>
          </div>
          <span className="text-[10px] font-mono text-slate-500">
            Ranked by Empirical Feasibility
          </span>
        </div>

        <div className="border border-[#232737] rounded-lg overflow-hidden bg-[#101218]">
          <table className="w-full text-left border-collapse text-[11px] font-mono">
            <thead>
              <tr className="bg-[#151722] border-b border-[#232737] text-slate-400">
                <th className="p-2.5">Hypothesis / Mechanism</th>
                <th className="p-2.5">Risk of False Attribution</th>
                <th className="p-2.5">Falsification Test</th>
                <th className="p-2.5">Evidence Score</th>
                <th className="p-2.5">Status</th>
              </tr>
            </thead>
            <tbody>
              {challenge.competing_hypotheses.map((hyp) => {
                const score = hyp.support_score !== undefined ? hyp.support_score : 0.65;
                return (
                  <tr
                    key={hyp.id}
                    onClick={() => setActiveHypothesisDetail(hyp)}
                    className="border-b border-[#1c1f2b] hover:bg-[#161924] transition-colors cursor-pointer"
                  >
                    <td className="p-2.5 max-w-xs">
                      <div className="font-semibold text-slate-200 text-xs">{hyp.name}</div>
                      <div className="text-[10px] text-slate-400 font-sans mt-0.5 line-clamp-2">
                        {hyp.statement}
                      </div>
                      <div className="text-[9px] text-slate-500 italic mt-0.5">
                        Mech: {hyp.underlying_mechanism}
                      </div>
                    </td>
                    <td className="p-2.5 max-w-[180px]">
                      <span className="text-amber-400/90 font-sans text-[10px]">
                        {hyp.risk_of_false_attribution}
                      </span>
                    </td>
                    <td className="p-2.5 max-w-xs font-sans text-[10px] text-slate-300">
                      {hyp.falsification_test}
                    </td>
                    <td className="p-2.5">
                      <div className="space-y-1">
                        <span className="font-bold text-slate-200">
                          {(score * 100).toFixed(0)}%
                        </span>
                        <div className="w-16 h-1.5 bg-[#202534] rounded-full overflow-hidden">
                          <div
                            className="h-full bg-violet-400 rounded-full"
                            style={{ width: `${score * 100}%` }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="p-2.5">
                      {hyp.status === 'SUPPORTED' ? (
                        <span className="px-1.5 py-0.5 rounded bg-emerald-950/70 border border-emerald-800/60 text-emerald-300 text-[9px]">
                          SUPPORTED
                        </span>
                      ) : hyp.status === 'DISPROVEN' ? (
                        <span className="px-1.5 py-0.5 rounded bg-rose-950/70 border border-rose-800/60 text-rose-300 text-[9px]">
                          REFUTED
                        </span>
                      ) : (
                        <span className="px-1.5 py-0.5 rounded bg-amber-950/70 border border-amber-800/60 text-amber-300 text-[9px]">
                          TESTING
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Definitive Discrimination Experiment Box */}
      {challenge.discrimination_experiment && (
        <div className="p-4 bg-[#151926] border border-violet-800/50 rounded-lg space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <FlaskConical className="w-4 h-4 text-violet-400" />
              <span className="font-semibold text-violet-200 text-xs">
                Definitive Discrimination Experiment (Eliminate Ambiguity)
              </span>
            </div>
            <span className="px-2 py-0.5 rounded bg-violet-950/70 border border-violet-700/60 text-violet-300 font-mono text-[9px]">
              Ready for Sandbox
            </span>
          </div>

          <p className="text-[11px] text-slate-300 leading-relaxed font-sans">
            {challenge.discrimination_experiment}
          </p>

          <div className="pt-1 flex items-center justify-end">
            <button
              type="button"
              onClick={() => handleDispatch(challenge.discrimination_experiment)}
              className="px-3.5 py-1.5 rounded bg-violet-600 hover:bg-violet-500 text-white font-medium text-xs flex items-center gap-1.5 transition-colors shadow"
            >
              <Play className="w-3 h-3 fill-current" />
              <span>Dispatch Discrimination Experiment</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
