'use client';

import React, { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Cpu, FolderOpen, RefreshCw, Server, Shield } from 'lucide-react';
import { BACKEND, fetchSystemStatusAPI } from '@/lib/api';
import type { SystemStatus } from '@/lib/api';

/**
 * System status — read-only by design.
 *
 * This page used to offer API-key fields, live model discovery and sandbox
 * limit dropdowns. None of it reached the backend: every control wrote to
 * localStorage and nothing ever read it back, so the page displayed a
 * configuration the harness was not using. The harness reads its provider and
 * its limits from backend/.env, so the honest page is one that reports what is
 * actually in force and says where to change it.
 */

function Row({ label, value, mono = true }: { label: string; value: React.ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-2 border-b border-[color:var(--line-faint)] last:border-0">
      <span className="t-xs shrink-0" style={{ color: 'var(--text-muted)' }}>
        {label}
      </span>
      <span
        className={`t-sm text-right break-all ${mono ? 'font-mono' : ''}`}
        style={{ color: 'var(--text-primary)' }}
      >
        {value}
      </span>
    </div>
  );
}

function Card({
  icon,
  title,
  hint,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  hint: string;
  children: React.ReactNode;
}) {
  return (
    <section className="pane p-4">
      <header className="flex items-start gap-2 pb-2">
        <span className="mt-1" style={{ color: 'var(--text-muted)' }}>
          {icon}
        </span>
        <div>
          <h2 className="t-md font-semibold" style={{ color: 'var(--text-primary)' }}>
            {title}
          </h2>
          <p className="t-xs pt-1" style={{ color: 'var(--text-muted)' }}>
            {hint}
          </p>
        </div>
      </header>
      {children}
    </section>
  );
}

export default function SettingsPage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setStatus(await fetchSystemStatusAPI());
      setError(null);
    } catch (e: unknown) {
      setStatus(null);
      setError(e instanceof Error ? e.message : 'Backend unreachable');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const model = status?.model;

  return (
    <div className="app-ground h-full w-full overflow-y-auto select-text">
      <div className="page-shell">
      <div className="mx-auto w-full max-w-[64ch] space-y-4">
        <div className="flex items-center justify-between pb-1">
          <div>
            <h1 className="t-lg font-semibold" style={{ color: 'var(--text-primary)' }}>
              System
            </h1>
            <p className="t-xs pt-1" style={{ color: 'var(--text-muted)' }}>
              What this harness is actually running. Configured in{' '}
              <code className="font-mono">backend/.env</code>, not here.
            </p>
          </div>
          <button
            onClick={() => void load()}
            disabled={loading}
            className="raised px-2 py-1 rounded-[var(--radius)] t-xs flex items-center gap-1 disabled:opacity-50"
            style={{ color: 'var(--text-secondary)' }}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>

        {error && (
          <div
            className="pane p-3 flex items-start gap-2"
            style={{ borderColor: 'rgba(248,113,113,0.28)' }}
          >
            <AlertCircle className="w-4 h-4 mt-1 shrink-0" style={{ color: 'var(--danger)' }} />
            <div>
              {/* NOT "Backend unreachable". This page asserted that while its
                  own top bar showed live RAM and CPU from the same endpoint —
                  the read had simply timed out. What we know is that the read
                  failed; `fetchSystemStatusAPI` says which way. */}
              <p className="t-sm" style={{ color: 'var(--text-primary)' }}>
                Could not read the system status
              </p>
              <p className="t-xs pt-1" style={{ color: 'var(--text-muted)' }}>
                {error} Nothing here is out of date — it is unread.
              </p>
            </div>
          </div>
        )}

        <Card
          icon={<Cpu className="w-4 h-4" />}
          title="Reasoning model"
          hint="Read from the environment at startup. Set OPENAI_API_KEY, ANTHROPIC_API_KEY or GEMINI_API_KEY."
        >
          {model ? (
            <>
              <Row
                label="Status"
                mono={false}
                value={
                  model.configured ? (
                    <span className="inline-flex items-center gap-1" style={{ color: 'var(--ok)' }}>
                      <span
                        className="w-1.5 h-1.5 rounded-full"
                        style={{ background: 'var(--ok)' }}
                      />
                      Configured
                    </span>
                  ) : (
                    <span style={{ color: 'var(--caution)' }}>No provider key set</span>
                  )
                }
              />
              <Row label="Provider" value={model.provider} />
              <Row label="Model" value={model.model ?? '—'} />
              {!model.configured && model.reason && (
                <Row label="Reason" mono={false} value={model.reason} />
              )}
              {/* This was `mockFallback && !configured`, so the live case — a
                  provider IS configured and the fallback is ALSO armed — said
                  nothing at all. That is the dangerous one: everything looks
                  healthy right up until a provider error is answered with a
                  placeholder that reads like analysis. */}
              {/* The turn outcome comes FIRST because it is the only row here
                  that describes the answers the user has actually read. The
                  rows under it describe configuration, which can look perfect
                  while every turn fails: a revoked key CONSTRUCTS a working
                  client and is only rejected at invoke. */}
              {model.lastTurn?.answered === false && (
                <Row
                  label="Last turn"
                  mono={false}
                  value={
                    <span style={{ color: 'var(--caution)' }}>
                      NOT ANSWERED BY A MODEL — the reply came from the harness fallback,
                      which reports what it measured and does not reason.
                      {model.lastTurn?.reason ? ` ${model.lastTurn.reason}` : ''}
                    </span>
                  }
                />
              )}
              {model.lastTurn?.answered === true && (
                <Row label="Last turn" mono={false} value="Answered by the configured model." />
              )}
              {model.isMock && (
                <Row
                  label="Fallback"
                  mono={false}
                  value={
                    <span style={{ color: 'var(--caution)' }}>
                      FIRED — a provider failed and the deterministic mock was resolved. Its
                      output is discarded rather than shown, so turns it touched were answered
                      by the harness fallback, not by canned text.
                    </span>
                  }
                />
              )}
              {model.mockFallback && model.configured && !model.isMock && (
                <Row
                  label="Fallback"
                  mono={false}
                  value={
                    <span style={{ color: 'var(--caution)' }}>
                      Armed — if this provider fails, get_llm() resolves the deterministic mock
                      rather than raising. The mock&apos;s text is discarded before it reaches a
                      reply, so the effect is a turn answered without a model, not canned text
                      on screen. Set USE_MOCK_FALLBACK=false to make the failure raise instead.
                    </span>
                  }
                />
              )}
              {model.mockFallback && !model.configured && !model.isMock && (
                <Row
                  label="Fallback"
                  mono={false}
                  value={
                    <span style={{ color: 'var(--caution)' }}>
                      Mock model — emits placeholders, never analysis
                    </span>
                  }
                />
              )}
            </>
          ) : (
            <p className="t-sm" style={{ color: 'var(--text-muted)' }}>
              {loading ? 'Reading…' : 'Unknown.'}
            </p>
          )}
        </Card>

        <Card
          icon={<Server className="w-4 h-4" />}
          title="Where execution runs"
          hint="Every script, model fit and pipeline step runs here. Nothing leaves this machine."
        >
          {/* DISABLED, AND IT SAYS WHY.

              This page has no other dropdowns on purpose — see the module
              docstring: the ones it used to have wrote to localStorage and
              nothing read them back, so it displayed a configuration the
              harness was not using. This control writes nothing and reads
              nothing. It reports what is in force and names what is not
              available yet, which is the same thing every other row here does.

              When cloud execution arrives: remove `disabled`, drop the note
              below, and give the selection somewhere real to be stored and
              read — a value recorded here that no runner consults would be the
              exact defect this comment exists to prevent. */}
          <label className="flex items-baseline justify-between gap-3 py-2">
            <span className="t-xs shrink-0" style={{ color: 'var(--text-muted)' }}>
              Execution target
            </span>
            <select
              value="local"
              disabled
              aria-label="Execution target"
              title="Cloud execution is not available in this build."
              className="inset-well t-sm px-2 py-1 font-mono disabled:opacity-70"
              style={{ color: 'var(--text-primary)' }}
              onChange={() => {
                /* unreachable while disabled; here so the control is a real
                   select rather than a label dressed as one. */
              }}
            >
              <option value="local">local — this machine</option>
              <option value="cloud" disabled>
                cloud — not in this build
              </option>
            </select>
          </label>
          <p className="t-xs pt-1" style={{ color: 'var(--text-muted)' }}>
            Cloud execution is a placeholder. Training and heavy computation run on this
            machine today, bounded by the limits below; when cloud runners exist this
            becomes a real choice and the limits stop being local ones.
          </p>
        </Card>

        <Card
          icon={<Shield className="w-4 h-4" />}
          title="Sandbox limits"
          hint="Enforced on every executed script. A run exceeding these is terminated, not truncated."
        >
          {status?.limits ? (
            <>
              <Row label="Memory ceiling" value={`${status.limits.maxRamMb} MB`} />
              <Row label="Script timeout" value={`${status.limits.sandboxTimeoutSec} s`} />
              <Row label="Investigation budget" value={`${status.limits.maxTimeMin} min`} />
            </>
          ) : (
            <p className="t-sm" style={{ color: 'var(--text-muted)' }}>
              {loading ? 'Reading…' : 'Unknown.'}
            </p>
          )}
        </Card>

        <Card
          icon={<FolderOpen className="w-4 h-4" />}
          title="Workspace"
          hint="Datasets, generated scripts, figures and reports live here on this machine."
        >
          {/* `/health.workspace` is the directory NAME now, not an absolute
              path — the backend stopped sending host paths to clients. */}
          <Row label="Workspace" value={status?.workspace ?? (loading ? 'Reading…' : 'Unknown')} />
        </Card>

        <Card
          icon={<Server className="w-4 h-4" />}
          title="Services"
          hint="Local processes backing this session."
        >
          <Row label="API" value={status ? `${BACKEND.replace(/^https?:\/\//, '')} · ${status.status}` : 'unreachable'} />
          <Row
            label="gRPC bus"
            value={status ? `${status.grpcPort} · ${status.grpcStatus}` : 'unknown'}
          />
          <Row label="Version" value={status?.version ?? '—'} />
        </Card>
        </div>
      </div>
    </div>
  );
}
