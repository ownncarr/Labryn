'use client';

import React from 'react';

import { isStatement, scrubPaths } from '@/lib/redact';

/**
 * The small slice of Markdown the model actually writes.
 *
 * Replies were rendered inside a single <p>, so newlines collapsed and a ten
 * item list arrived as one unbroken wall of text with `**bold**` and `1.` shown
 * literally. This renders the subset that appears in practice — headings, lists,
 * bold, italic, inline code and fenced code — and leaves anything else as plain
 * text, so an unrecognised construct is never worse than it is today.
 *
 * Deliberately not a Markdown library. The model's output is a predictable
 * subset, this is ~100 lines with no dependency, and it lets the list and code
 * styling match the rest of the workspace exactly.
 */

const INLINE = /(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g;

/** `**bold**`, `*italic*` and `` `code` `` inside one line. */
function inline(text: string, keyPrefix: string): React.ReactNode[] {
  return text.split(INLINE).filter(Boolean).map((tok, i) => {
    const key = `${keyPrefix}-${i}`;
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return (
        <strong key={key} className="font-semibold text-[var(--text-primary)]">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      const body = tok.slice(1, -1);
      // Inline backticks carry two very different things: a column name
      // (`plan_tier`) which is the whole reason this renderer has a code style,
      // and a statement (`df = pd.read_csv('x.csv'); model.fit(X, y)`) which is
      // generated code and is never shown. Fenced blocks were withheld and this
      // was not, so the rule had a one-line hole in it. The test is for a
      // STATEMENT, not for a token: an assignment, a call with arguments, a
      // keyword, or a semicolon.
      if (isStatement(body)) {
        return (
          <span key={key} className="italic text-[var(--text-faint)]">
            [code withheld]
          </span>
        );
      }
      return (
        <code
          key={key}
          className="rounded-[var(--radius-sm)] bg-[var(--surface-3)] px-1 py-1 font-mono text-[0.92em] text-[var(--text-primary)]"
        >
          {body}
        </code>
      );
    }
    if (tok.startsWith('*') && tok.endsWith('*') && tok.length > 2) {
      return (
        <em key={key} className="text-[var(--text-primary)]">
          {tok.slice(1, -1)}
        </em>
      );
    }
    return <React.Fragment key={key}>{tok}</React.Fragment>;
  });
}

const BULLET = /^\s*[-*+]\s+(.*)$/;
const NUMBERED = /^\s*(\d+)[.)]\s+(.*)$/;
const HEADING = /^(#{1,4})\s+(.*)$/;

type Block =
  | { kind: 'p'; lines: string[] }
  | { kind: 'ul' | 'ol'; items: string[] }
  | { kind: 'h'; level: number; text: string }
  | { kind: 'code'; lines: string[]; unclosed?: boolean };

function parse(src: string): Block[] {
  const out: Block[] = [];
  const lines = (src || '').replace(/\r\n/g, '\n').split('\n');
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (line.trim().startsWith('```')) {
      const body: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith('```')) body.push(lines[i++]);
      // An odd number of fences meant everything after the last one vanished
      // with no indication anything had been dropped. The body still cannot be
      // printed — it may be code — but the reader is told the message did not
      // end where it appears to.
      const closed = i < lines.length;
      i += 1; // closing fence, if there was one
      out.push({ kind: 'code', lines: body, unclosed: !closed });
      continue;
    }

    if (!line.trim()) {
      i += 1;
      continue;
    }

    const heading = HEADING.exec(line);
    if (heading) {
      out.push({ kind: 'h', level: heading[1].length, text: heading[2] });
      i += 1;
      continue;
    }

    if (BULLET.test(line) || NUMBERED.test(line)) {
      const ordered = NUMBERED.test(line);
      const items: string[] = [];
      while (i < lines.length) {
        const m = ordered ? NUMBERED.exec(lines[i]) : BULLET.exec(lines[i]);
        if (!m) break;
        items.push(ordered ? m[2] : m[1]);
        i += 1;
      }
      out.push({ kind: ordered ? 'ol' : 'ul', items });
      continue;
    }

    // A paragraph runs until a blank line or the start of another block.
    const para: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !BULLET.test(lines[i]) &&
      !NUMBERED.test(lines[i]) &&
      !HEADING.test(lines[i]) &&
      !lines[i].trim().startsWith('```')
    ) {
      para.push(lines[i]);
      i += 1;
    }
    out.push({ kind: 'p', lines: para });
  }
  return out;
}

export const Markdown: React.FC<{ text: string; className?: string }> = ({
  text,
  className = '',
}) => (
  // THE CALLER DECLARES THE SIZE, HERE, ONCE. Every block below inherits it —
  // paragraphs and list items set no size of their own — and the only
  // deliberate departures are a heading (one step up) and inline code (0.92em,
  // which is optical: a mono face at the same px reads larger than the text
  // around it). Anything that adds a fourth measure to this component is the
  // thing that made a reply look assembled from three different documents.
  <div className={`min-w-0 space-y-2 [overflow-wrap:anywhere] ${className}`}>
    {/* Every prose surface in the product goes through here, so this is the
        cheapest place to guarantee no host filesystem path is ever printed. */}
    {parse(scrubPaths(text || '')).map((b, i) => {
      if (b.kind === 'code') {
        // Fenced blocks are the one construct that is reliably generated CODE,
        // and code is never shown. It is still PARSED — swallowing the fence
        // keeps the prose around it readable — but the body is dropped here,
        // in the renderer, so no reply can put source on screen by writing it
        // into a message. This is the client half of a rule the server also
        // enforces; a guard that lives on one side only is one deploy from
        // failing.
        return (
          // INHERITS THE BODY SIZE. It was `t-sm`, a step DOWN, so a quoted
          // line was smaller than the paragraph above it for no reason the
          // reader could infer. Italic and the faint ink already say it is a
          // quote; size is not needed and was only adding a third measure.
          <p key={i} className="italic text-[var(--text-faint)]">
            A code block was left out — Labrynn keeps the analysis code inside the harness.
            {b.unclosed
              ? ' Its fence was never closed, so the rest of this message was inside it.'
              : ''}
          </p>
        );
      }
      if (b.kind === 'h') {
        return (
          <p
            key={i}
            // ONE STEP UP FROM BODY, not the same size. This was `t-md` — the
            // caller's body size — so a heading differed from a paragraph by
            // weight alone and the reply read as one flat block. `t-lg` over a
            // `t-md` body is 14.6/12.3, inside the 1.125-1.2 ratio this product
            // uses between steps.
            className="pt-1 t-lg font-semibold text-[var(--text-primary)]"
          >
            {inline(b.text, `h${i}`)}
          </p>
        );
      }
      if (b.kind === 'ul' || b.kind === 'ol') {
        const List = b.kind === 'ol' ? 'ol' : 'ul';
        return (
          <List
            key={i}
            className={`space-y-1 pl-4 ${
              b.kind === 'ol' ? 'list-decimal' : 'list-disc'
            } marker:text-[var(--text-faint)]`}
          >
            {b.items.map((item, j) => (
              <li key={j} className="pl-1 leading-relaxed">
                {inline(item, `${i}-${j}`)}
              </li>
            ))}
          </List>
        );
      }
      if (b.kind === 'p') {
        return (
          <p key={i} className="leading-relaxed">
            {inline(b.lines.join(' '), `p${i}`)}
          </p>
        );
      }
      return null;
    })}
  </div>
);
