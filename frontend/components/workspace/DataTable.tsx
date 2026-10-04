'use client';

/**
 * A delimited text file as a table.
 *
 * The file viewer rendered a CSV as its bytes — `gearset_id,mill_site,…` then
 * one comma-joined string per row — which is a text editor's view of data in a
 * product whose whole job is data. This parses the delimiter the file actually
 * uses and sets the header row, aligned columns, and right-aligned numbers.
 *
 * NOTHING IS RE-AUTHORED. Cells are shown as the bytes they came from, quotes
 * stripped per RFC 4180 and nothing else: no number formatting, no trimming of
 * values, no type coercion. The right-alignment of a numeric-looking column is
 * a reading aid, not a claim about the column's type — the Source panel's
 * profile is where types are measured. A file that does not parse as a
 * rectangle (ragged rows, one column) says so and falls back to the raw text,
 * because a table that silently drops cells is worse than no table.
 */

import React, { useMemo } from 'react';

/** RFC 4180 with the delimiter given. Handles quoted fields with embedded
 *  delimiters, quotes (`""`) and newlines. */
export function parseDelimited(text: string, delimiter: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          cell += '"';
          i += 1;
        } else quoted = false;
      } else cell += ch;
    } else if (ch === '"' && cell === '') {
      quoted = true;
    } else if (ch === delimiter) {
      row.push(cell);
      cell = '';
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i += 1;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else cell += ch;
  }
  if (cell !== '' || row.length) {
    row.push(cell);
    rows.push(row);
  }
  // A trailing newline leaves one empty row; a file is not a row.
  return rows.filter((r) => !(r.length === 1 && r[0] === ''));
}

/** The delimiter the header line actually uses: the candidate that splits it
 *  most, counted outside quotes. Tab wins ties against comma for a `.tsv`. */
export function sniffDelimiter(firstLine: string, name = ''): string {
  if (/\.tsv$/i.test(name)) return '\t';
  const candidates = [',', '\t', ';', '|'];
  let best = ',';
  let bestN = 0;
  for (const d of candidates) {
    let n = 0;
    let q = false;
    for (const ch of firstLine) {
      if (ch === '"') q = !q;
      else if (!q && ch === d) n += 1;
    }
    if (n > bestN) {
      best = d;
      bestN = n;
    }
  }
  return best;
}

const NUMERIC = /^\s*[-+]?(\d[\d,]*)?(\.\d+)?([eE][-+]?\d+)?\s*$/;

export interface Parsed {
  header: string[];
  rows: string[][];
  /** Rows whose cell count differs from the header's. Reported, not hidden. */
  ragged: number;
}

export function parseTable(text: string, name = ''): Parsed | null {
  const firstLine = text.split(/\r?\n/, 1)[0] ?? '';
  const delimiter = sniffDelimiter(firstLine, name);
  const all = parseDelimited(text, delimiter);
  if (all.length < 2) return null;
  const [header, ...rows] = all;
  if (header.length < 2) return null;
  const ragged = rows.filter((r) => r.length !== header.length).length;
  // More than a tenth of the rows off the grid is not a rectangle; show the
  // bytes rather than a table with holes.
  if (ragged > Math.max(1, rows.length / 10)) return null;
  return { header, rows, ragged };
}

const MAX_ROWS = 500;

export const DataTable: React.FC<{ data: Parsed; name?: string }> = ({ data, name }) => {
  const numeric = useMemo(
    () =>
      data.header.map((_, c) => {
        const vals = data.rows.map((r) => r[c] ?? '').filter((v) => v.trim() !== '');
        return vals.length > 0 && vals.every((v) => NUMERIC.test(v));
      }),
    [data]
  );
  const shown = data.rows.slice(0, MAX_ROWS);
  // The first column stays on screen while the rest scrolls sideways when it
  // is a KEY — every value distinct, none empty. A wide table whose identifier
  // has scrolled off is a grid of numbers with no row names.
  const firstIsKey = useMemo(() => {
    const vals = data.rows.map((r) => r[0] ?? '');
    return vals.length > 1 && vals.every((v) => v !== '') && new Set(vals).size === vals.length;
  }, [data]);
  // The gutter's width, so the key column knows where to stick. Digits of the
  // largest row number plus the gutter's own padding, in the gutter's font.
  const gutter = `calc(${String(shown.length).length}ch * 0.62 + var(--space-2) + var(--space-3) + 2px)`;
  const cellClass = (c: number, v: string | undefined) =>
    [
      numeric[c] ? 'text-right' : '',
      c === 0 && firstIsKey ? 'data-table-key' : '',
      v === undefined ? 'data-table-missing' : v === '' ? 'data-table-empty' : '',
    ]
      .filter(Boolean)
      .join(' ');
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* BOTH AXES SCROLL, and the pane is the box: a fixed short height or
          columns squeezed to fit are the two ways a data table ends up feeling
          crammed, so neither is done. The header is sticky because a wide
          table loses its meaning ten rows after the header leaves. */}
      <div
        className="min-h-0 flex-1 overflow-auto"
        style={{ ['--data-table-gutter' as string]: gutter }}
      >
        <table className="data-table tabular">
          <thead>
            <tr>
              <th className="data-table-index" aria-label="row" />
              {data.header.map((h, i) => (
                <th key={i} className={cellClass(i, h)} title={h}>
                  {h || <span className="text-[var(--text-faint)]">(unnamed)</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r, ri) => (
              <tr key={ri}>
                <td className="data-table-index">{ri + 1}</td>
                {data.header.map((_, c) => {
                  const v = r[c];
                  return (
                    <td key={c} className={cellClass(c, v)}>
                      {v === undefined ? '—' : v === '' ? '∅' : v}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="t-2xs shrink-0 border-t border-[var(--line-faint)] px-3 py-2 font-mono text-[var(--text-faint)]">
        {name ? `${name} · ` : ''}
        {data.rows.length.toLocaleString()} row{data.rows.length === 1 ? '' : 's'} ·{' '}
        {data.header.length} columns
        {data.rows.length > MAX_ROWS ? ` · first ${MAX_ROWS} shown` : ''}
        {data.ragged ? ` · ${data.ragged} row${data.ragged === 1 ? '' : 's'} off the grid (shown with —)` : ''}
        {' · '}cells are the file&apos;s own bytes, unformatted
      </p>
    </div>
  );
};

export default DataTable;
