'use client';

import React from 'react';

/**
 * A run's figure, plotted. Nothing else.
 *
 * This component is a PURE RENDERER and is deliberately incapable of being
 * anything else. It holds no sample series, no default `points`, no dev
 * fixture, and no fallback that draws something when the caller has nothing:
 * an empty `points` renders `null`, and the caller shows its own honest note in
 * the pane's shape.
 *
 * The reason is where it is used. The right rail of the saved-pipeline screen
 * is a provenance panel — it exists to say where a number came from — so a
 * point this component invented would be the worst thing the product could
 * draw. Every dot here is a figure a run actually produced, because there is no
 * code path by which a dot can arrive from anywhere else.
 *
 * THE CONTRACT, deliberately small:
 *   points  one entry per run that produced a figure, oldest first. `at` is the
 *           run's timestamp, `value` the figure. Both required — a point with
 *           no provenance is not a point.
 *   label   what the values ARE (e.g. "D² log-loss skill vs. class prior").
 *           Used as the accessible name and in each dot's tooltip, so a reader
 *           hovering a dot is told the metric, never a bare number.
 *
 * The date axis is NOT drawn here. The caller already formats run timestamps
 * for its own rows and one formatter per page beats two that can disagree.
 */
export interface SparkPoint {
  /** ISO-8601 timestamp of the run that produced `value`. */
  at: string;
  /** The figure that run measured. */
  value: number;
}

const W = 320;
const H = 56;
const PAD = 6;

const Sparkline: React.FC<{
  points: SparkPoint[];
  label?: string;
  className?: string;
}> = ({ points, label, className }) => {
  // No points, no chart. Not an axis with nothing on it, not a flat line at
  // zero — both of those are a drawing that says something was measured.
  if (points.length === 0) return null;

  const values = points.map((p) => p.value);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min;

  const x = (i: number) =>
    points.length === 1 ? W / 2 : PAD + (i / (points.length - 1)) * (W - PAD * 2);
  // Every run scoring the same is a real outcome, not a divide-by-zero: draw it
  // level through the middle rather than pinned to the floor, which would read
  // as the worst possible score.
  const y = (v: number) =>
    span === 0 ? H / 2 : H - PAD - ((v - min) / span) * (H - PAD * 2);

  const line = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i)} ${y(p.value)}`).join(' ');

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className={`h-auto w-full ${className || ''}`}
      role="img"
      aria-label={label ? `${label}, ${points.length} runs` : `${points.length} runs`}
    >
      {points.length > 1 && (
        <path
          d={line}
          fill="none"
          stroke="var(--measured)"
          strokeWidth={1.5}
          strokeLinecap="round"
          strokeLinejoin="round"
          vectorEffect="non-scaling-stroke"
        />
      )}
      {points.map((p, i) => (
        <circle key={`${p.at}-${i}`} cx={x(i)} cy={y(p.value)} r={2.6} fill="var(--measured)">
          <title>{`${p.value}${label ? ` ${label}` : ''} — ${p.at}`}</title>
        </circle>
      ))}
    </svg>
  );
};

export default Sparkline;
