"""CLAIM 1 -- every form the brief names, driven through the LIVE chat route.

One FRESH project per phrasing, so nothing here can be explained by blocks
accumulating across turns (that is `f04_accumulate.py`'s question). What this
records, per phrasing, is the whole chain a user's requested form travels:

    what they typed
      -> visualization.resolve_form()            the vocabulary's answer
      -> _direct_chart_step()['form']            what the route says it drew
      -> artifacts[0]['form']                    what the CLIENT is handed
      -> BarChart.tsx has a branch for it?       what is actually drawn
      -> formRequested present?                  whether the loss is disclosed

A form is COLLAPSED when the client is handed a form other than the one the
turn named and nothing in the reply or the payload says so.

    python scripts/benchmarks/field04/f04_forms.py
"""
from __future__ import annotations

import json
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
sys.path.insert(0, ".")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import fixtures as F  # noqa: E402

# The forms the brief names, as sentences a user would type. `pie` is added
# because it is the single most common chart ask in any product and the brief's
# list happens not to contain it.
PHRASINGS = [
    ("line", "line chart of {m} by {a}"),
    ("bar", "bar chart of {m} by {a}"),
    ("area", "area chart of {m} by {a}"),
    ("scatter", "scatter plot of {m} against {d}"),
    ("bubble", "bubble chart of {m} by {a}"),
    ("histogram", "histogram of {m}"),
    ("box", "box plot of {m} by {a}"),
    ("heatmap", "heat map of {m} by {a} and {b}"),
    ("map", "map of {m} by {a}"),
    ("choropleth", "choropleth map of {m} by {a}"),
    ("network", "network graph of {a} and {b}"),
    ("timeline", "timeline chart of {m} by {a}"),
    ("pie", "pie chart of {m} by {a}"),
]

# What `components/workspace/BarChart.tsx` has a branch for, read from the file
# rather than asserted here.
def renderer_forms(repo: pathlib.Path) -> set[str]:
    src = (repo / "frontend" / "components" / "workspace" / "BarChart.tsx").read_text(
        encoding="utf-8", errors="replace"
    )
    return set(re.findall(r"data\.form === '([a-z\-]+)'", src)) | {"grouped-bar"}


def main() -> None:
    from app.engines import visualization
    from app.engines.llm_factory import describe_active_model

    repo = pathlib.Path(__file__).resolve().parents[4]
    drawable = renderer_forms(repo)
    cl = F.client()
    rows = []
    for dname, domain in F.DOMAINS.items():
        for want, template in PHRASINGS:
            text = template.format(
                m=domain["measure"], a=domain["axis"],
                b=domain["second_axis"], d=domain["distractor"],
            )
            pid = F.stage(domain)
            t0 = time.time()
            code, body = F.say(cl, pid, text)
            wall = round(time.time() - t0, 1)
            cs = F.charts(body)
            resolved, how = visualization.resolve_form(text, "")
            rows.append({
                "domain": dname,
                "asked": want,
                "text": text,
                "project": pid,
                "status": code,
                "wall": wall,
                "ENGINE_RESOLVED": resolved,
                "how": how,
                "REPLY": (body.get("reply") or "")[:240],
                "n_artifacts": len(body.get("artifacts") or []),
                "artifact_kinds": [a.get("kind") for a in (body.get("artifacts") or [])],
                "CLIENT_FORM": (cs[0].get("form") if cs else None),
                "formRequested": (cs[0].get("formRequested") if cs else None),
                "chart_title": (cs[0].get("title") if cs else None),
                "RENDERABLE": bool(cs) and cs[0].get("form") in drawable,
                "deterministic": (body.get("understanding") or {}).get("method") == "deterministic",
            })
            print(f"  {dname:<12} {want:<11} -> engine={resolved:<12} "
                  f"client={rows[-1]['CLIENT_FORM']} "
                  f"req={rows[-1]['formRequested']} {wall}s")

    out = pathlib.Path(__file__).with_name("f04_forms.json")
    out.write_text(json.dumps({
        "model": describe_active_model(),
        "renderer_branches": sorted(drawable),
        "KNOWN_FORMS": sorted(visualization.KNOWN_FORMS),
        "rows": rows,
    }, indent=2, default=str), encoding="utf-8")
    print(f"\nwrote {out}")


if __name__ == "__main__":
    main()
