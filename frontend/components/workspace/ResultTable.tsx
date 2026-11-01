'use client';

import React from 'react';

/**
 * A result table — a regression fit, a group comparison, a ranked screen.
 *
 * PURE RENDERER, for the same reason as `BarChart`: no sample rows, no default
 * props carrying numbers, no illustrative coefficients, and no branch that
 * draws a table when the artefact is absent. If the harness sent nothing, this
 * renders nothing.
 *
 * The artefact is derived by the harness from the step's own output; the model
 * never writes it. A model-authored regression table is a table whose numbers
 * can be fabricated, and on a research product a fabricated fit is
 * indistinguishable from a real one. This component is the last link in that
 * chain and is deliberately incapable of inventing a cell.
 *
 * `measured` is the field that earns the tag in the header. It exists because
 * the alternative exists: a projected table is arithmetic (a rate carried
 * forward, a figure extrapolated from a pilot) and must not be dressed as a
 * measurement. Nothing here decides which it is — the harness says.
 */
export type ResultColumnKind =
  /** Prose or an identifier — a term name, a column, a level. */
  | 'text'
  /** A figure, right-aligned and tabular. Printed verbatim: a string arrives
   *  already formatted by the harness ("<0.001"), a number is printed as sent.
   *  This renderer never rounds — rounding is a claim about precision. */
  | 'number'
  /** A figure whose SIGN carries meaning: positive takes `--projected`,
   *  negative `--measured`, matching the effect bar beside it. */
  | 'signed'
  /** A magnitude drawn as a horizontal bar growing out of a shared zero line,
   *  scaled against the largest absolute value in the column. The cell holds
   *  no text — the figure itself belongs in a `signed` column. */
  | 'effect';

export interface ResultColumn {
  key: string;
  label: string;
  kind: ResultColumnKind;
  align?: 'left' | 'right';
}

export interface ResultTableData {
  kind?: 'table';
  title: string;
  /** The model as written, e.g. `churned ~ tickets + tenure_months`, when it
   *  is not already carried in the title. */
  formula?: string | null;
  /** The run that produced these numbers. Shown so a figure can be traced. */
  runHash?: string | null;
  /** True when a run produced every figure below. False when they are
   *  arithmetic over figures a run produced. */
  measured: boolean;
  columns: ResultColumn[];
  rows: Record<string, string | number | null>[];
  /** What a full-width effect bar MEANS — the largest absolute value in the
   *  table, published by the harness so the renderer does not have to guess
   *  and the reader can tell what the longest bar is worth. Falls back to the
   *  largest magnitude present, which is the same number when every row is
   *  here. */
  effectScale?: number | null;
  footer?: { label: string; value: string }[] | null;
}

/** An absent value is "not measured", and it is an em dash — never 0, which is
 *  a reading, and never blank, which looks like a rendering fault. */
const cell = (v: string | number | null | undefined) =>
  v === null || v === undefined || v === '' ? '—' : typeof v === 'number' ? String(v) : v;

const signColour = (v: unknown) =>
  typeof v === 'number' ? (v >= 0 ? 'var(--projected)' : 'var(--measured)') : 'var(--text-secondary)';

export const ResultTable: React.FC<{ data?: ResultTableData | null; className?: string }> = ({
  data,
  className,
}) => {
  if (!data || !data.columns?.length || !data.rows?.length) return null;

  // The effect column's scale is the largest magnitude actually present, so the
  // longest bar is a real reading rather than a chosen ceiling.
  const effectKeys = data.columns.filter((c) => c.kind === 'effect').map((c) => c.key);
  const published = typeof data.effectScale === 'number' ? Math.abs(data.effectScale) : 0;
  const scale = new Map(
    effectKeys.map((k) => [
      k,
      published ||
        Math.max(
          ...data.rows.map((r) => (typeof r[k] === 'number' ? Math.abs(r[k] as number) : 0)),
          0
        ) ||
        1,
    ])
  );

  return (
    <div className={`card overflow-hidden ${className ?? ''}`} data-selectable>
      <div className="pane-header flex items-center gap-3">
        <span className="t-md min-w-0 flex-1 truncate font-medium text-[var(--text-primary)]">
          {data.title}
          {data.formula && (
            <>
              <span className="text-[var(--text-faint)]"> — </span>
              <span className="font-mono text-[var(--text-secondary)]">{data.formula}</span>
            </>
          )}
        </span>
        <span className={`tag shrink-0 ${data.measured ? 'tag-measured' : 'tag-projected'}`}>
          {data.measured ? 'measured' : 'projected'}
        </span>
        {data.runHash && (
          <span className="t-mono shrink-0 text-[var(--text-faint)]">{data.runHash}</span>
        )}
      </div>

      <div className="min-w-0 overflow-x-hidden">
        <table className="responsive-result-table w-full table-fixed border-collapse" data-stacked={data.columns.length > 5}>
          <thead>
            <tr>
              {data.columns.map((c) => (
                <th
                  key={c.key}
                  scope="col"
                  className={`t-mono px-3 pb-1 pt-3 font-normal text-[var(--text-faint)] ${
                    (c.align ?? (c.kind === 'text' ? 'left' : 'right')) === 'right'
                      ? 'text-right'
                      : 'text-left'
                  }`}
                >
                  {c.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r, i) => (
              <tr key={i}>
                {data.columns.map((c) => {
                  const v = r[c.key];
                  const align = c.align ?? (c.kind === 'text' ? 'left' : 'right');
                  if (c.kind === 'effect') {
                    const max = scale.get(c.key) ?? 1;
                    const n = typeof v === 'number' ? v : null;
                    // Half the track each side of the centre: a bar's length is
                    // its magnitude and its side is its sign, so two rows with
                    // opposite signs cannot be confused.
                    // Clamped: a published scale that is not the maximum must
                    // cost the reader a truncated bar, never a bar running out
                    // of its own track.
                    const pct = n === null ? 0 : Math.min((Math.abs(n) / max) * 50, 50);
                    return (
                      <td key={c.key} data-label={c.label} className="w-2/5 px-3 py-1">
                        {n !== null && (
                          <div className="bar">
                            <div
                              className="absolute inset-y-0 rounded-[999px]"
                              style={{
                                width: `${pct}%`,
                                [n >= 0 ? 'left' : 'right']: '50%',
                                background: n >= 0 ? 'var(--projected-bar)' : 'var(--measured-bar)',
                              }}
                            />
                          </div>
                        )}
                      </td>
                    );
                  }
                  return (
                    <td
                      key={c.key}
                      data-label={c.label}
                      className={`px-3 py-1 ${align === 'right' ? 'text-right' : 'text-left'} ${
                        c.kind === 'text'
                          ? 'font-mono t-xs text-[var(--text-primary)]'
                          : 'font-mono t-xs'
                      }`}
                      style={
                        c.kind === 'signed'
                          ? { color: signColour(v) }
                          : c.kind === 'number'
                            ? { color: 'var(--text-secondary)' }
                            : undefined
                      }
                    >
                      {c.kind === 'signed' && typeof v === 'number' && v >= 0 ? '+' : ''}
                      {cell(v)}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* What bounds the fit. Mono, because every figure on this line is
          machine state, and separated from the body because it describes the
          table rather than being part of it. */}
      {data.footer && data.footer.length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-1 border-t border-[var(--line-faint)] bg-[var(--surface-2)] px-3 py-2">
          {data.footer.map((f) => (
            <span key={`${f.label}-${f.value}`} className="t-mono text-[var(--text-faint)]">
              {f.label} <span className="text-[var(--text-secondary)]">{f.value}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
};
