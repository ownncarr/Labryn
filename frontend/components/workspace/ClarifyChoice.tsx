'use client';

import React, { useState } from 'react';
import { Check, CornerDownLeft } from 'lucide-react';

import type { ClarifyQuestion } from '@/lib/api';

/**
 * A question the user answers by CHOOSING.
 *
 * What this replaces. `understanding` produced a free-text `clarifyingQuestion`,
 * the API declared it, and NOTHING rendered it — so the entire mechanism was a
 * prompt hint that made the model ask in prose. Answering meant composing a
 * sentence, and the harness then had to re-interpret that sentence.
 *
 * Three rules this component exists to honour, each set server-side by
 * `engines/clarify` and each rendered rather than assumed:
 *
 *  - `because` is SHOWN. Without it the user cannot tell whether answering
 *    changes anything, and a question with no stated blocker is a
 *    conversational tic. The server refuses to send one, so if it is here it
 *    is real.
 *  - `allowsOther` is always true, so there is ALWAYS a free-text box. A fixed
 *    option list is a claim that the options are exhaustive and it never is —
 *    the user knows things about their own data that no profile contains.
 *  - `multiSelect` decides checkboxes versus a single choice. Not cosmetic:
 *    "which of these should be controlled for" and "which column is the
 *    target" are different questions and answering one as the other is wrong.
 *
 * It renders nothing on its own initiative. No question, no component — a
 * clarify affordance on a turn that was not blocked would train the user to
 * dismiss the one that matters.
 */
export const ClarifyChoice: React.FC<{
  question: ClarifyQuestion;
  /** Called with the chosen labels, or the typed text as a single entry. */
  onAnswer: (chosen: string[]) => void;
  busy?: boolean;
}> = ({ question, onAnswer, busy }) => {
  const [picked, setPicked] = useState<string[]>([]);
  const [typed, setTyped] = useState('');
  const [answered, setAnswered] = useState(false);

  const multi = question.multiSelect;
  // A typed answer WINS over a selection: the user reached past the options
  // deliberately, and silently discarding that in favour of a leftover click
  // would answer a different question than the one they meant.
  const answer = typed.trim() ? [typed.trim()] : picked;
  const canSend = answer.length > 0 && !busy && !answered;

  const toggle = (label: string) => {
    if (answered) return;
    setPicked((prev) =>
      multi
        ? prev.includes(label)
          ? prev.filter((p) => p !== label)
          : [...prev, label]
        : [label]
    );
    // Single-choice sends on click: an extra confirm step for one option is a
    // second thing to press for no information. Multi-select cannot, because
    // the second tick has not happened yet.
    if (!multi && !typed.trim()) {
      setAnswered(true);
      onAnswer([label]);
    }
  };

  const send = () => {
    if (!canSend) return;
    setAnswered(true);
    onAnswer(answer);
  };

  return (
    <div className="pane animate-fade-in p-3" data-answered={answered || undefined}>
      <div className="flex items-baseline gap-2">
        <span className="t-eyebrow shrink-0 rounded-full bg-[rgba(255,255,255,0.05)] px-2 py-0.5">
          {question.header}
        </span>
        <span className="t-md min-w-0 text-[var(--text-primary)]">{question.question}</span>
      </div>

      {/* Shown, not hidden behind a tooltip. This is the difference between a
          question worth answering and one the user learns to ignore. */}
      {question.because && (
        <p className="t-sm mt-1.5 max-w-[62ch] leading-relaxed text-[var(--text-muted)]">
          {question.because}
        </p>
      )}

      <div className="mt-3 flex flex-col gap-1">
        {question.options.map((option) => {
          const on = picked.includes(option.label);
          return (
            <button
              key={option.label}
              onClick={() => toggle(option.label)}
              disabled={answered || busy}
              data-active={on || undefined}
              className={`row-quiet flex items-start gap-2 px-3 py-2 text-left disabled:opacity-55 ${
                on ? 'bg-[rgba(255,255,255,0.055)]' : ''
              }`}
            >
              {/* The control shape IS the affordance: a box that fills means
                  "pick several", a dot means "pick one". Rendering both the
                  same way is how a multi-select gets answered as a single. */}
              <span
                aria-hidden
                className={`mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center border border-[var(--line)] ${
                  multi ? 'rounded-[3px]' : 'rounded-full'
                } ${on ? 'bg-[var(--text-secondary)]' : ''}`}
              >
                {on && multi && <Check className="h-2.5 w-2.5 text-[var(--surface-1)]" />}
              </span>
              <span className="min-w-0">
                <span className="t-sm block text-[var(--text-secondary)]">{option.label}</span>
                {option.description && (
                  <span className="t-xs mt-0.5 block leading-snug text-[var(--text-faint)]">
                    {option.description}
                  </span>
                )}
              </span>
            </button>
          );
        })}
      </div>

      {/* Always present, never conditional on `allowsOther` being false —
          the server sends it true on every question by design, and a client
          that could hide it would be able to present a closed list as
          complete. */}
      <div className="mt-2 flex items-center gap-2">
        <input
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') send();
          }}
          disabled={answered || busy}
          placeholder="Or say it in your own words…"
          className="t-sm min-w-0 flex-1 rounded-[var(--radius)] bg-[rgba(255,255,255,0.03)] px-2.5 py-1.5 text-[var(--text-secondary)] placeholder:text-[var(--text-faint)] disabled:opacity-55"
        />
        {(multi || typed.trim()) && (
          <button
            onClick={send}
            disabled={!canSend}
            className="raised t-sm flex shrink-0 items-center gap-1.5 rounded-[var(--radius)] px-2.5 py-1.5 text-[var(--text-secondary)] disabled:opacity-45"
          >
            <CornerDownLeft className="h-3 w-3" />
            {multi && picked.length > 1 ? `Send ${picked.length}` : 'Send'}
          </button>
        )}
      </div>
    </div>
  );
};
