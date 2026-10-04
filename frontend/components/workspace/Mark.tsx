'use client';

/**
 * THE MARK — Labrynn's logo as a system that is thinking.
 *
 * Not a character. The earlier draft was a rounded robot with a face, and it
 * read as a consumer chat assistant beside a product whose claim is rigour.
 * This is the logo itself (`public/logo.png`, used as a CSS mask so the real
 * asset's silhouette is the shape, never a redrawing of it) with light moving
 * through it, and a ring of instrumentation around it. State is carried by
 * how much of the mark is lit, how the light moves, and what the ring does —
 * which a face can only approximate, and which stays legible with every
 * animation switched off.
 *
 * The state is chosen by `lib/mood.ts` from what the harness reported and
 * from nothing else. Each emote is one class on the root; `globals.css` owns
 * the motion, so reduced-motion is one rule and every state still differs in
 * its static geometry:
 *
 *   idle      18% lit, one slow breath. Ring faint, dashed, still.
 *   reading   a bright band scans the mark top to bottom. Ring still.
 *   thinking  a highlight circles the mark, searching. Ring turns slowly;
 *             motes drift around it.
 *   working   the whole mark pulses; the ring turns fast with a hot arc;
 *             motes fall inward. The densest state.
 *   checking  the core is lit steady and the ring draws itself segment by
 *             segment — a tally.
 *   writing   the mark fills from the bottom, repeatedly.
 *   asking    half lit; the ring breathes outward and waits.
 *   done      fully lit in the measured hue; the ring closes solid. Still.
 *   stopped   half lit in the caution hue; the ring has a gap. Still.
 *   trouble   flicker, caution hue.
 */

import React from 'react';

import type { Emote } from '@/lib/mood';

// The hue per state lives in `globals.css` beside the motion (`.mark--done`
// and friends set `--mark-accent`), so the state is one class and nothing
// else — a style prop here would be a second owner of the same fact.

/** Six motes on fixed bearings; their motion is the state's. */
const MOTES = [12, 71, 130, 190, 250, 311];

export const Mark: React.FC<{ emote: Emote; label: string; size?: number }> = ({
  emote,
  label,
  size = 168,
}) => (
  <div
    className={`mark mark--${emote}`}
    role="img"
    aria-label={label}
    style={{ width: size, height: size }}
  >
    {/* The ring and the motes, in SVG so a dash can draw itself. 100-unit box;
        the ring sits at r=46 so its stroke stays inside. */}
    <svg viewBox="0 0 100 100" className="mark-svg" aria-hidden>
      <circle cx={50} cy={50} r={46} className="mark-ring mark-ring--base" />
      <circle cx={50} cy={50} r={46} className="mark-ring mark-ring--live" />
      <g className="mark-motes">
        {MOTES.map((deg, i) => (
          <circle
            key={deg}
            cx={50}
            cy={50}
            r={1.4}
            className="mark-mote"
            style={{
              ['--mote-angle' as string]: `${deg}deg`,
              animationDelay: `${i * 230}ms`,
            }}
          />
        ))}
      </g>
    </svg>
    {/* The glyph: the logo's own alpha is the mask. Everything inside is
        clipped to the mark, so the layers below are light moving INSIDE it. */}
    <div className="mark-glyph">
      <div className="mark-base" />
      <div className="mark-band" />
      <div className="mark-conic" />
      <div className="mark-level" />
    </div>
  </div>
);

export default Mark;
