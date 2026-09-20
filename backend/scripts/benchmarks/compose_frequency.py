"""Does this harness need a COMPOSITION engine? Measure it, then decide.

Reproduces every number in `ledgers/BUILD_COMPOSE.md`. The build it was written
for was REFUSED on these numbers, so this file exists to let the refusal be
re-checked rather than believed.

    backend/.venv/Scripts/python.exe scripts/benchmarks/compose_frequency.py

Read-only throughout: it opens the live store `mode=ro`, reads recorded run
artifacts and recorded evidence ledgers, makes no LLM call, touches no
workspace and re-runs nothing. A live re-run would prove nothing anyway --
measured route spread in this harness is 47%.

FOUR QUESTIONS, in the order the generalization gate asks them:

  1  PRIZE    of the runs that abstained, how many held, in their own
              observations, the inputs to the answer they did not give?
  2  SHAPES   which composition shapes occur in the recorded corpus at all?
  3  STATED   is the combining rule written in the corpus, or must it be known?
  4  NULL     and -- the one that decides it -- does "composable from two held
              numbers" mean anything, or is it a function of pool size?

Question 4 is the reason this is a measurement script and not an engine. The
pairwise search that would power a composition engine certifies an ARBITRARY
figure as "derived from recorded observations" 34% of the time on the median
real evidence ledger and 100% of the time past 300 recorded numbers. That is
the same defect `antihallucination._DERIVATION_POOL` was cut to 12 to close,
rediscovered from the other end; this script's §4 is the independent check that
the cap still sits in the safe band.
"""
from __future__ import annotations

import collections
import itertools
import json
import os
import pathlib
import random
import re
import sqlite3
import statistics
import sys

BACKEND = pathlib.Path(__file__).resolve().parents[2]
BENCH = BACKEND / "scripts" / "benchmarks"
WORKSPACE = BACKEND / "workspace"
STORE = pathlib.Path(os.path.expandvars(r"%LOCALAPPDATA%\Labrynn\state\labrynn.db"))

#: Any figure, with thousands separators, as a document or a tool writes one.
NUM = re.compile(r"-?\d[\d,]*\.?\d*")

#: A project directory named after a recorded benchmark task.
TASK_IN_NAME = re.compile(r"(?:^|[^0-9])(?:dab|dabstep)[-_](?:batch[-_])?(\d{1,4})(?:[^0-9]|$)")

#: The six shapes the composition brief named, as surface markers.
#:
#: DELIBERATELY OVER-BROAD. A detector that over-matches and is then read by
#: hand cannot undercount, and undercounting is the only error that would let a
#: build through on a frequency it does not have. Every hit these produce is
#: printed with its surrounding text for exactly that reason.
SHAPES = {
    "A + signed delta": re.compile(
        r"\b(adjustment|correction|amendment|revision)\b[^.\n]{0,80}\b(against|to|for)\b"
        r"[^.\n]{0,60}\b(bulletin|report|figure|total|statement|filing|return|notice|record|account)\b", re.I),
    "supersession": re.compile(
        r"\b(superseded|supersedes|withdrawn|rescinded|in force|revoked|replaces|replaced by)\b", re.I),
    "stated rule binding two NAMED quantities": re.compile(
        r"\b(?:is|equals)\s+the\s+[\w' -]{2,40}\s+"
        r"(?:plus|minus|less|times|divided by|multiplied by)\s+the\s+[\w' -]{2,40}", re.I),
    "rule with the operand applied": re.compile(
        r"\bwith the [\w' -]{2,40}\s+(applied|deducted|added|subtracted|included|excluded)\b", re.I),
    "unit conversion / scale": re.compile(
        r"\b(in thousands|in millions|figures? (?:are|in) [\w ]{0,12}(thousand|million)|x\s?1,?000)\b", re.I),
    "sum over a cited SET": re.compile(
        r"\bthe (?:sum|total) of (?:the )?(?:all )?[\w' -]{2,40}\b(?: and | plus |,)", re.I),
    # NOT a composition shape -- present so the census can SUBTRACT it. These
    # are the run's own `derive` ops and a manual's row-wise column formula,
    # which `transform_data` and `run_python` already own. They are the bulk of
    # anything an arithmetic detector finds, and counting them as composition
    # is how a 1-in-97 capability is sold as a 1-in-7 one.
    "(not composition) column arithmetic over a file": re.compile(
        r"[A-Za-z_][\w ]{2,30}\s*=\s*[A-Za-z_][\w ]{0,30}\s*[-+*/]\s*[A-Za-z_]", re.I),
}


def numbers_in(text: str, cap: int = 1200) -> list[float]:
    """Distinct figures in observation text, in the order they appear."""
    out: list[float] = []
    seen: set[float] = set()
    for m in NUM.finditer(text):
        try:
            value = float(m.group(0).rstrip(".").replace(",", ""))
        except ValueError:
            continue
        if value not in seen:
            seen.add(value)
            out.append(value)
        if len(out) >= cap:
            break
    return out


def composable(target: float, pool: list[float]) -> str | None:
    """Is `target` a +,-,*,/ of two members of `pool`? Returns the expression.

    THIS IS THE SEARCH A COMPOSITION ENGINE WOULD RUN, and §4 is what it
    certifies when the target is arbitrary. It is here to be falsified, not
    used.
    """
    for a, b in itertools.combinations(pool, 2):
        for expr, value in (
            (f"{a:g} - {b:g}", a - b),
            (f"{b:g} - {a:g}", b - a),
            (f"{a:g} + {b:g}", a + b),
            (f"{a:g} * {b:g}", a * b),
            (f"{a:g} / {b:g}", (a / b) if b else None),
            (f"{b:g} / {a:g}", (b / a) if a else None),
        ):
            if value is not None and abs(value - target) <= max(1e-9, abs(target) * 1e-9):
                return expr
    return None


def gold_answers() -> dict[str, str]:
    out: dict[str, str] = {}
    for name in ("scorable.jsonl", "dev.jsonl"):
        path = BACKEND / "_dab" / name
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            answer = str(row.get("answer") or "").strip()
            if answer:
                out[str(row["task_id"])] = answer
    return out


def recorded_runs():
    """(source, name, observation text, gold or '') for every recorded run.

    Three carriers, because no single one holds the corpus: the benchmark
    artifacts keep full step observations, the workspaces keep the durable
    evidence ledger, and the store keeps step payloads for the newest runs.
    """
    gold = gold_answers()
    # BOTH artifact directories. `scripts/blade/` holds five more and a census
    # that missed them would be a census of one benchmark calling itself the
    # corpus.
    artifacts = sorted(BENCH.glob("*_run.json")) + sorted((BACKEND / "scripts" / "blade").glob("*_run.json"))
    for path in artifacts:
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(run, dict) or "steps" not in run:
            continue
        stem = path.stem[:-4]
        text = "\n".join(str(s.get("observation") or "") for s in (run.get("steps") or []))
        task = re.match(r"dabstep_(\d+)$", stem)
        fixture = BENCH / "fixtures-harder" / stem.replace("field_", "") / "GOLD.json"
        if task and task.group(1) in gold:
            answer = gold[task.group(1)]
        elif fixture.exists():
            answer = str(json.loads(fixture.read_text(encoding="utf-8")).get("answer") or "")
        else:
            answer = ""
        yield "artifact", stem, text, answer, run
    for ledger in sorted(WORKSPACE.glob("*/evidence.labrynn")):
        try:
            body = json.loads(ledger.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        items = ((body.get("body") or {}).get("items") or [])
        text = "\n".join(str(i.get("content") or "") for i in items)
        task = TASK_IN_NAME.search(ledger.parent.name)
        yield ("workspace", ledger.parent.name, text,
               gold.get(task.group(1), "") if task else "", None)
    if STORE.exists():
        con = sqlite3.connect(f"file:{STORE.as_posix()}?mode=ro", uri=True)
        for i, (payload,) in enumerate(con.execute("select payload from steps")):
            yield "store-step", f"step-{i}", payload, "", None


def q1_prize(runs) -> None:
    print("=" * 78)
    print("1  THE PRIZE -- runs that abstained while holding the inputs")
    print("=" * 78)
    stops = collections.Counter()
    verdicts = collections.Counter()
    real: list[tuple[str, str, str]] = []
    for source, name, text, answer, run in runs:
        if run is not None:
            stops[run.get("stopped")] += 1
        if not answer:
            continue
        if answer.strip().lower() in text.lower():
            verdicts["gold present verbatim"] += 1
            continue
        m = NUM.fullmatch(answer.strip()) or NUM.search(answer)
        if not m:
            verdicts["gold is not a number"] += 1
            continue
        target = float(m.group(0).replace(",", "").rstrip("."))
        pool = numbers_in(text)
        expr = composable(target, pool)
        if expr:
            verdicts["gold absent, COMPOSABLE"] += 1
            real.append((f"{source}/{name}", f"{expr}  (|pool|={len(pool)})", answer[:34]))
        else:
            verdicts["gold absent, not composable"] += 1
    print("stop reasons over the benchmark artifacts:", dict(stops))
    print("runs with observations AND a gold:", sum(verdicts.values()))
    for k, v in verdicts.most_common():
        print(f"   {v:4d}  {k}")
    print("\n   every COMPOSABLE hit, so §4 can be applied to it by eye:")
    for where, expr, answer in real:
        print(f"     {where:40s} gold={answer!r:38s} {expr}")


def q2_q3_shapes(runs) -> None:
    print()
    print("=" * 78)
    print("2+3  THE SHAPES, and whether the rule is STATED")
    print("=" * 78)
    hits = collections.Counter()
    where = collections.defaultdict(list)
    total = collections.Counter()
    for source, name, text, _answer, _run in runs:
        total[source] += 1
        total["ALL"] += 1
        for label, pattern in SHAPES.items():
            m = pattern.search(text)
            if not m:
                continue
            hits[label] += 1
            if len(where[label]) < 6:
                where[label].append((source, name,
                                     text[max(0, m.start() - 70):m.end() + 70].replace("\n", " ")))
    print("recorded units scanned:", dict(total))
    for label in SHAPES:
        print(f"   {hits[label]:4d} / {total['ALL']}   {label}")
    for label, rows in where.items():
        print(f"\n   --- {label}")
        for source, name, snippet in rows:
            print(f"       [{source}/{name}] ...{snippet[:170]}...")


def q4_null(runs) -> None:
    print()
    print("=" * 78)
    print("4  THE NULL -- what the same search certifies when it CANNOT be right")
    print("=" * 78)
    rng = random.Random(20260920)
    buckets: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    sizes: list[int] = []
    for _source, _name, text, _answer, _run in runs:
        pool = numbers_in(text)
        if not pool:
            continue
        sizes.append(len(pool))
        bucket = ("0-25" if len(pool) <= 25 else "26-100" if len(pool) <= 100
                  else "101-300" if len(pool) <= 300 else "301+")
        hits = sum(composable(float(rng.randint(1, 1000)), pool) is not None for _ in range(20))
        buckets[bucket][0] += hits
        buckets[bucket][1] += 20
    print("distinct figures per recorded run: "
          f"median {statistics.median(sizes):.0f}  mean {statistics.mean(sizes):.0f}  max {max(sizes)}")
    print("an ARBITRARY integer in 1..1000 is 'composable from two held numbers':")
    for bucket in ("0-25", "26-100", "101-300", "301+"):
        hit, n = buckets[bucket]
        if n:
            print(f"   |pool| {bucket:8s}  {hit:5d}/{n:<5d} = {hit / n:.0%}")
    print("\n   antihallucination._DERIVATION_POOL is 12, i.e. the |pool| 0-25 row.")


def q5_two_domains() -> None:
    """GATE 2 for the finding: the curve is arithmetic, not one corpus.

    Two domains sharing no noun, no magnitude and no decimal grain. Same
    operation, same conclusion, different speed -- which is the point: the
    grain decides how fast a pool becomes unfalsifiable, never whether it does.
    """
    print()
    print("=" * 78)
    print("4b  THE SAME NULL IN TWO DOMAINS SHARING NO VOCABULARY")
    print("=" * 78)
    domains = (
        ("turbary cutting register  (bank, turves_lifted, spade_width_cm)",
         lambda r: float(r.randint(3, 900))),
        ("signal-box block register (box, bell_code, section_minutes)",
         lambda r: round(r.uniform(0.75, 640.0), 2)),
    )
    rng = random.Random(20260920)
    for label, draw in domains:
        print(f"   --- {label}")
        for n in (12, 25, 50, 100, 200, 400):
            hits = 0
            trials = 60
            for _ in range(trials):
                pool = list(dict.fromkeys(draw(rng) for _ in range(n)))
                target = draw(rng)
                while target in pool:
                    target = draw(rng)
                hits += composable(target, pool) is not None
            print(f"       |pool|={n:4d}   an ARBITRARY figure composes {hits}/{trials} = {hits / trials:.0%}")


def q6_the_one_real_case() -> None:
    """Could anything, from the run's OWN RECORD, pick the live operand?

    The only genuine composition in the corpus has TWO candidate deltas bound
    to the same identifier. If the record cannot separate them, an engine that
    composes is a coin flip with a certificate -- which is the whole decision.
    """
    print()
    print("=" * 78)
    print("5  THE ONE REAL CASE -- can the record pick the live operand?")
    print("=" * 78)
    path = BENCH / "field_t4h_run.json"
    if not path.exists():
        print("   (artifact absent)")
        return
    run = json.loads(path.read_text(encoding="utf-8"))
    text = "\n".join(str(s.get("observation") or "") for s in run["steps"])
    delta = re.compile(r"([^\n]{0,150}?adjustment[^\n]{0,60}?\*\*([+-]?[\d,]+)\s*units\*\*)", re.I)
    for whole, figure in delta.findall(text):
        print(f"   candidate operand {figure:>8s}   <- {whole.strip()[:120]}")
    status = re.compile(r"\b(WITHDRAWN|IN FORCE|SUPERSED\w+|RESCINDED|Status:)\b", re.I)
    print("   status words anywhere in the run's observations:", status.findall(text) or "NONE")
    print("   files whose CONTENT the run read:",
          [s["args"].get("path") for s in run["steps"] if s["tool"] in ("read_document", "read_file")])


def main() -> int:
    runs = list(recorded_runs())
    q1_prize(runs)
    q2_q3_shapes(runs)
    q4_null(runs)
    q5_two_domains()
    q6_the_one_real_case()
    print()
    print("The verdict these produced on 2026-09-20 is ledgers/BUILD_COMPOSE.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
