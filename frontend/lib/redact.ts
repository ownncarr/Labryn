/**
 * The client half of "generated code is never shown".
 *
 * The server redacts too. This exists because a defence that lives only on the
 * server is one deploy away from failing: if an emitter is added, or an old
 * persisted row is replayed, or a backlog frame skips the redactor, the browser
 * must still be incapable of putting Python on screen.
 *
 * Three channels, closed here:
 *   1. step fields  — `cleanStep` is an ALLOW-list, so `codeSnippet` and
 *      `agentAction.args.code` cannot reach a component even by name.
 *   2. stdout       — a raw traceback echoes the offending source line and the
 *      host temp path. `cleanOutput` keeps the exception, drops the frames.
 *   3. prose        — fenced blocks are withheld by `Markdown`, which uses the
 *      same rule; paths in any string are scrubbed to a bare filename here.
 */

import type { InvestigationStep } from '@/types/labryn';

/** `C:\Users\Admin\AppData\Local\Temp\tmp1hpnz3y2.py` and friends. */
const WIN_PATH = /(?<!\w)[A-Za-z]:[\\/][^\s"'<>|*?]+/g;
/** A POSIX path, and only a path. The lookbehind used to exclude `:` alone,
 *  which is not enough now that `cleanDeep` runs over WHOLE payloads: the
 *  `/Users/x` inside `https://host/Users/x` matched, and a source URL in the
 *  provenance of an attached file was rewritten to its basename. A path starts
 *  a token — after whitespace, a quote, a bracket or the start of the string —
 *  never in the middle of a word or after another path segment. */
const NIX_PATH = /(?<![\w:./\\-])\/(?:home|Users|tmp|var|opt|mnt|private)\/[^\s"'<>|]*/g;

/** The sandbox's machine-readable payload. Not output; not for the reader. */
const RESULT_SENTINEL = /<<<LABRYNN_RESULT>>>.*$/gm;

/** Lines that open a stack frame. Everything indented under one is source. */
const FRAME = /^\s*File\s+["'].*["'],\s*line\s+\d+/;
/** The header, which can share a line with the sentence in front of it. */
const TRACEBACK_HEADER = /Traceback \(most recent call last\):[ \t]*/g;
const TRACEBACK_NOISE =
  /^(Traceback \(most recent call last\):|During handling of the above exception.*|The above exception was the direct cause.*)$/;

const basename = (p: string) => p.split(/[\\/]/).filter(Boolean).pop() || p;

/** Replace absolute filesystem paths with the bare filename. */
export function scrubPaths(text: string): string {
  return text.replace(WIN_PATH, (m) => basename(m)).replace(NIX_PATH, (m) => basename(m));
}

/**
 * Sandbox output, with the stack frames removed.
 *
 * A traceback is kept as its LAST line — the exception class and message, which
 * is the fact the reader acts on. The frames above it are dropped because each
 * one carries a host path and, for a SyntaxError or an in-line exception, the
 * offending source verbatim.
 */
export function cleanOutput(raw?: string | null): string {
  if (!raw) return '';
  const lines = raw.replace(/\r\n/g, '\n').replace(RESULT_SENTINEL, '').split('\n');
  const out: string[] = [];

  for (let i = 0; i < lines.length; i += 1) {
    // The header is not always alone on its line: the pipeline engine writes
    // `the step ran but failed: Traceback (most recent call last):` as ONE
    // line, so a whole-line test left the word standing above the frames it
    // had just removed. Stripped in place, `[ \t]*` only — eating the newline
    // would glue the next frame onto the sentence in front of it, and a frame
    // that no longer starts its line is a frame the test below cannot see.
    const line = lines[i].replace(TRACEBACK_HEADER, '');
    if (lines[i] && !line.trim()) continue; // the header WAS the whole line
    if (TRACEBACK_NOISE.test(line.trim())) continue;
    if (FRAME.test(line)) {
      // Drop the frame and the source it echoes: every following INDENTED line
      // is the offending source, a `^^^` caret ruler, or a nested frame. The
      // exception line itself is unindented, so it survives.
      while (i + 1 < lines.length && /^\s+\S/.test(lines[i + 1])) i += 1;
      continue;
    }
    out.push(line);
  }

  return scrubPaths(out.join('\n'))
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

/**
 * Every string in a payload, through `cleanOutput`.
 *
 * `cleanStep` can be an allow-list because a step has a known shape. A pipeline
 * run does not: the reason a step failed is free text the sandbox wrote, and it
 * arrives in `results[].error`, `results[].remediation`, `output`, and whatever
 * field the next capability adds. Enumerating them by hand is exactly how
 * `scrubPaths(why.error)` came to print a stack frame and the source line it
 * echoes. This closes the door on the SHAPE instead of on the field names, so a
 * run object physically cannot carry a traceback into the tree.
 */
export function cleanDeep<T>(value: T): T {
  if (typeof value === 'string') return cleanOutput(value) as unknown as T;
  if (Array.isArray(value)) return value.map((v) => cleanDeep(v)) as unknown as T;
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) out[k] = cleanDeep(v);
    return out as unknown as T;
  }
  return value;
}

/** Does this inline span read as CODE rather than as a name?
 *
 * Deliberately conservative in one direction only: a false positive costs the
 * reader one identifier rendered as "[code withheld]"; a false negative puts
 * generated source on screen, which is the rule this product does not break.
 */
const KEYWORD = /\b(import|from|def |class |lambda |print\(|return |for |while |if |fit|predict|read_csv|to_csv|DataFrame)\b/;
export function isStatement(text: string): boolean {
  const t = text.trim();
  if (!t) return false;
  if (KEYWORD.test(t)) return true;
  if (t.includes(';')) return true;
  // An assignment: `x = ...`, but not a comparison (`p == 0.05`), and not a
  // keyword argument on its own (`max_iter=1000` is an argument, not a line).
  if (/[^=!<>]=[^=]/.test(t) && /\s/.test(t)) return true;
  // A call with arguments: `foo(a, b)`. A bare `df.head()` is a name, not a
  // statement, so empty parens do not count.
  if (/\w\s*\([^)]+\)/.test(t)) return true;
  return false;
}

/** Fields a component is allowed to see. Anything else is dropped, by name.
 *
 * The SAME list as `_INVESTIGATION_STEP_FIELDS` in `backend/app/api/workflows.py`,
 * and `backend/tests/test_stream_contract.py` fails when the two disagree. Two
 * allow-lists is not duplication for its own sake — the server's is the security
 * boundary and this one is the "even if the server regresses" backstop, so both
 * have to exist — but a SILENT disagreement between them is a dead path: the
 * server stripped `peakRamMb` on the SSE and `/state` paths while this list and
 * `AgentActivity` both handled it, so a figure the sandbox had MEASURED was
 * invisible during the run that measured it and appeared only after a reload
 * (GET /api/projects filters steps with a deny-list, not an allow-list, so the
 * persisted copy came through) — and the server sent `groundingKind`, `status`
 * and `seq`, which this list dropped on every frame.
 *
 * Deliberately absent: `groundingKind`. It is the server's provenance ruling,
 * read by the evidence ledger out of the steps table; there is no
 * `InvestigationStep.groundingKind` in `types/labryn.ts` and no component reads
 * it, so keeping it here would whitelist a field nothing can consume. GET
 * /api/projects still sends it (that deny-list again) and this list is what
 * drops it — the backstop doing its job, not a reason to keep it. Also absent:
 * `factCheck`, which both type copies declare and no component reads yet, and
 * `codeSnippet`/`agentAction`, which are the whole point of the allow-list.
 */
const KEEP = [
  'id',
  'timestamp',
  'type',
  'title',
  'description',
  'stdout',
  'peakRamMb',
  'durationSec',
  'chart',
  'gate',
] as const;

/**
 * The ONLY way a step enters the UI. Every ingestion point — SSE live, SSE
 * backlog replay, and the project list on hydrate — routes through this.
 */
export function cleanStep(raw: unknown): InvestigationStep {
  const src = (raw ?? {}) as Record<string, unknown>;
  const out: Record<string, unknown> = {};
  for (const k of KEEP) if (src[k] !== undefined) out[k] = src[k];
  out.title = scrubPaths(String(out.title ?? ''));
  out.description = scrubPaths(String(out.description ?? ''));
  if (typeof out.stdout === 'string') out.stdout = cleanOutput(out.stdout);
  return out as unknown as InvestigationStep;
}
