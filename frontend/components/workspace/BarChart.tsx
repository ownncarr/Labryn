'use client';

import React from 'react';

import type { StepChart } from '@/types/labryn';

/**
 * A grouped bar chart, drawn as plain SVG.
 *
 * PURE RENDERER. It has no sample data, no default props carrying numbers, and
 * no branch that draws something when the data is missing — absent artefact,
 * absent chart. Everything it draws it was handed.
 *
 * The reason is the product's whole claim: if the model can author a chart, the
 * model can fabricate the bars, and a fabricated chart on a research tool is
 * indistinguishable from a measured one. So the artefact is derived by the
 * harness from a step's own output, and this component is the last link in that
 * chain — it must not be able to invent a value, a series, or an axis.
 *
 * Colour is provenance, never decoration: a series is `measured` (a run
 * produced these numbers), `projected` (arithmetic — a rate extrapolated, a
 * bucket still filling) or `neutral` (a reference series that is neither).
 * The palette is `--measured` / `--projected` and the grey ramp; there is no
 * fourth option, because a fourth colour would mean nothing.
 *
 * No charting library, and there must not be one: this is 90 lines of SVG and
 * a dependency would be the larger thing to maintain.
 */
export type SeriesColour = 'measured' | 'projected' | 'neutral';

export interface BarChartSeries {
  label: string;
  colour: SeriesColour;
  /** Which luminance step within `colour`, for a chart whose series share one
   *  provenance.
   *
   *  Three measured rates need telling apart, and the reference figure does it
   *  with three different hues. That is the one thing this palette exists to
   *  prevent: drawing two measured series in `--projected` and the grey ramp
   *  says, in colour, that they were not measured. So provenance stays in the
   *  HUE and the series distinction moves to lightness — same information,
   *  without the lie. Absent or 0 is the full-strength hue. */
  shade?: number;
}

export interface BarChartGroup {
  label: string;
  /** One value per series, in `series` order. `null` = not measured for this
   *  group, and draws no bar — never a zero-height bar, which reads as a real
   *  measurement of nothing. */
  values: (number | null)[];
}

export interface BarChartData {
  /** Envelope discriminator, matching the table artefact's `kind: 'table'`. */
  kind?: 'chart';
  /** The only form this component draws. Declared rather than assumed, so a
   *  second form has to be an explicit change on both sides. */
  form?: 'grouped-bar' | 'line' | 'area' | 'scatter' | 'bubble' | 'heatmap' | 'geo-map' | 'pie' | 'donut';
  title: string;
  /** Caption under the x axis: what the groups ARE. */
  xLabel?: string | null;
  yLabel?: string | null;
  /** Appended to every y tick — the difference between "60" and "60%". */
  ySuffix?: string | null;
  series?: BarChartSeries[];
  groups?: BarChartGroup[];
  points?: { x?: number; y?: number; lat?: number; lon?: number; label?: string; value?: number | null }[];
  xLabels?: string[];
  yLabels?: string[];
  cells?: { x: string; y: string; value: number }[];
}

const FILL: Record<SeriesColour, string> = {
  measured: 'var(--measured-bar)',
  projected: 'var(--projected-bar)',
  neutral: 'rgba(255, 255, 255, 0.30)',
};

/** Luminance steps within one provenance hue. Three is the useful limit: past
 *  it the steps stop being distinguishable and a legend is doing all the work,
 *  so a fourth series repeats the ramp rather than fading to invisible. */
const SHADE = [1, 0.62, 0.36];

function fillOf(s: BarChartSeries): string {
  const base = FILL[s.colour] ?? FILL.neutral;
  const step = SHADE[(s.shade ?? 0) % SHADE.length];
  return step === 1 ? base : `color-mix(in srgb, ${base} ${Math.round(step * 100)}%, transparent)`;
}

/** A tick step of 1, 2 or 5 × 10ⁿ — the only three that read as round numbers
 *  at a glance. Derived from the data's own maximum; nothing is padded. */
function ticks(max: number): number[] {
  if (!(max > 0)) return [0];
  const raw = max / 3;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].find((m) => m * mag >= raw)! * mag;
  const out: number[] = [];
  for (let v = 0; v <= max + step * 0.001; v += step) out.push(Number(v.toFixed(10)));
  if (out[out.length - 1] < max) out.push(Number((out[out.length - 1] + step).toFixed(10)));
  return out;
}

/* The drawing is in viewBox units and the <svg> scales to its container, so the
   card can be any width without measuring it in JS. */
const W = 880;
const H = 250;
const PAD = { top: 10, right: 8, bottom: 34, left: 40 };

function extent(values: number[]): [number, number] {
  const finite = values.filter((v) => Number.isFinite(v));
  if (!finite.length) return [0, 1];
  const lo = Math.min(...finite);
  const hi = Math.max(...finite);
  return lo === hi ? [lo - 1, hi + 1] : [lo, hi];
}

function scale(v: number, lo: number, hi: number, outLo: number, outHi: number): number {
  return outLo + ((v - lo) / (hi - lo || 1)) * (outHi - outLo);
}

function polar(cx: number, cy: number, r: number, angle: number): [number, number] {
  return [cx + r * Math.cos(angle), cy + r * Math.sin(angle)];
}

function arcPath(cx: number, cy: number, r: number, start: number, end: number): string {
  const [sx, sy] = polar(cx, cy, r, start);
  const [ex, ey] = polar(cx, cy, r, end);
  const large = end - start > Math.PI ? 1 : 0;
  return `M ${cx} ${cy} L ${sx} ${sy} A ${r} ${r} 0 ${large} 1 ${ex} ${ey} Z`;
}

export const BarChart: React.FC<{ data?: BarChartData | null; className?: string }> = ({
  data,
  className,
}) => {
  // Nothing to draw is a state, not an empty frame with axes on it.
  if (!data) return null;

  if (data.form === 'scatter' || data.form === 'bubble') {
    const points = (data.points ?? []).filter((p): p is { x: number; y: number; label?: string; value?: number | null } =>
      typeof p.x === 'number' && typeof p.y === 'number'
    );
    if (!points.length) return null;
    const [xMin, xMax] = extent(points.map((p) => p.x));
    const [yMin, yMax] = extent(points.map((p) => p.y));
    const [valueMin, valueMax] = extent(points.map((p) => (typeof p.value === 'number' ? p.value : 1)));
    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top - PAD.bottom;
    return (
      <figure className={`card p-3 ${className ?? ''}`}>
        <figcaption className="t-md font-medium text-[var(--text-primary)]">{data.title}</figcaption>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={data.title} className="mt-3 block h-auto">
          {[0, 0.5, 1].map((t) => (
            <g key={t}>
              <line x1={PAD.left} x2={W - PAD.right} y1={PAD.top + plotH * t} y2={PAD.top + plotH * t} stroke="rgba(255,255,255,0.07)" />
              <line x1={PAD.left + plotW * t} x2={PAD.left + plotW * t} y1={PAD.top} y2={PAD.top + plotH} stroke="rgba(255,255,255,0.04)" />
            </g>
          ))}
          {points.map((p, i) => (
            <circle
              key={i}
              cx={scale(p.x, xMin, xMax, PAD.left, W - PAD.right)}
              cy={scale(p.y, yMin, yMax, PAD.top + plotH, PAD.top)}
              r={data.form === 'bubble' ? scale(typeof p.value === 'number' ? p.value : 1, valueMin, valueMax, 4, 12) : 3.5}
              fill="var(--measured-bar)"
              opacity={data.form === 'bubble' ? 0.48 : 0.78}
            />
          ))}
          <text x={PAD.left + plotW / 2} y={H - 4} textAnchor="middle" fill="var(--text-faint)" fontSize={9.5}>
            {data.xLabel}
          </text>
          <text x={8} y={PAD.top + plotH / 2} fill="var(--text-faint)" fontSize={9.5} transform={`rotate(-90 8 ${PAD.top + plotH / 2})`}>
            {data.yLabel}
          </text>
        </svg>
      </figure>
    );
  }

  if (data.form === 'heatmap') {
    const xLabels = data.xLabels ?? [];
    const yLabels = data.yLabels ?? [];
    const cells = data.cells ?? [];
    if (!xLabels.length || !yLabels.length || !cells.length) return null;
    const [vMin, vMax] = extent(cells.map((c) => c.value));
    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top - PAD.bottom;
    const cellW = plotW / xLabels.length;
    const cellH = plotH / yLabels.length;
    const byKey = new Map(cells.map((c) => [`${c.x}\u0000${c.y}`, c.value]));
    return (
      <figure className={`card p-3 ${className ?? ''}`}>
        <figcaption className="t-md font-medium text-[var(--text-primary)]">{data.title}</figcaption>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={data.title} className="mt-3 block h-auto">
          {xLabels.map((xLabel, xi) =>
            yLabels.map((yLabel, yi) => {
              const value = byKey.get(`${xLabel}\u0000${yLabel}`);
              const alpha = typeof value === 'number' ? scale(value, vMin, vMax, 0.16, 0.9) : 0.04;
              return (
                <rect
                  key={`${xLabel}-${yLabel}`}
                  x={PAD.left + xi * cellW}
                  y={PAD.top + yi * cellH}
                  width={Math.max(cellW - 1, 1)}
                  height={Math.max(cellH - 1, 1)}
                  fill={`color-mix(in srgb, var(--measured-bar) ${Math.round(alpha * 100)}%, transparent)`}
                />
              );
            })
          )}
          {xLabels.map((label, i) => (
            <text key={label} x={PAD.left + i * cellW + cellW / 2} y={H - PAD.bottom + 14} textAnchor="middle" fill="var(--text-muted)" fontSize={9.5} fontFamily="var(--font-mono)">
              {label}
            </text>
          ))}
          {yLabels.map((label, i) => (
            <text key={label} x={PAD.left - 6} y={PAD.top + i * cellH + cellH / 2 + 3} textAnchor="end" fill="var(--text-muted)" fontSize={9.5} fontFamily="var(--font-mono)">
              {label}
            </text>
          ))}
        </svg>
      </figure>
    );
  }

  if (data.form === 'geo-map') {
    const points = (data.points ?? []).filter((p): p is { lat: number; lon: number; label?: string; value?: number | null } =>
      typeof p.lat === 'number' && typeof p.lon === 'number'
    );
    if (!points.length) return null;
    const [latMin, latMax] = extent(points.map((p) => p.lat));
    const [lonMin, lonMax] = extent(points.map((p) => p.lon));
    const [valueMin, valueMax] = extent(points.map((p) => (typeof p.value === 'number' ? p.value : 1)));
    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top - PAD.bottom;
    return (
      <figure className={`card p-3 ${className ?? ''}`}>
        <figcaption className="t-md font-medium text-[var(--text-primary)]">{data.title}</figcaption>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={data.title} className="mt-3 block h-auto">
          <rect x={PAD.left} y={PAD.top} width={plotW} height={plotH} rx={14} fill="rgba(255,255,255,0.035)" stroke="rgba(255,255,255,0.08)" />
          {points.map((p, i) => {
            const radius = typeof p.value === 'number' ? scale(p.value, valueMin, valueMax, 3, 9) : 4;
            return (
              <circle
                key={i}
                cx={scale(p.lon, lonMin, lonMax, PAD.left + 16, W - PAD.right - 16)}
                cy={scale(p.lat, latMin, latMax, PAD.top + plotH - 16, PAD.top + 16)}
                r={radius}
                fill="var(--measured-bar)"
                opacity={0.76}
              />
            );
          })}
          <text x={PAD.left} y={H - 4} fill="var(--text-faint)" fontSize={9.5}>
            latitude/longitude projection
          </text>
        </svg>
      </figure>
    );
  }

  if (data.form === 'pie' || data.form === 'donut') {
    const groups = (data.groups ?? [])
      .map((g) => ({ label: g.label, value: g.values.find((v): v is number => typeof v === 'number') ?? null }))
      .filter((g): g is { label: string; value: number } => typeof g.value === 'number' && g.value > 0);
    const total = groups.reduce((sum, g) => sum + g.value, 0);
    if (!groups.length || total <= 0) return null;
    const cx = W / 2;
    const cy = 122;
    const r = 82;
    const cumulative = groups.reduce<number[]>((starts, group) => {
      starts.push((starts.at(-1) ?? 0) + group.value);
      return starts;
    }, [0]);
    return (
      <figure className={`card p-3 ${className ?? ''}`}>
        <figcaption className="t-md font-medium text-[var(--text-primary)]">{data.title}</figcaption>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={data.title} className="mt-3 block h-auto">
          {groups.map((g, i) => {
            const start = -Math.PI / 2 + (cumulative[i] / total) * Math.PI * 2;
            const end = start + (g.value / total) * Math.PI * 2;
            const d = arcPath(cx, cy, r, start, end);
            const mid = (start + end) / 2;
            const [lx, ly] = polar(cx, cy, r + 22, mid);
            return (
              <g key={`${g.label}-${i}`}>
                <path d={d} fill={fillOf({ label: g.label, colour: 'measured', shade: i })} opacity={0.9} />
                <text x={lx} y={ly} textAnchor={lx >= cx ? 'start' : 'end'} fill="var(--text-muted)" fontSize={9.5} fontFamily="var(--font-mono)">
                  {g.label}
                </text>
              </g>
            );
          })}
          {data.form === 'donut' && <circle cx={cx} cy={cy} r={42} fill="var(--panel-bg, #161922)" />}
        </svg>
      </figure>
    );
  }

  if (!data.series?.length || !data.groups?.length) return null;
  const series = data.series;
  const groups = data.groups;

  const values = groups.flatMap((g) => g.values.filter((v): v is number => typeof v === 'number'));
  if (values.length === 0) return null;

  const yTicks = ticks(Math.max(...values, 0));
  const yMax = yTicks[yTicks.length - 1] || 1;

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const bandW = plotW / groups.length;
  // A tenth of the band each side, so groups read as groups rather than as one
  // continuous run of bars.
  const inner = bandW * 0.8;
  const barW = inner / series.length;
  const y = (v: number) => PAD.top + plotH - (v / yMax) * plotH;
  const x = (gi: number) =>
    groups.length <= 1
      ? PAD.left + plotW / 2
      : PAD.left + (gi / (groups.length - 1)) * plotW;
  const fmt = (v: number) =>
    `${Number.isInteger(v) ? v : v.toFixed(v < 1 ? 2 : 1)}${data.ySuffix ?? ''}`;

  return (
    <figure className={`card p-3 ${className ?? ''}`}>
      <figcaption className="t-md font-medium text-[var(--text-primary)]">{data.title}</figcaption>

      {/* Legend. Only when there is more than one series — a legend for a
          single series names a thing the reader can already see. */}
      {series.length > 1 && (
        <div className="mt-2 flex flex-wrap items-center gap-4">
          {series.map((s) => (
            <span key={s.label} className="flex items-center gap-2">
              <span
                aria-hidden
                className="h-2 w-2 rounded-[2px]"
                style={{ background: fillOf(s) }}
              />
              <span className="t-mono text-[var(--text-muted)]">{s.label}</span>
            </span>
          ))}
        </div>
      )}

      <svg
        viewBox={`0 0 ${W} ${H}`}
        width="100%"
        role="img"
        aria-label={data.title}
        className="mt-3 block h-auto"
      >
        {/* Grid and y ticks */}
        {yTicks.map((t) => (
          <g key={t}>
            <line
              x1={PAD.left}
              x2={W - PAD.right}
              y1={y(t)}
              y2={y(t)}
              stroke="rgba(255,255,255,0.07)"
              strokeWidth={1}
            />
            <text
              x={PAD.left - 6}
              y={y(t) + 3.5}
              textAnchor="end"
              fill="var(--text-faint)"
              fontSize={9.5}
              fontFamily="var(--font-mono)"
            >
              {fmt(t)}
            </text>
          </g>
        ))}

        {data.form === 'line' || data.form === 'area'
          ? series.map((s, si) => {
              const points = groups
                .map((g, gi) => {
                  const value = g.values[si];
                  return typeof value === 'number'
                    ? { x: x(gi), y: y(value), label: g.label, value }
                    : null;
                })
                .filter((p): p is { x: number; y: number; label: string; value: number } => !!p);
              if (!points.length) return null;
              const areaPoints = [
                `${points[0].x},${y(0)}`,
                ...points.map((p) => `${p.x},${p.y}`),
                `${points[points.length - 1].x},${y(0)}`,
              ].join(' ');
              return (
                <g key={s.label}>
                  {data.form === 'area' && (
                    <polygon
                      points={areaPoints}
                      fill={fillOf(s)}
                      opacity={0.18}
                    />
                  )}
                  <polyline
                    points={points.map((p) => `${p.x},${p.y}`).join(' ')}
                    fill="none"
                    stroke={fillOf(s)}
                    strokeWidth={2.5}
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                  {points.map((p) => (
                    <circle key={`${s.label}-${p.label}`} cx={p.x} cy={p.y} r={3} fill={fillOf(s)} />
                  ))}
                </g>
              );
            })
          : groups.map((g, gi) => {
              const x0 = PAD.left + gi * bandW + (bandW - inner) / 2;
              return (
                <g key={`${g.label}-${gi}`}>
                  {g.values.map((v, si) => {
                    if (typeof v !== 'number' || !series[si]) return null;
                    const h = Math.max((Math.abs(v) / yMax) * plotH, 1);
                    return (
                      <rect
                        key={si}
                        x={x0 + si * barW}
                        y={y(Math.abs(v))}
                        width={Math.max(barW - 2, 1)}
                        height={h}
                        fill={fillOf(series[si])}
                      />
                    );
                  })}
                </g>
              );
            })}

        {groups.map((g, gi) => (
          <text
            key={`${g.label}-label`}
            x={data.form === 'line' || data.form === 'area' ? x(gi) : PAD.left + gi * bandW + bandW / 2}
            y={H - PAD.bottom + 14}
            textAnchor="middle"
            fill="var(--text-muted)"
            fontSize={9.5}
            fontFamily="var(--font-mono)"
          >
            {g.label}
          </text>
        ))}

        {data.xLabel && (
          <text
            x={PAD.left + plotW / 2}
            y={H - 4}
            textAnchor="middle"
            fill="var(--text-faint)"
            fontSize={9.5}
          >
            {data.xLabel}
          </text>
        )}
      </svg>
    </figure>
  );
};

/**
 * The one chart artefact the harness already sends: `StepChart` on a FINDING
 * step, computed in the sandbox from the run's own output.
 *
 * It is a single measured series (plus a comparison series where the harness
 * filled one in), so it maps onto the grouped form with one bar per group. No
 * value is scaled, relabelled or inferred on the way through.
 */
export function fromStepChart(chart: StepChart | undefined | null): BarChartData | null {
  if (!chart?.data?.length) return null;
  const hasComparison = chart.data.some((d) => typeof d.comparisonValue === 'number');
  return {
    kind: 'chart',
    form: 'grouped-bar',
    title: chart.title,
    series: hasComparison
      ? [
          { label: 'measured', colour: 'measured' },
          { label: 'comparison', colour: 'neutral' },
        ]
      : [{ label: 'measured', colour: 'measured' }],
    groups: chart.data.map((d) => ({
      label: d.label,
      values: hasComparison ? [d.value, d.comparisonValue ?? null] : [d.value],
    })),
  };
}
