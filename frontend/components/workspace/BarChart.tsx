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
  form?: 'grouped-bar';
  title: string;
  /** Caption under the x axis: what the groups ARE. */
  xLabel?: string | null;
  yLabel?: string | null;
  /** Appended to every y tick — the difference between "60" and "60%". */
  ySuffix?: string | null;
  series: BarChartSeries[];
  groups: BarChartGroup[];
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

export const BarChart: React.FC<{ data?: BarChartData | null; className?: string }> = ({
  data,
  className,
}) => {
  // Nothing to draw is a state, not an empty frame with axes on it.
  if (!data || !data.series?.length || !data.groups?.length) return null;

  const values = data.groups.flatMap((g) => g.values.filter((v): v is number => typeof v === 'number'));
  if (values.length === 0) return null;

  const yTicks = ticks(Math.max(...values, 0));
  const yMax = yTicks[yTicks.length - 1] || 1;

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const bandW = plotW / data.groups.length;
  // A tenth of the band each side, so groups read as groups rather than as one
  // continuous run of bars.
  const inner = bandW * 0.8;
  const barW = inner / data.series.length;
  const y = (v: number) => PAD.top + plotH - (v / yMax) * plotH;
  const fmt = (v: number) =>
    `${Number.isInteger(v) ? v : v.toFixed(v < 1 ? 2 : 1)}${data.ySuffix ?? ''}`;

  return (
    <figure className={`card p-3 ${className ?? ''}`}>
      <figcaption className="t-md font-medium text-[var(--text-primary)]">{data.title}</figcaption>

      {/* Legend. Only when there is more than one series — a legend for a
          single series names a thing the reader can already see. */}
      {data.series.length > 1 && (
        <div className="mt-2 flex flex-wrap items-center gap-4">
          {data.series.map((s) => (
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

        {data.groups.map((g, gi) => {
          const x0 = PAD.left + gi * bandW + (bandW - inner) / 2;
          return (
            <g key={`${g.label}-${gi}`}>
              {g.values.map((v, si) => {
                if (typeof v !== 'number' || !data.series[si]) return null;
                const h = Math.max((Math.abs(v) / yMax) * plotH, 1);
                return (
                  <rect
                    key={si}
                    x={x0 + si * barW}
                    y={y(Math.abs(v))}
                    width={Math.max(barW - 2, 1)}
                    height={h}
                    fill={fillOf(data.series[si])}
                  />
                );
              })}
              <text
                x={PAD.left + gi * bandW + bandW / 2}
                y={H - PAD.bottom + 14}
                textAnchor="middle"
                fill="var(--text-muted)"
                fontSize={9.5}
                fontFamily="var(--font-mono)"
              >
                {g.label}
              </text>
            </g>
          );
        })}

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
