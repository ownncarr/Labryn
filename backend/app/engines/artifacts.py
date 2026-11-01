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


#: A chart is bounded the same way a table is, and for the same reason: past
#: this many the figure stops being readable inside a transcript.
MAX_GROUPS = 12
MAX_SERIES = 6
MAX_POINTS = 200


def _humanise(name: Any) -> str:
    """`support_tickets` -> `support tickets`. The column's own name, spaced."""
    return str(name or "").replace("_", " ").strip()


def _scatter_chart(blocks: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    points = []
    x_label = y_label = ""
    form = ""
    for b in blocks:
        row_form = str(b.get("chart_form") or b.get("form") or "")
        if row_form not in {"scatter", "bubble"}:
            continue
        x = _num(b.get("x"))
        y = _num(b.get("y"))
        if x is None or y is None:
            continue
        form = form or row_form
        x_label = x_label or str(b.get("x_label") or "x")
        y_label = y_label or str(b.get("y_label") or "y")
        points.append({
            "x": x,
            "y": y,
            "label": str(b.get("label") or ""),
            "value": _num(b.get("value")),
        })
    if not points:
        return None
    return {
        "kind": "chart",
        "form": form or "scatter",
        "title": f"{_humanise(y_label)} by {_humanise(x_label)}",
        "xLabel": _humanise(x_label),
        "yLabel": _humanise(y_label),
        "points": points[:MAX_POINTS],
    }


def _geo_map(blocks: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    points = []
    subject = ""
    for b in blocks:
        if str(b.get("chart_form") or b.get("form") or "") != "geo-map":
            continue
        lat = _num(b.get("latitude"))
        lon = _num(b.get("longitude"))
        if lat is None or lon is None:
            continue
        subject = subject or str(b.get("of") or "locations")
        point = {
            "lat": lat,
            "lon": lon,
            "label": str(b.get("label") or ""),
            "value": _num(b.get("value")),
        }
        points.append(point)
    if not points:
        return None
    return {
        "kind": "chart",
        "form": "geo-map",
        "title": f"{_humanise(subject) or 'Locations'} map",
        "points": points[:MAX_POINTS],
    }


def _grouped_bar_chart(blocks: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """A grouped bar chart, pivoted from ONE MEASURED ROW PER BAR.

    The renderer (`components/workspace/BarChart.tsx`) is a pure function of
    its data and carries no sample values, so the only open question is who
    authors the numbers. It cannot be the model: a model that can author a
    chart can fabricate the bars, and a fabricated chart on a research tool is
    indistinguishable from a measured one.

    So a script does not print a chart. It prints the MEASUREMENTS, one block
    per bar:

        {"measure": "rate", "of": "churn", "by": "support_tickets",
         "group": "0", "series_by": "tenure_band", "series": "under 12 months",
         "value": 17.2, "unit": "%", "n": 2348}

    and the harness pivots them. A SPLIT NAMES ITS COLUMN, the way `by` names
    the x axis: `series_by` is the column whose levels the series are, `series`
    one of its levels, and `within_by`/`within` one filter over the whole
    figure. That pairing is not for this reader -- it draws the same chart
    either way -- it is what lets
    `verification_engine.cross_check_grouped_aggregate` redo the split on the
    source file. A split named only by a caption cannot be re-derived, earns no
    grounding, and so never reaches this reader at all.

    Three consequences worth stating. A bar cannot exist without a row that
    measured it. A (group, series) pair nobody
    measured is `None`, which the renderer draws as ABSENT rather than as a
    zero-height bar -- a zero-height bar reads as a real measurement of
    nothing. And the title, the axes and the ordering are derived here from
    field names the script already had to supply, so the only string it
    authors is a caption carrying no number.

    `projected: true` on a row marks a bucket still filling, the one case where
    a bar is arithmetic rather than a finished reading. It colours the whole
    series `--projected`, because a half-measured series is not a measured one.
    """
    rows: list[dict[str, Any]] = []
    for b in blocks:
        by = str(b.get("by") or "").strip()
        group = b.get("group")
        value = _num(b.get("value"))
        # All three are load-bearing: without `by` there is no x axis, without
        # `group` the bar has nowhere to stand, and without a finite value
        # there is no bar. A row missing any of them is not a measurement.
        if not by or group is None or str(group).strip() == "" or value is None:
            continue
        rows.append({
            "by": by,
            "group": str(group).strip(),
            "series": str(b.get("series") or "").strip(),
            "value": value,
            "projected": bool(b.get("projected")),
            "of": str(b.get("of") or "").strip(),
            "measure": str(b.get("measure") or "").strip(),
            "within": str(b.get("within") or "").strip(),
            "unit": str(b.get("unit") or "").strip(),
            "xLabel": str(b.get("x_label") or "").strip(),
            "yLabel": str(b.get("y_label") or b.get("series_by") or "").strip(),
            "form": str(b.get("chart_form") or b.get("form") or "").strip(),
        })
    if not rows:
        return None

    # One chart per x axis. Two axes in one run are two figures, and merging
    # them would put unrelated groups on one scale.
    by = rows[0]["by"]
    rows = [r for r in rows if r["by"] == by]

    # First-seen order throughout, never sorted: a script that loops its
    # buckets in order has already stated the order, and re-sorting
    # "0, 1, 2, 3, 4 or more" alphabetically would put "4 or more" second.
    series_labels: list[str] = []
    group_labels: list[str] = []
    for r in rows:
        if r["series"] not in series_labels:
            series_labels.append(r["series"])
        if r["group"] not in group_labels:
            group_labels.append(r["group"])
    series_labels = series_labels[:MAX_SERIES]
    group_labels = group_labels[:MAX_GROUPS]

    cells: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        if r["series"] in series_labels and r["group"] in group_labels:
            # Last row for a cell wins. A script that measures the same bar
            # twice has recomputed it, and the later reading is the one it
            # meant.
            cells[(r["group"], r["series"])] = r

    if not cells:
        return None

    projected_series = {s for (_g, s), r in cells.items() if r["projected"]}
    series = [
        {
            "label": _humanise(s) or _humanise(rows[0]["of"]) or "measured",
            "colour": "projected" if s in projected_series else "measured",
            # Series of the SAME provenance are told apart by luminance, not by
            # borrowing another provenance's hue. Three measured rates drawn in
            # green, grey and amber would say two of them were not measured,
            # which is the one thing this palette exists to prevent.
            "shade": i,
        }
        for i, s in enumerate(series_labels)
    ]
    groups = [
        {
            "label": g,
            "values": [
                cells[(g, s)]["value"] if (g, s) in cells else None
                for s in series_labels
            ],
        }
        for g in group_labels
    ]

    first = rows[0]
    subject = _humanise(first["of"])
    measure = _humanise(first["measure"])
    head = f"{subject} {measure}".strip() or _humanise(by)
    title = f"{head[:1].upper()}{head[1:]} by {_humanise(by)}"
    if first["within"]:
        title = f"{title}, within {_humanise(first['within'])}"

    if first["form"] == "heatmap":
        return {
            "kind": "chart",
            "form": "heatmap",
            "title": title,
            "xLabel": first["xLabel"] or _humanise(by),
            "yLabel": first["yLabel"] or "series",
            "ySuffix": first["unit"] or None,
            "xLabels": group_labels,
            "yLabels": series_labels,
            "cells": [
                {
                    "x": g,
                    "y": s,
                    "value": cells[(g, s)]["value"],
                }
                for g in group_labels
                for s in series_labels
                if (g, s) in cells
            ],
        }

    # THE DOWNGRADE IS DISCLOSED, NOT SILENT. This read `"line" if form ==
    # "line" else "grouped-bar"`, so a block declaring a form nothing can draw
    # came back as a bar chart with a confident title and no note. Measured at
    # the commit that changed it: `network`, `timeline` and `totally-made-up`
    # all rendered as `grouped-bar`. It still renders as bars — refusing to
    # draw a measured table helps nobody — but `formRequested` now says what
    # was asked for, and it is ABSENT on every path where nothing was lost,
    # including the empty form an ordinary measurement block carries.
    # Imported here, like `store` in `from_steps`, because this module's
    # module-scope import surface is stdlib-only on purpose and
    # `test_the_model_is_never_the_source` reads it.
    from app.engines import visualization

    form, downgraded_from = visualization.render_form(
        first["form"], {"line", "area", "grouped-bar", "pie", "donut"}
    )
    chart = {
        "kind": "chart",
        "form": form,
        "title": title,
        "xLabel": first["xLabel"] or _humanise(by),
        "yLabel": None,
        "ySuffix": first["unit"] or None,
        "series": series,
        "groups": groups,
    }
    if downgraded_from:
        chart["formRequested"] = downgraded_from
    return chart


def _is_coefficient_row(b: dict[str, Any]) -> bool:
    """A per-feature coefficient: it belongs to a TABLE, never to a figure."""
    return bool(
        str(b.get("test") or "").strip().lower() in _COEFFICIENT_TESTS
        and str(b.get("target") or "").strip()
        and b.get("coefficient") is not None
    )


def _figure_identity(b: dict[str, Any]) -> Optional[tuple[str, ...]]:
    """WHICH FIGURE this block belongs to, from the fields it already carries.

    A coefficient row has always had one: `(test, target)` is what makes
    several per-feature blocks ONE model's table, however many steps they were
    filed across. A chart block never had one, and that is the whole defect
    below. It does have the parts of one — the form drawn, the axis measured
    over, the quantity, the split, the filter and the unit are exactly what
    distinguishes two figures a reader would never confuse.

    `None` for a block that is not a figure's row at all.
    """
    form = str(b.get("chart_form") or b.get("form") or "")
    # `within` is on all three branches: a figure measured over SOME rows is
    # not the figure measured over every row, whatever it is drawn as.
    within = str(b.get("within") or "")
    if form == "geo-map":
        return ("geo-map", str(b.get("of") or ""), within)
    if form in {"scatter", "bubble"}:
        return (form, str(b.get("x_label") or ""),
                str(b.get("y_label") or ""), within)
    by = str(b.get("by") or "").strip()
    if not by or b.get("group") is None or str(b.get("group")).strip() == "":
        return None
    return (
        form,
        by,
        str(b.get("of") or ""),
        str(b.get("measure") or ""),
        # The SPLIT names its column, which is what tells a grid from a bar
        # chart over the same axis: `series_by` present is a second dimension,
        # absent is one.
        str(b.get("y_label") or b.get("series_by") or ""),
        within,
        str(b.get("unit") or ""),
    )


def _newest_figure(
    per_step: list[tuple[Optional[str], list[dict[str, Any]]]]
) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """ONE figure: the newest one these steps measure.

    RECENCY CHOOSES WHICH FIGURE, IDENTITY CHOOSES WHICH BLOCKS DRAW IT. The
    two halves are separate because the two defects are: a figure was anchored
    on the OLDEST step a project ever filed, and it was drawn from blocks that
    belonged to something else. Neither half alone is enough — a run that fits
    one bar per step is one figure filed across many steps, so the blocks are
    gathered by identity and not by step; and a step that prints two figures
    has always drawn the first one it printed, which is unchanged.

    THE DEFECT THIS EXISTS FOR IS A DATA POINT NOBODY MEASURED. This read

        _geo_map(blocks) or _scatter_chart(blocks) or _grouped_bar_chart(blocks)

    over the blocks of every step a project had EVER filed, with nothing
    separating one measurement from another, and `_grouped_bar_chart` pivots
    what it is given into one grid. Measured on two fresh domains,
    deterministic, both identical: a heat-map turn followed by a bar-chart turn
    returned a heatmap whose grid had grown from 6 cells to 9, with an
    unlabelled fourth row —

        {"x": "<a level of the x axis>", "y": "", "value": 11.05}

    — carrying the BAR's group means, which are averages OVER the grid's own
    three rows, drawn in the same colour scale and filed under
    `groundingKind: "result_block"`. A reader saw a fourth category of a column
    that has three. Swap the two turns and the same pooling is SILENT: the
    older bar anchors the figure and the grid's three real rows arrive as three
    extra series on it, with no blank label anywhere to notice. Two scatter
    turns over different column pairs pooled into one cloud under the first
    turn's axis labels.

    So a figure is the blocks that share a `_figure_identity`, and the newest
    identity is the one drawn. NEWEST, not a form precedence: `geo-map or
    scatter or grouped-bar` over the pool made the answer depend on which forms
    a project had EVER drawn rather than on which measurement is current, so a
    project that had once drawn a scatter could never show a bar again — `n`
    was 1 on 32 of 32 snapshots and it was always the same 1. The or-chain
    survives INSIDE one identity, where it is a spelling of the form and not a
    precedence.

    ONE, not a list, and that is deliberate: the panel assigns what it is
    handed, so handing it every chart a conversation ever drew is the other
    failure. The corpus case `ten_charts` asserts `n == 1` across ten figures.

    WHAT IT CANNOT SEPARATE, AND THE RULE THAT FOLLOWS. An identity is only as
    good as what the blocks record. A re-measurement over FEWER ROWS was
    invisible here until the chat route started writing `within_by`/`within` —
    caught by the replay harness, not by this reasoning: "bar chart of X by Y"
    then "only the <value> ones" drew three bars of which one was filtered and
    two were the older reading. So: any row selection a measurement applies
    must be recorded ON THE BLOCK, or two different measurements arrive here
    identical and this cannot tell them apart.

    And the ordering is whatever `store.project_steps` hands over —
    `seq`-ordered, and `seq` restarts at 0 per run, so a project mixing chat
    charts with a later investigation run can anchor on the older of two
    figures. That is an ordering fault in the store, named here rather than
    worked around with a second opinion about time.
    """
    flat = [(_figure_identity(b), b) for _step_id, one in per_step for b in one]
    tried: list[tuple[str, ...]] = []
    for step_id, one in reversed(per_step):
        for b in one:
            ident = _figure_identity(b)
            if ident is None or ident in tried:
                continue
            tried.append(ident)
            rows = [x for i, x in flat if i == ident]
            chart = _geo_map(rows) or _scatter_chart(rows) or _grouped_bar_chart(rows)
            if chart:
                return chart, step_id
    return None, None


def from_steps(steps: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every renderable artefact a run's steps genuinely support.

    Returns [] when nothing was measured, and that is the common case. The
    caller must render nothing rather than an empty shape.
    """
    # ONLY ADMISSIBLE STEPS. This used to read every step's stdout, and the
    # docstring above — and the `artifacts` field's own docstring in
    # `api/projects.py` — asserted an invariant the code did not enforce: when
    # `_ground_sandbox_result` REFUSES a figure it returns no grounding kind and
    # leaves the `<<<LABRYNN_RESULT>>>` block sitting in the step's stdout, so a
    # refused measurement arrived in the user's chat reply as a table stamped
    # `"measured": true`. The ledger and the evidence gate already denied that
    # step; this reader is the one the user actually sees, and it did not.
    #
    # `store.admissible_steps` is the single predicate all three share. Imported
    # inside the function to keep this module's import surface stdlib-only at
    # module scope, which `test_the_model_is_never_the_source` reads.
    from app import store

    # KEPT PER STEP AS WELL AS FLAT. The tables read the flat list, because a
    # table's identity is in the blocks themselves — `(test, target)` says
    # which fit a coefficient row belongs to, so one model fitted one term per
    # step is still one table. The figure needs to know which step is the
    # NEWEST, which a flattened list cannot say.
    per_step: list[tuple[Optional[str], list[dict[str, Any]]]] = []
    for step in store.admissible_steps(steps):
        found = _blocks_in(step.get("stdout"))
        if found:
            step_id = step.get("id") if isinstance(step.get("id"), str) else None
            per_step.append((step_id, found))
    blocks: list[dict[str, Any]] = [b for _step_id, one in per_step for b in one]
    if not blocks:
        return []

    artifacts: list[dict[str, Any]] = []

    # Group coefficient blocks by (test, target): several features fitted
    # against one target are ONE model, and splitting them into a table each
    # would present one fit as several.
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    leftovers: list[dict[str, Any]] = []
    for b in blocks:
        if _is_coefficient_row(b):
            key = (str(b.get("test")).strip().lower(), str(b.get("target")).strip())
            grouped.setdefault(key, []).append(b)
        else:
            leftovers.append(b)

    for (test, target), group in grouped.items():
        table = _coefficient_table(group, target=target, test=test)
        if table:
            table_step_id = next((step_id for step_id, one in reversed(per_step)
                                  if any(_is_coefficient_row(block)
                                         and str(block.get("test")).strip().lower() == test
                                         and str(block.get("target")).strip() == target
                                         for block in one)), None)
            if table_step_id:
                table["sourceStepId"] = table_step_id
            artifacts.append(table)

    chart, chart_step_id = _newest_figure(
        [(step_id, [b for b in one if not _is_coefficient_row(b)])
         for step_id, one in per_step]
    )
    if chart:
        if chart_step_id:
            # The chat route stores the agent reply with this same `stepId`.
            # Without the id on the artifact, a reload can only attach the figure
            # to "the latest answer", which is exactly how a chart disappears
            # from the turn that delivered it and reappears under later prose.
            chart["sourceStepId"] = chart_step_id
        artifacts.append(chart)
        # A block that became a bar is not also an association row: `by`/`group`
        # is the chart's shape, and it would otherwise be counted twice -- once
        # as a bar and once as a nameless statistic.
        leftovers = [
            b for b in leftovers
            if not (
                (b.get("by") and b.get("group") is not None)
                or str(b.get("chart_form") or b.get("form") or "") in {"scatter", "bubble", "geo-map"}
            )
        ]

    other = _association_table(leftovers)
    if other:
        table_step_id = next((step_id for step_id, one in reversed(per_step)
                              if any(block in leftovers for block in one)), None)
        if table_step_id:
            other["sourceStepId"] = table_step_id
        artifacts.append(other)
    return artifacts


def for_transcript(steps: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return chart turns separately so each persisted reply keeps its figure."""
    recorded = list(steps or [])
    current = from_steps(recorded)
    charts: list[dict[str, Any]] = []
    chart_steps: set[str] = set()
    for step in recorded:
        if not isinstance(step, dict):
            continue
        action = step.get("agentAction")
        if not isinstance(action, dict) or action.get("tool") != "chart_dataset":
            continue
        step_id = step.get("id")
        if not isinstance(step_id, str) or not step_id:
            continue
        for item in from_steps([step]):
            if item.get("kind") == "chart":
                item["sourceStepId"] = step_id
                charts.append(item)
                chart_steps.add(step_id)
    return [item for item in current
            if not (item.get("kind") == "chart"
                    and item.get("sourceStepId") in chart_steps)] + charts
