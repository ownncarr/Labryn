"""Renderable tables and charts, derived from MEASURED output.

Why the harness builds these and the model does not
--------------------------------------------------
The obvious way to put a results table in a chat reply is to let the model
write one. It is also the one thing this product must never do: a model that
writes a regression table can write any regression table, and a fabricated one
is indistinguishable on screen from a real one. Everything else in the harness
exists to stop exactly that.

So an artefact here is DERIVED from a step's own output. The source is the
``<<<LABRYNN_RESULT>>>`` block a sandbox script prints, which is already the
cross-checked channel: `agent_loop._ground_sandbox_result` re-derives that
block from the raw file in a channel that never saw the claim, and it grounds
only if the two agree. So a number reaching a table here has been measured
twice by construction, and the model's prose is never consulted.

The consequence worth stating: if a run produced no measurement, there is no
table. Not an empty table, not a placeholder — nothing. A research tool that
renders a table shape whenever asked has taught its user that the shape means
nothing.

Measured versus projected
-------------------------
`measured` is on the artefact, not implied by its existence, because the
alternative genuinely occurs: a cost extrapolated from a pilot is arithmetic,
not measurement, and the renderer colours the two differently. An artefact
that cannot say which it is would make that distinction unrenderable.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Iterable, Optional

logger = logging.getLogger("labrynn.artifacts")

#: The block a sandbox script prints. Same marker `antihallucination` and
#: `agent_loop` key on — one spelling of it, imported nowhere twice.
_RESULT_BLOCK = re.compile(r"<<<LABRYNN_RESULT>>>\s*(\{.*?\})", re.S)

#: Tests whose block carries a per-feature coefficient, so several of them
#: over one target are the ROWS of one model's table.
_COEFFICIENT_TESTS = frozenset({"logit", "ols", "logistic", "linear", "glm"})

#: How many rows a table may carry into a reply. A 400-term table is not a
#: table, it is a file — and it would push the transcript off the screen.
MAX_ROWS = 40


def _blocks_in(text: Any) -> list[dict[str, Any]]:
    """Every result block in one step's stdout, parsed."""
    out: list[dict[str, Any]] = []
    for raw in _RESULT_BLOCK.findall(str(text or "")):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            # A malformed block is NOT silently skipped into oblivion: it means
            # a script printed something that looks like a measurement and is
            # not one, which is worth a log line.
            logger.info("unparseable result block ignored")
            continue
        if isinstance(parsed, dict):
            out.append(parsed)
    return out


def _num(value: Any) -> Optional[float]:
    """A finite float, or None. NaN and inf are not measurements."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _coefficient_table(
    blocks: list[dict[str, Any]], *, target: str, test: str
) -> Optional[dict[str, Any]]:
    """One model's coefficient table, from its per-feature blocks."""
    rows: list[dict[str, Any]] = []
    ns: list[int] = []
    for b in blocks:
        coef = _num(b.get("coefficient"))
        if coef is None:
            continue
        feature = str(b.get("feature") or "").strip()
        if not feature:
            continue
        n = _num(b.get("n"))
        if n is not None:
            ns.append(int(n))
        rows.append({
            "term": feature,
            "coefficient": coef,
            "stdError": _num(b.get("std_err")),
            "pValue": _num(b.get("p_value")),
            "oddsRatio": _num(b.get("odds_ratio")),
            "statistic": _num(b.get("z_stat")),
        })
    if not rows:
        return None
    rows = rows[:MAX_ROWS]

    # The bar column is scaled to the LARGEST ABSOLUTE COEFFICIENT in this
    # table, and the scale is published. A bar scaled to something the reader
    # cannot see is a magnitude they cannot check, and coefficients on
    # different features are only comparable within one fit anyway.
    widest = max(abs(r["coefficient"]) for r in rows) or 1.0

    footer = [{"label": "n", "value": f"{max(ns):,}"}] if ns else []
    footer.append({"label": "terms", "value": str(len(rows))})
    return {
        "kind": "table",
        "title": f"{test} — {target} ~ {' + '.join(r['term'] for r in rows)}",
        "measured": True,
        "columns": [
            {"key": "term", "label": "Term", "align": "left", "kind": "text"},
            {"key": "coefficient", "label": "Coef", "align": "right", "kind": "number"},
            {"key": "stdError", "label": "Std. error", "align": "right", "kind": "number"},
            {"key": "pValue", "label": "p", "align": "right", "kind": "number"},
            {"key": "coefficient", "label": "Effect", "align": "left", "kind": "effect"},
        ],
        "rows": rows,
        #: What the effect bars are relative to. Published so the renderer does
        #: not have to guess and the reader can tell what full width means.
        "effectScale": widest,
        "footer": footer,
    }


def _association_table(blocks: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """For tests that report a statistic per pair rather than a coefficient."""
    rows: list[dict[str, Any]] = []
    for b in blocks:
        stat = _num(b.get("statistic"))
        if stat is None:
            continue
        feature = str(b.get("feature") or "").strip()
        if not feature:
            continue
        rows.append({
            "term": feature,
            "statistic": stat,
            "pValue": _num(b.get("p_value")),
            "n": _num(b.get("n")),
            "test": str(b.get("test") or ""),
        })
    if not rows:
        return None
    rows = rows[:MAX_ROWS]
    widest = max(abs(r["statistic"]) for r in rows) or 1.0
    return {
        "kind": "table",
        "title": "Measured associations",
        "measured": True,
        "columns": [
            {"key": "term", "label": "Feature", "align": "left", "kind": "text"},
            {"key": "test", "label": "Test", "align": "left", "kind": "text"},
            {"key": "statistic", "label": "Statistic", "align": "right", "kind": "number"},
            {"key": "pValue", "label": "p", "align": "right", "kind": "number"},
            {"key": "statistic", "label": "Effect", "align": "left", "kind": "effect"},
        ],
        "rows": rows,
        "effectScale": widest,
        "footer": [{"label": "tests", "value": str(len(rows))}],
    }


def from_steps(steps: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every renderable artefact a run's steps genuinely support.

    Returns [] when nothing was measured, and that is the common case. The
    caller must render nothing rather than an empty shape.
    """
    blocks: list[dict[str, Any]] = []
    for step in steps or []:
        if not isinstance(step, dict):
            continue
        blocks.extend(_blocks_in(step.get("stdout")))
    if not blocks:
        return []

    artifacts: list[dict[str, Any]] = []

    # Group coefficient blocks by (test, target): several features fitted
    # against one target are ONE model, and splitting them into a table each
    # would present one fit as several.
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    leftovers: list[dict[str, Any]] = []
    for b in blocks:
        test = str(b.get("test") or "").strip().lower()
        target = str(b.get("target") or "").strip()
        if test in _COEFFICIENT_TESTS and target and b.get("coefficient") is not None:
            grouped.setdefault((test, target), []).append(b)
        else:
            leftovers.append(b)

    for (test, target), group in grouped.items():
        table = _coefficient_table(group, target=target, test=test)
        if table:
            artifacts.append(table)

    other = _association_table(leftovers)
    if other:
        artifacts.append(other)
    return artifacts
