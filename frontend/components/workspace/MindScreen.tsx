'use client';

/**
 * The agent's mind, as a screen.
 *
 * Not a log and not a spinner: a small lit panel that SHOWS the phase the run
 * is in, the way the LED screen on a cooler shows what the machine is doing.
 * The step list underneath still says it in words; this says it at a glance,
 * from across a desk.
 *
 * THE ONE RULE, and it is the product's rule rather than a graphics one: THE
 * SCENE IS DRIVEN ONLY BY STATE THE HARNESS REPORTED. There is no ambient
 * "looks busy" mode. When nothing is running the screen is visibly at rest —
 * a slow pulse and nothing else — because a panel that animates while the
 * harness is idle is a picture of work that is not happening, which is the
 * fabrication this whole product exists to refuse. Every moving element below
 * is tied to a real `StepType` the run emitted.
 *
 * Hand-rolled SVG, like `Sparkline` and `BarChart`. No graph or animation
 * library: six runtime dependencies stay six. Motion lives in `globals.css`
 * under `@keyframes mind-*`, so the reduced-motion rule there governs it
 * centrally instead of each scene remembering.
 */

import React from 'react';

import type { InvestigationStep, StepType } from '@/types/labryn';

/** What the screen is showing. `idle` is a real state, not a fallback. */
export type Phase = 'idle' | 'reading' | 'thinking' | StepType;

/** Each phase's accent, from the tokens this app already uses for measured /
 *  projected / caution rather than a second palette invented here. */
const ACCENT: Record<string, string> = {
  idle: 'var(--text-faint)',
  reading: 'var(--measured)',
  thinking: 'var(--projected)',
  PROFILE: 'var(--measured)',
  HYPOTHESIS: 'var(--projected)',
  EXECUTION: 'var(--accent)',
  OBSERVATION: 'var(--accent)',
  FINDING: 'var(--measured)',
};

/**
 * The screen's phase, in words — for `aria-label` only.
 *
 * These were a visible caption under the scene; that line is gone, because a
 * status sentence under the picture turned the panel back into the status
 * widget it replaced. The first entry of each list is now the accessible name
 * of the drawing, which is the one place the phase still has to be readable as
 * text.
 *
 * EVERY ALTERNATE IS TRUE OF ITS PHASE. This is the tempting place to write
 * flavour — a rotating verb makes a product feel alive — and it is also the
 * place where flavour becomes a claim: "Checking types and nulls" under
 * PROFILE is honest because the profiler genuinely measures nulls, cardinality
 * and ranges, and "Fitting the model" under EXECUTION would NOT be, because
 * execution is any analysis step. So the alternates restate what the phase
 * already is rather than inventing detail the harness did not report.
 *
 * The step's own title still appears beside it, and that is the specific fact.
 */
const CAPTIONS: Record<string, string[]> = {
  idle: ['Waiting for a question', 'Nothing running', 'Ready when you are'],
  reading: ['Reading the question', 'Working out what you asked'],
  thinking: ['Choosing what to do next', 'Weighing the options', 'Planning the step'],
  PROFILE: [
    'Reading the dataset',
    'Counting rows and columns',
    'Checking types and nulls',
    'Measuring what is in the file',
  ],
  HYPOTHESIS: [
    'Forming a hypothesis',
    'Writing down what would refute it',
    'Pre-registering the claim',
  ],
  EXECUTION: ['Writing the analysis', 'Preparing the step', 'Setting up the test'],
  OBSERVATION: [
    'Running it in the sandbox',
    'Watching the ceilings',
    'Reading what came back',
  ],
  FINDING: [
    'Reaching a conclusion',
    'Checking it against the evidence',
    'Deciding what it supports',
  ],
};

const W = 260;
const H = 150;

/** Deterministic pseudo-random in [0,1), ROUNDED.
 *
 *  Seeded rather than `Math.random()` so the scene is identical on every paint.
 *  Rounded to three places because seeding alone was not enough: the raw value
 *  runs to seventeen significant figures, and `Math.sin`'s last bits are
 *  implementation-defined — so the server and the browser could format the same
 *  number as two different strings and React reported a hydration mismatch on
 *  markup that was, arithmetically, the same. Three places is far finer than a
 *  pixel or a millisecond of delay can express. */
function rand(seed: number): number {
  const x = Math.sin(seed * 127.1) * 43758.5453;
  return Math.round((x - Math.floor(x)) * 1000) / 1000;
}

/** PROFILE — a column sweep over a grid of cells.
 *  Literal on purpose: profiling IS reading the file column by column, so the
 *  picture is the operation rather than a metaphor for it. */
const Reading: React.FC<{ accent: string }> = ({ accent }) => {
  const cols = 14;
  const rows = 7;
  return (
    <g>
      {Array.from({ length: cols * rows }, (_, i) => {
        const c = i % cols;
        const r = Math.floor(i / cols);
        return (
          <rect
            key={i}
            x={16 + c * 16}
            y={26 + r * 14}
            width={10}
            height={8}
            rx={1.5}
            fill={accent}
            className="mind-cell"
            // The sweep is a delay ramp across columns, so the lit edge moves
            // left to right without a second animation to keep in sync.
            style={{ animationDelay: `${Math.round(c * 90 + rand(i) * 60)}ms`, opacity: 0.18 }}
          />
        );
      })}
    </g>
  );
};

/** HYPOTHESIS — two clouds and a proposed line between them.
 *  DASHED, always. A hypothesis is a claim nobody has measured yet, and this
 *  codebase draws an untested relationship as a dashed stroke everywhere else
 *  (`GraphCanvas`); a solid line here would say "established" in a picture. */
const Hypothesising: React.FC<{ accent: string }> = ({ accent }) => (
  <g>
    {Array.from({ length: 22 }, (_, i) => (
      <circle
        key={i}
        cx={Math.round(i < 11 ? 44 + rand(i) * 46 : 172 + rand(i) * 46)}
        cy={Math.round(38 + rand(i + 50) * 74)}
        r={2}
        fill={accent}
        className="mind-mote"
        style={{ animationDelay: `${Math.round(rand(i + 90) * 1800)}ms`, opacity: 0.5 }}
      />
    ))}
    <path
      d={`M 92 ${H / 2} C 122 ${H / 2 - 22}, 148 ${H / 2 + 22}, 176 ${H / 2}`}
      fill="none"
      stroke={accent}
      strokeWidth={1.25}
      strokeDasharray="5 4"
      className="mind-claim"
    />
  </g>
);

/** EXECUTION — a pulse travelling along a path, one stage at a time. */
const Executing: React.FC<{ accent: string }> = ({ accent }) => {
  const y = H / 2;
  const stages = [40, 90, 140, 190, 224];
  return (
    <g>
      <path
        d={`M 34 ${y} H 226`}
        stroke="var(--line)"
        strokeWidth={1}
        fill="none"
      />
      {stages.map((x, i) => (
        <circle
          key={x}
          cx={x}
          cy={y}
          r={4}
          fill={accent}
          className="mind-stage"
          style={{ animationDelay: `${i * 260}ms`, opacity: 0.25 }}
        />
      ))}
      <circle cx={34} cy={y} r={3} fill={accent} className="mind-pulse" />
    </g>
  );
};

/** OBSERVATION — work inside a containment ring.
 *  The ring is the sandbox: the ceilings are the reason generated code may run
 *  at all, so the picture of "running it" is a picture of something bounded. */
const Observing: React.FC<{ accent: string }> = ({ accent }) => (
  <g>
    <rect
      x={78}
      y={H / 2 - 36}
      width={104}
      height={72}
      rx={10}
      fill="none"
      stroke={accent}
      strokeWidth={1}
      strokeDasharray="3 5"
      className="mind-ring"
      opacity={0.55}
    />
    {Array.from({ length: 9 }, (_, i) => (
      <rect
        key={i}
        x={92 + (i % 3) * 28}
        y={H / 2 - 24 + Math.floor(i / 3) * 18}
        width={16}
        height={10}
        rx={2}
        fill={accent}
        className="mind-cell"
        style={{ animationDelay: `${i * 140}ms`, opacity: 0.2 }}
      />
    ))}
  </g>
);

/** FINDING — the motes settle onto one line. Something has been concluded. */
const Concluding: React.FC<{ accent: string }> = ({ accent }) => (
  <g>
    <line
      x1={44}
      y1={H / 2}
      x2={216}
      y2={H / 2}
      stroke={accent}
      strokeWidth={1.25}
      className="mind-settle"
    />
    {Array.from({ length: 14 }, (_, i) => (
      <circle
        key={i}
        cx={50 + i * 12}
        cy={H / 2}
        r={2.5}
        fill={accent}
        className="mind-mote"
        style={{ animationDelay: `${i * 70}ms`, opacity: 0.75 }}
      />
    ))}
  </g>
);

/** IDLE — nothing but the agent, dozing.
 *
 *  THE BREATHING RING AND ITS DOT ARE GONE. They predate the mascot and did the
 *  same job it now does: with both on screen the panel showed TWO things that
 *  each meant "the agent, at rest" — a pulsing dot and a figure — and a reader
 *  reasonably asked which one was the agent. The character carries idle on its
 *  own, through a dipped head and a narrowed eye, so the scene behind it is
 *  empty on purpose. */
const Resting: React.FC = () => null;

/**
 * THE AGENT — the Labrynn mark, with the run moving through it.
 *
 * WHY THIS AND NOT A CHARACTER. The first version was a little lamp-headed
 * figure: competent, and the same mascot every agent product ships. It said
 * nothing about THIS product. The mark in `public/logo.png` is a set of
 * interlocking rounded arms folding in on a square core, and that form is
 * already the right idea — a route in, and a middle to reach.
 *
 * (The name is Labrynn. It is NOT "labyrinth", and an earlier draft of this
 * comment justified the whole design on that wordplay — which is a claim about
 * the product that nobody made. The reason is the mark's own geometry, which
 * needs no pun to hold.)
 *
 * So the agent is the mark, and the bright point travelling it is the run. It
 * moves inward while work is happening and parks at the opening when nothing
 * is, which means one element carries both states without a second pose to
 * design. On FINDING it reaches the core and the centre lights.
 *
 * Drawn rather than imported because a PNG cannot have a moving point, and
 * traced from the mark's proportions so it reads as the logo at a glance.
 */

/** The route, opening to core. One definition, used for BOTH the drawn path
 *  and the point's `offset-path`, so it can never travel a line the picture
 *  does not show. Mirrored in `globals.css` as the `offset-path` value — the
 *  one place the two must agree, and the comment there says so too. */
const MARK_PATH =
  'M 6 30 L 6 10 Q 6 6 10 6 L 44 6 Q 48 6 48 10 L 48 44 Q 48 48 44 48 ' +
  'L 16 48 Q 12 48 12 44 L 12 20 Q 12 16 16 16 L 38 16 Q 42 16 42 20 ' +
  'L 42 38 Q 42 42 38 42 L 26 42 Q 22 42 22 38 L 22 30';

const Mascot: React.FC<{ phase: Phase; accent: string; alone?: boolean }> = ({
  phase,
  accent,
  alone = false,
}) => {
  const resting = phase === 'idle';
  const arrived = phase === 'FINDING';
  // ALONE, IT TAKES THE MIDDLE. The mark sits bottom-left so a scene has the
  // rest of the frame — but at rest there IS no scene, and in a tall panel that
  // left the mark stranded low in an empty rectangle. With nothing to share the
  // space with it centres and grows.
  const place = alone
    ? `translate(${W / 2 - 34} ${H / 2 - 34}) scale(1.25)`
    : `translate(8 ${H - 62}) scale(0.92)`;
  return (
    <g
      className={`mind-mark ${resting ? 'mind-mark--rest' : 'mind-mark--run'}`}
      transform={place}
    >
      {/* The walls. Two strokes: the mark's weight, and a faint wash under it
          so the path reads as a groove rather than a wire. */}
      <path d={MARK_PATH} fill="none" stroke={accent} strokeWidth={5} opacity={0.1}
            strokeLinecap="round" strokeLinejoin="round" />
      <path d={MARK_PATH} fill="none" stroke={accent} strokeWidth={1.5} opacity={0.5}
            strokeLinecap="round" strokeLinejoin="round" />

      {/* The core. Lit only when the run reached it. */}
      <rect
        x={19} y={27} width={8} height={8} rx={2.5}
        fill={arrived ? accent : 'none'}
        stroke={accent}
        strokeWidth={1.25}
        opacity={arrived ? 0.95 : 0.35}
        className={arrived ? 'mind-core' : undefined}
      />

      {/* The run itself. */}
      <circle r={2.75} fill={accent} className="mind-seeker" />
    </g>
  );
};


export const MindScreen: React.FC<{
  phase: Phase;
  /** Grow to fill the height available instead of sitting at its own aspect.
   *  Used when the screen IS the panel — with no steps yet there is nothing
   *  else for the space to go to. */
  fill?: boolean;
}> = ({ phase, fill = false }) => {
  const accent = ACCENT[phase] ?? 'var(--text-faint)';
  // ONE STABLE LABEL PER PHASE, for the screen reader only. The rotation that
  // used to drive the visible caption still ran after the caption was removed,
  // which would have made an assistive reader announce a new sentence every
  // few seconds about a picture that had not changed.
  const label = (CAPTIONS[phase] ?? ['Working'])[0];

  return (
    <div
      className={`mind-shell ${fill ? 'mind-shell--fill' : ''}`}
      style={{ ['--mind-accent' as string]: accent }}
    >
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="mind-svg"
        role="img"
        aria-label={label}
        // `meet` keeps the scene's proportions when the shell is tall, so a
        // filled panel shows a bigger scene rather than a stretched one.
        preserveAspectRatio="xMidYMid meet"
      >
        {/* The agent stands in the scene it is working on, always — including
            at rest, where it dozes. */}
        <Mascot phase={phase} accent={accent} alone={phase === 'idle'} />
        {phase === 'PROFILE' || phase === 'reading' ? (
          <Reading accent={accent} />
        ) : phase === 'HYPOTHESIS' || phase === 'thinking' ? (
          <Hypothesising accent={accent} />
        ) : phase === 'EXECUTION' ? (
          <Executing accent={accent} />
        ) : phase === 'OBSERVATION' ? (
          <Observing accent={accent} />
        ) : phase === 'FINDING' ? (
          <Concluding accent={accent} />
        ) : (
          <Resting />
        )}
      </svg>

      {/* NO CAPTION HERE. The screen is the agent, and a line of text under it
          made the panel read as a status widget again — which is the thing it
          replaced. The words live where words belong: the chat says what is
          happening while it happens, and the step list below says what ran.
          The scene and its colour carry the phase, and `aria-label` on the svg
          carries it to a screen reader, so nothing is lost by not printing it. */}
    </div>
  );
};

export default MindScreen;
