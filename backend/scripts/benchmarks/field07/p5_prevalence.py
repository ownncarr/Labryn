"""ARM E -- how often does a REAL answer assert a rank the gate cannot see?

ARM C shows the gate's rank check is defeated by paraphrase. That is only worth
reporting if real answers use the paraphrases, so this probe counts them in
every answer the committed corpus holds -- agent runs from the live store,
benchmark run artifacts, and assistant chat messages.

READ-ONLY, `mode=ro`, and it reuses `field06.traces` rather than re-opening the
store a second way.

THE TWO VOCABULARIES:

  * `_SUPERLATIVE_RE` is IMPORTED from `antihallucination`, not retyped, with
    `_NOT_SUPERLATIVE` and `_METHOD_PHRASE_RE` applied the way
    `extract_claims` applies them (antihallucination.py:3151-3156). So
    "gate sees a rank here" means exactly what the gate means by it.
  * `PARAPHRASE` is MINE, and its membership is a judgement I am declaring.
    Every entry is a verb or noun phrase that asserts a rank and carries no
    word `_SUPERLATIVE_RE` matches. It is deliberately SHORT and literal: I
    would rather undercount the exposure than pad it. Excluded on purpose:
    "ahead", "above", "over", "more than", "beats" -- all comparative rather
    than superlative, so a sentence using one may be ranking two groups and not
    claiming a maximum. Counting those would inflate this figure.

WHAT THE HEADLINE CELL MEANS. An answer with a PARAPHRASE and no gate-visible
superlative asserts a rank that `_judge_superlative` is never asked about. It
is not necessarily WRONG -- it is unchecked, which is a different thing and is
the thing the badge is read as having excluded.

    python scripts/benchmarks/field07/p5_prevalence.py
"""
from __future__ import annotations

import collections
import json
import os
import pathlib
import re
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures  # noqa: E402


def _traces():
    """field06's read-only trace reader, loaded BY PATH.

    Putting `field06/` on `sys.path` to get it shadowed THIS directory's
    `fixtures` with field06's -- and the probe silently wrote its output into
    `field06/`. Loading by path is the only import of a sibling probe that
    cannot do that.
    """
    import importlib.util

    path = pathlib.Path(__file__).resolve().parents[1] / "field06" / "traces.py"
    spec = importlib.util.spec_from_file_location("field06_traces", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["field06_traces"] = mod
    spec.loader.exec_module(mod)
    return mod


traces = _traces()

#: Rank assertions carrying no word the gate's pattern matches. See the module
#: docstring: short, literal, and undercounting on purpose.
PARAPHRASE = re.compile(
    r"\b(leads?|leader|led\s+the|ranks?\s+first|ranked\s+first|comes?\s+first|"
    r"came\s+first|first\s+place|wins?|won|winner|number\s+one|no\.\s*1|"
    r"out\s+in\s+front|heads?\s+the|outranks?|outperforms?|tops?\s+the\s+(list|table|"
    r"ranking)|takes?\s+the\s+lead)\b",
    re.I,
)


def gate_visible_rank(text: str) -> list[str]:
    """Every rank word in `text` that `extract_claims` would raise a SUPERLATIVE
    claim on -- the production pattern, with the production suppressions."""
    from app.engines.antihallucination import (
        _METHOD_PHRASE_RE, _NOT_SUPERLATIVE, _SUPERLATIVE_RE,
    )

    method_spans = [m.span() for m in _METHOD_PHRASE_RE.finditer(text or "")]
    out = []
    for m in _SUPERLATIVE_RE.finditer(text or ""):
        word = m.group().lower()
        if word in _NOT_SUPERLATIVE:
            continue
        if any(a <= m.start() < b for a, b in method_spans):
            continue
        out.append(word)
    return out


def chat_answers() -> list[dict]:
    """Assistant messages from the live store. A chat turn is where the badge
    the product renders actually appears, so it belongs in this population."""
    db = pathlib.Path(os.environ.get(
        "LOCALAPPDATA", "")) / "Labrynn" / "state" / "labrynn.db"
    conn = sqlite3.connect("file:" + db.as_posix() + "?mode=ro", uri=True)
    cols = [d[1] for d in conn.execute("PRAGMA table_info(messages)")]
    role = "role" if "role" in cols else None
    body = next((c for c in ("content", "text", "body") if c in cols), None)
    if not body:
        conn.close()
        return []
    q = f"SELECT {body}" + (f", {role}" if role else "") + " FROM messages"
    out = []
    for row in conn.execute(q):
        text, r = (row[0], row[1] if role else "")
        # "agent" is what this store calls it. The first version of this
        # filter looked for "assistant" and returned ZERO of 278 rows -- an
        # empty population that would have read as "chat answers never rank".
        if role and str(r).lower() not in ("assistant", "agent", "ai", "model"):
            continue
        if text:
            out.append({"source": "chat", "answer": str(text)})
    conn.close()
    return out


def nested_run_answers() -> list[dict]:
    """Answers from probe artifacts that hold their runs under a `runs` key.

    `traces.json_runs()` only recognises a file whose `steps` list is at the
    TOP level, so it does not see FIELD_06's or this seat's live-probe output --
    and those are the only live runs in this repository on domains no model had
    seen. FIELD_06's single certified-and-wrong answer lives here and nowhere
    else, so a prevalence figure that omits this source omits the case that
    started the question.
    """
    out = []
    root = pathlib.Path(__file__).resolve().parents[1]
    for f in sorted(root.glob("field0*/p*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        runs = d.get("runs") if isinstance(d, dict) else None
        if not (isinstance(runs, list) and runs and isinstance(runs[0], dict)
                and "answer" in runs[0]):
            continue
        for r in runs:
            if (r.get("answer") or "").strip():
                out.append({"source": f"live:{f.parent.name}",
                            "answer": str(r["answer"]),
                            "certifiable": r.get("certifiable")})
    return out


def main() -> int:
    fixtures.isolate()
    fixtures.assert_isolated()

    population = [
        {"source": r["source"], "answer": r.get("answer") or "",
         "certifiable": ((r.get("state") or {}).get("gate") or {}).get("certifiable")
         if isinstance(r.get("state"), dict) else None}
        for r in traces.all_runs()
    ] + chat_answers() + nested_run_answers()
    population = [p for p in population if p["answer"].strip()]

    rows = []
    for p in population:
        seen = gate_visible_rank(p["answer"])
        para = [m.group().lower() for m in PARAPHRASE.finditer(p["answer"])]
        rows.append({**p, "answer": p["answer"][:400],
                     "gateVisible": sorted(set(seen)),
                     "paraphrase": sorted(set(para))})

    tab = collections.Counter(
        (bool(r["gateVisible"]), bool(r["paraphrase"])) for r in rows)
    by_source = {}
    for src in sorted({r["source"] for r in rows}):
        s = [r for r in rows if r["source"] == src]
        by_source[src] = {
            "answers": len(s),
            "paraphraseOnly": sum(1 for r in s
                                  if r["paraphrase"] and not r["gateVisible"]),
            "gateVisible": sum(1 for r in s if r["gateVisible"]),
            "anyRankWord": sum(1 for r in s if r["paraphrase"] or r["gateVisible"]),
        }
    words = collections.Counter(w for r in rows for w in r["paraphrase"])
    # The cell crossed with the badge: an answer that ranks in a paraphrase,
    # carries no word the gate can see, and was CERTIFIED.
    unchecked_certified = [
        r for r in rows
        if r["paraphrase"] and not r["gateVisible"] and r.get("certifiable") is True]
    summary = {
        "answers": len(rows),
        "gateVisibleAndParaphrase": tab[(True, True)],
        "gateVisibleOnly": tab[(True, False)],
        "PARAPHRASE_ONLY_the_unchecked_cell": tab[(False, True)],
        "noRankWordAtAll": tab[(False, False)],
        "bySource": by_source,
        "commonestParaphrases": words.most_common(10),
        "uncheckedRankAndCERTIFIED": len(unchecked_certified),
    }
    print(json.dumps(summary, indent=1))
    print()
    print("SAMPLE of the unchecked cell (paraphrase rank, no gate-visible word):")
    for r in [r for r in rows if r["paraphrase"] and not r["gateVisible"]][:6]:
        print(f"  [{r['source']}] {r['paraphrase']} :: "
              f"{r['answer'][:150].replace(chr(10), ' ')!r}")
    print()
    print("CERTIFIED answers whose rank claim the gate never saw:")
    for r in unchecked_certified[:8]:
        print(f"  [{r['source']}] {r['paraphrase']} :: "
              f"{r['answer'][:150].replace(chr(10), ' ')!r}")
    print()
    print("wrote", fixtures.dump("p5_prevalence.json",
                                 {"summary": summary, "rows": rows}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
