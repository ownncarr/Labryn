'use client';

/**
 * THE RUN INSPECTOR — persistence, as a product feature.
 *
 * Wave 3 items 11 and 14, which the roadmap calls "two faces of one read
 * path", so they are one screen with two tabs rather than two screens.
 *
 * WHY A FULL PAGE. A run graph is document-scale — twelve node kinds, seven
 * edge kinds, one row per artifact version — and it is also the artifact a
 * reviewer opens four months later without being in a run at all. The
 * reproduction ledger went to a 25rem rail first and a claim rendered as the
 * letter "A"; this is the same shape of content.
 *
 * READ-ONLY, AND THAT IS THE DESIGN. Item 14 asks for "replay buttons" and a
 * replay is a WRITE that spends the budget again. What is offered here is the
 * one replay somebody already consented to — the saved pipeline the run left
 * behind, if it left one — as a link to the route that already owns it. There
 * is deliberately no control on this page that starts a run.
 *
 * Nothing here computes a verdict, a count or a reason. Every field is some
 * engine's own answer relayed by `GET /api/runs/inspect`, which is why a
 * section that comes back empty says WHY it is empty instead of rendering as
 * "this run had none".
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, ArrowLeft, Loader2, Search } from 'lucide-react';

import type { CapabilityReport, RunInspection, RunSummary } from '@/lib/api';
import { fetchCapabilities, fetchRunInspection, fetchRuns } from '@/lib/api';
import { outcomeWords } from '@/lib/run';
// The three tiers live in their own file so a render probe can import them
// and assert a declaration never comes out looking like a verification.
import { BindingRow, SlotCheckList } from '@/components/inspect/relevance';
import { useLabryn } from '@/lib/store';

const NONE = '—';

/** The five verdicts `run_graph.attest` can return, and what each one MEANS to
 *  somebody reading a table. `modified` is the dangerous one: a tracked path
 *  holding content no run produced is someone editing an output between the
 *  run and the review. */
const VERDICT_SENSE: Record<string, string> = {
  registered: 'the bytes on disk are bytes a run recorded',
  modified: 'tracked path, content no run ever produced',
  superseded: 'recorded, but not the version cited',
  untracked: 'a real file no run recorded',
  missing: 'nothing on disk',
};

function Section({
  title,
  count,
  empty,
  children,
}: {
  title: string;
  count?: number;
  /** Why this is empty. Rendered INSTEAD of a blank panel, because a section
   *  that is simply absent reads as "this run had none". */
  empty?: string;
  children?: React.ReactNode;
}) {
  return (
    <section className="panel flex flex-col gap-2 p-3">
      <header className="flex items-baseline justify-between gap-2">
        <h2 className="t-sm font-medium text-[var(--text-primary)]">{title}</h2>
        {typeof count === 'number' && (
          <span className="t-xs text-[var(--text-tertiary)]">{count}</span>
        )}
      </header>
      {empty ? (
        <p className="t-xs text-[var(--text-tertiary)]">{empty}</p>
      ) : (
        children
      )}
    </section>
  );
}

function RunView({ data }: { data: RunInspection }) {
  const kindCounts = useMemo(() => {
    const out: Record<string, number> = {};
    for (const node of data.graph.nodes) out[node.kind] = (out[node.kind] ?? 0) + 1;
    return out;
  }, [data.graph.nodes]);

  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Section title="Answer">
        <p className="t-sm text-[var(--text-secondary)]">{data.answer || NONE}</p>
        {/* WORDS, NOT CODES. `partial · max_steps_partial` is two field
            values; the reader is owed what they mean. The code stays on the
            tooltip for whoever is matching it against a ledger. */}
        <p
          className="t-xs text-[var(--text-tertiary)]"
          title={[data.status, data.failures.stoppedReason].filter(Boolean).join(' · ')}
        >
          {outcomeWords(data.status).label}
          {data.failures.stoppedReason ? ` — ${outcomeWords(data.status).sentence}` : ''}
        </p>
      </Section>

      <Section title="Run graph" count={data.graph.nodeCount}>
        <p className="t-xs text-[var(--text-tertiary)]">
          {data.graph.nodeCount} nodes · {data.graph.edgeCount} edges
          {data.graph.truncated ? ' · truncated' : ''}
        </p>
        <ul className="t-xs flex flex-wrap gap-1">
          {/* The LEGEND is the engine's own vocabulary, served with the
              payload. A hand-written list here would be a second copy of
              `run_graph.NODE_KINDS` and would go stale on the day a
              thirteenth kind is written. */}
          {data.graph.nodeKinds.map((kind) => (
            <li
              key={kind}
              className={
                kindCounts[kind]
                  ? 'chip-quiet px-2 py-0.5'
                  : 'chip-quiet px-2 py-0.5 opacity-40'
              }
              title={kindCounts[kind] ? `${kindCounts[kind]} in this run` : 'none in this run'}
            >
              {kind} {kindCounts[kind] ?? 0}
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Artifacts"
        count={data.artifacts.length}
        empty={data.artifacts.length ? undefined : 'this run recorded no file at all'}
      >
        <table className="t-xs w-full">
          <tbody>
            {data.artifacts.map((a) => (
              <tr key={a.nodeId} className="align-top">
                <td className="py-1 pr-2 text-[var(--text-secondary)]">{a.path}</td>
                <td className="py-1 pr-2 text-[var(--text-tertiary)]">
                  {a.type} · {a.typeBasis}
                </td>
                <td className="py-1">
                  <span
                    className={a.current.verdict === 'modified' ? 'tag tag-withheld' : 'tag'}
                    title={VERDICT_SENSE[a.current.verdict] ?? ''}
                  >
                    {a.current.verdict}
                  </span>
                  {/* THE HONESTY LINE, and it is not decoration. The
                      verification gate never inspected this hash — its
                      identifier pattern stops at 48 characters and a sha256 is
                      64 — so the badge above is a registry verdict and not a
                      checked claim. Saying so is the difference between a
                      badge and a lie. */}
                  {!a.current.checkedByGate && (
                    <span
                      className="t-xs ml-1 text-[var(--text-tertiary)]"
                      title={a.current.checkedByGateNote}
                    >
                      unchecked by the gate
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section
        title="Evidence"
        count={data.evidence.length}
        /* The empty state IS the explanation. `Section` renders `empty`
           INSTEAD of its children, so a note placed in the body below would
           never appear on exactly the runs that need it — which is the whole
           class of defect this page exists to make visible. */
        empty={data.evidence.length ? undefined : data.evidenceNote}
      >
        <ul className="t-xs flex flex-col gap-1">
          {data.evidence.map((e) => (
            <li key={e.nodeId} className="text-[var(--text-secondary)]">
              step {e.step} · {e.tool} → {e.kind}
            </li>
          ))}
        </ul>
        {/* ONLY WHEN THE SERVER SENDS ONE. This used to render the key
            unconditionally, when the API hard-coded "no writer exists yet" for
            both kinds. A writer landed and the sentence became false while it
            was still on screen, so the API now derives the key from the data
            and omits it once anything has written that kind. An absent key
            means "this run had none", which the empty panel already says. */}
        {data.unwrittenNodeKinds.evidence && (
          <p className="t-xs text-[var(--text-tertiary)]">
            {data.unwrittenNodeKinds.evidence}
          </p>
        )}

      </Section>

      <Section
        title="Claims"
        count={data.claims.length}
        empty={
          data.claims.length
            ? undefined
            : 'the gate recorded no verdict against this run’s finding'
        }
      >
        <ul className="t-xs flex flex-col gap-1">
          {data.claims.map((c) => (
            <li key={c.id} className="text-[var(--text-secondary)]">
              {c.gate?.summary ?? c.findingId}
            </li>
          ))}
        </ul>
        {data.unwrittenNodeKinds.claim && (
          <p className="t-xs text-[var(--text-tertiary)]">{data.unwrittenNodeKinds.claim}</p>
        )}
      </Section>

      {/* WAVE 4 ITEMS 2, 3 AND 16 -- and it renders findings, never a verdict.
          Nothing on this panel blocks, re-judges or contradicts the gate: the
          gate's answer is the Claims panel beside it, and the question here is
          the different one it was never able to ask. */}
      <Section
        title="Does this answer the question?"
        count={data.relevance.checks.length}
        empty={data.relevance.contract ? undefined : data.relevance.note}
      >
        {data.relevance.contract && (
          <>
            <p className="t-xs text-[var(--text-tertiary)]">
              {data.relevance.contract.answerType}
              {data.relevance.contract.subjects.length
                ? ` · about ${data.relevance.contract.subjects.join(', ')}`
                : ''}
              {data.relevance.contract.aggregation !== 'none'
                ? ` · as a ${data.relevance.contract.aggregation}`
                : ''}
              {data.relevance.contract.unit ? ` · in ${data.relevance.contract.unit}` : ''}
            </p>
            {data.relevance.contract.constraints.map((c) => (
              <p key={`${c.kind}:${c.field}`} className="t-xs text-[var(--text-tertiary)]">
                {c.kind}: {c.field} {c.op} {c.value}
              </p>
            ))}
            {/* PARSED=FALSE IS NOT AN ERROR AND IS NOT A PASS. It is a run with
                no provider for the extraction; every check over it is
                UNCHECKED, which the rows below already say one at a time. */}
            {!data.relevance.contract.parsed && (
              <p className="t-xs text-[var(--text-tertiary)]">
                the question was never parsed into a contract
                {data.relevance.contract.notes.length
                  ? ` — ${data.relevance.contract.notes.join('; ')}`
                  : ''}
              </p>
            )}
          </>
        )}

        {/* THE LIMIT OF THE CHECK TRAVELS WITH THE CHECK. A diagnostic whose
            limits live only in a docstring is one that gets over-trusted --
            the same reason the reachability ceiling is printed on the
            capability panel. */}
        <SlotCheckList checks={data.relevance.checks} note={data.relevance.checkNote} />

        {data.relevance.bindings ? (
          <>
            <p className="t-xs text-[var(--text-tertiary)]">
              {data.relevance.bindings.groundedCount} of{' '}
              {data.relevance.bindings.citeCount} cites grounded
            </p>
            <ul className="t-xs flex flex-col gap-2">
              {data.relevance.bindings.cites.map((b, i) => (
                <BindingRow
                  key={`${b.slot}-${b.ref}-${i}`}
                  b={b}
                  absent={data.relevance.unverifiedTiers.slotVerified}
                />
              ))}
            </ul>
            {data.relevance.bindings.unansweredSlots.length > 0 && (
              <p className="t-xs text-[var(--text-tertiary)]">
                declared unanswered: {data.relevance.bindings.unansweredSlots.join(', ')}
              </p>
            )}
            {/* `null` means no contract was filed, which is a different answer
                from an empty list and is not rendered as one. */}
            {data.relevance.bindings.uncitedContractFields &&
              data.relevance.bindings.uncitedContractFields.length > 0 && (
                <p className="t-xs text-[var(--text-tertiary)]">
                  no cite reached:{' '}
                  {data.relevance.bindings.uncitedContractFields.join(', ')}
                </p>
              )}
          </>
        ) : (
          <p className="t-xs text-[var(--text-tertiary)]">
            this run bound no claim to a slot, so there is nothing to show the three
            tiers of
          </p>
        )}
      </Section>

      <Section
        title="Obligations"
        count={data.obligations.length}
        empty={
          data.obligations.length
            ? undefined
            : 'this run executed every step it pre-registered'
        }
      >
        <ul className="t-xs flex flex-col gap-2">
          {data.obligations.map((o, i) => (
            <li key={`${o.planStep}-${i}`} className="text-[var(--text-secondary)]">
              <span className="text-[var(--text-primary)]">
                step {o.planStep} · {o.action}
              </span>
              {/* `unexplained` is the ONLY one of the three reasons that is the
                  run's own fault. The others are the harness reporting its own
                  limits, and colouring them the same way turns a report into
                  an accusation. */}
              <span className={o.reason === 'unexplained' ? 'tag tag-withheld ml-1' : 'tag ml-1'}>
                {o.reason ?? 'no reason recorded'}
              </span>
              <div className="text-[var(--text-tertiary)]">{o.purpose || o.detail}</div>
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Failures"
        count={data.failures.steps.length}
        empty={
          data.failures.steps.length ||
          data.failures.runError ||
          data.failures.unattested.length
            ? undefined
            : 'no step raised, nothing blocked the answer, and every file this run touched still matches what it recorded'
        }
      >
        <ul className="t-xs flex flex-col gap-1">
          {data.failures.steps.map((f) => (
            <li key={f.nodeId} className="text-[var(--text-secondary)]">
              step {f.step} · {f.tool} · {f.errorClass || 'no class recorded'}
            </li>
          ))}
          {data.failures.runError && (
            <li className="text-[var(--text-secondary)]">{data.failures.runError}</li>
          )}
          {data.failures.unattested.map((u) => (
            <li key={u.path} className="text-[var(--text-secondary)]">
              {u.path} is {u.verdict} — it changed while the run was still reasoning about it
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Replay" count={data.replay.steps.length}>
        {data.replay.pipelineId ? (
          <Link href="/pipelines" className="btn-ghost t-xs inline-flex px-2 py-1">
            Run the saved pipeline {data.replay.pipelineId}
          </Link>
        ) : (
          <p className="t-xs text-[var(--text-tertiary)]">
            {data.replay.pipelineNote ||
              'this run left no saved pipeline, so there is nothing that can be re-run as itself'}
          </p>
        )}
        <ul className="t-xs flex flex-col gap-1">
          {data.replay.steps.map((s) => (
            <li key={s.tool} className="text-[var(--text-secondary)]">
              <span className={s.replayable ? 'tag' : 'tag tag-withheld'}>
                {s.replayable ? 'replayable' : 'not replayable'}
              </span>{' '}
              {s.tool}
              {!s.replayable && s.reason && (
                <div className="text-[var(--text-tertiary)]">{s.reason}</div>
              )}
            </li>
          ))}
        </ul>
        <p className="t-xs text-[var(--text-tertiary)]">{data.replay.note}</p>
      </Section>
    </div>
  );
}

function CapabilityView({ report }: { report: CapabilityReport }) {
  return (
    <div className="flex flex-col gap-3">
      <Section title="Reachability">
        <p className="t-sm text-[var(--text-secondary)]">
          {report.reachability.reachable} reachable · {report.reachability.unreachable} not
          reachable · as of {report.reachability.asOf}
        </p>
        {/* THE CEILING, ON THE SCREEN. A diagnostic whose limits live only in a
            docstring is a diagnostic that gets over-trusted. */}
        <p className="t-xs text-[var(--text-tertiary)]">{report.reachability.ceiling}</p>
        {report.selectedNext && (
          <p className="t-xs text-[var(--text-secondary)]">
            selected next: <span className="text-[var(--text-primary)]">{report.selectedNext}</span>
          </p>
        )}
      </Section>

      <Section title="Capabilities" count={report.total}>
        <table className="t-xs w-full">
          <tbody>
            {report.capabilities.map((c) => (
              <tr key={c.id} className="align-top">
                <td className="py-1 pr-2 text-[var(--text-primary)]">{c.id}</td>
                <td className="py-1 pr-2 text-[var(--text-tertiary)]">
                  {c.evidence || 'produces no evidence'}
                </td>
                <td className="py-1 pr-2">
                  {/* TWO BADGES, NEVER ONE. `available` is about the
                      environment; `reachable` is about whether a run is ever
                      offered the door. Collapsing them is how a capability
                      with a perfect environment and no route reads as fine. */}
                  <span className={c.available ? 'tag' : 'tag tag-withheld'} title={c.reason}>
                    {c.available ? 'available' : 'unavailable'}
                  </span>{' '}
                  <span
                    className={c.reachable ? 'tag' : 'tag tag-withheld'}
                    title={c.unreachableReason}
                  >
                    {c.reachable ? 'reachable' : 'unreachable'}
                  </span>
                </td>
                <td className="py-1 text-[var(--text-tertiary)]">
                  {c.reachable ? c.agentTool || NONE : c.unreachableReason}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
    </div>
  );
}

export default function InspectPage() {
  const { activeProject } = useLabryn();
  const projectId = activeProject?.id ?? '';
  const [tab, setTab] = useState<'runs' | 'capabilities'>('runs');
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [runId, setRunId] = useState('');
  const [data, setData] = useState<RunInspection | null>(null);
  const [report, setReport] = useState<CapabilityReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  // Hydration guard: the open workspace is restored from localStorage, so the
  // server render has no project and the first client render does.
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);

  const say = useCallback((e: unknown) => {
    setError(e instanceof Error ? e.message : 'That could not be read');
  }, []);

  useEffect(() => {
    if (!projectId) return;
    fetchRuns(projectId).then(setRuns).catch(say);
  }, [projectId, say]);

  useEffect(() => {
    if (tab !== 'capabilities' || report) return;
    fetchCapabilities({ projectId: projectId || undefined })
      .then(setReport)
      .catch(say);
  }, [tab, report, projectId, say]);

  const open = useCallback(
    (id: string) => {
      setRunId(id);
      setLoading(true);
      setError(null);
      fetchRunInspection(projectId, id)
        .then(setData)
        .catch(say)
        .finally(() => setLoading(false));
    },
    [projectId, say]
  );

  return (
    <div className="app-ground min-h-full">
      <div className="page-shell flex flex-col gap-3">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Link href="/analysis" className="chip-quiet inline-flex items-center gap-1 px-2 py-1">
              <ArrowLeft className="h-3 w-3" strokeWidth={1.5} />
              Investigation
            </Link>
            <h1 className="t-md inline-flex items-center gap-2 font-medium">
              <Search className="h-4 w-4" strokeWidth={1.5} />
              Inspector
            </h1>
          </div>
          <div className="flex gap-1">
            {(['runs', 'capabilities'] as const).map((name) => (
              <button
                key={name}
                type="button"
                onClick={() => setTab(name)}
                className={
                  tab === name
                    ? 'btn-ghost t-sm rounded-[var(--radius)] px-2 py-1 text-[var(--text-primary)]'
                    : 'btn-ghost t-sm rounded-[var(--radius)] px-2 py-1 text-[var(--text-tertiary)]'
                }
              >
                {name}
              </button>
            ))}
          </div>
        </header>

        {error && (
          <p className="t-sm inline-flex items-center gap-1 text-[var(--text-secondary)]">
            <AlertTriangle className="h-3 w-3" strokeWidth={1.5} />
            {error}
          </p>
        )}

        {tab === 'capabilities' ? (
          report ? (
            <CapabilityView report={report} />
          ) : (
            <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} />
          )
        ) : !ready ? null : !projectId ? (
          <p className="t-sm text-[var(--text-tertiary)]">
            Open a workspace to inspect its runs.
          </p>
        ) : (
          <>
            {/* EVERY run, not the latest one. That is the whole point of this
                screen: the other five were recorded completely and could not
                be opened. */}
            <ul className="flex flex-wrap gap-1">
              {runs.map((r) => (
                <li key={r.id}>
                  <button
                    type="button"
                    onClick={() => open(r.id)}
                    className={
                      runId === r.id
                        ? 'chip-quiet px-2 py-1 text-[var(--text-primary)]'
                        : 'chip-quiet px-2 py-1 text-[var(--text-tertiary)]'
                    }
                    title={r.objective}
                  >
                    {outcomeWords(r.status).label} · {r.stepCount} steps · {r.startedAt ?? r.id}
                  </button>
                </li>
              ))}
            </ul>
            {runs.length === 0 && (
              <p className="t-sm text-[var(--text-tertiary)]">
                This workspace has not run anything yet.
              </p>
            )}
            {loading && <Loader2 className="h-4 w-4 animate-spin" strokeWidth={1.5} />}
            {data && !loading && <RunView data={data} />}
          </>
        )}
      </div>
    </div>
  );
}
