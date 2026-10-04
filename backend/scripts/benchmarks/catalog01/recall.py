"""Verified-candidate recall: model recall alone vs the registries.

Not a unit test. It spends real requests against public registries and, with
--model, real model calls, so it is a script a person runs and reads.

The requests are the ten in `ledgers/BUILD_CATALOG.md`, committed before a
registry was probed, plus the two the defect was measured on -- reported
separately because those are the ones the fix was designed around.

RECALL IS COUNTED AT TWO BARS, because only one of them is the product's:
  probe   the link resolves and the server says it is a data file
  parse   the bytes were downloaded and `verify` turned them into rows
"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from app.engines import acquire  # noqa: E402

FRESH = [
    "daily river discharge for gauged catchments in New Zealand",
    "municipal solid waste tonnage by city in Canada",
    "road traffic collision casualties by local authority in Great Britain",
    "global tree cover loss by country and year",
    "hospital bed occupancy rates by region in Australia",
    "annual commercial fish landings by species and port in the United States",
    "monthly rainfall station records for India since 1950",
    "electric vehicle charging station locations in the Netherlands",
    "antimicrobial resistance isolate counts by pathogen in Europe",
    "soil organic carbon measurements with depth for African sites",
]
DESIGNED_AROUND = [
    "county-level US cancer incidence rates by year",
    "annual CO2 emissions per capita by country 1990-2023",
]


def parse_check(url, project_id):
    """Download and `verify`. Returns (ok, detail). Deletes what it fetched."""
    path = None
    try:
        path, _prov = acquire.download(url, project_id)
        prof = acquire.verify(path)
        return True, f"{prof.get('rowCount')} rows x {len(prof.get('columns') or [])} cols"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


def arm_catalog(q, deep, project_id):
    cands, notes = acquire.catalog_candidates(q)
    rows, probe_ok = [], []
    for c in cands:
        p = acquire.probe(c.url)
        ok = not p.error
        rows.append({"url": c.url, "ok": ok, "err": p.error,
                     "registry": c.catalog.get("registry"),
                     "rank": c.catalog.get("rank"),
                     "licence": c.catalog.get("licence"), "why": c.why})
        if ok:
            probe_ok.append(c)
    parsed = None
    if deep and probe_ok:
        for c in probe_ok[:3]:
            good, detail = parse_check(c.url, project_id)
            if good:
                parsed = {"url": c.url, "detail": detail, "registry": c.catalog.get("registry")}
                break
            rows.append({"url": c.url, "ok": False, "err": "parse: " + detail,
                         "registry": c.catalog.get("registry")})
    return {"n": len(cands), "probed_ok": len(probe_ok), "rows": rows,
            "notes": notes, "parsed": parsed}


def arm_model(q, deep, project_id):
    cands = acquire.propose_candidates(q)
    rows, probe_ok = [], []
    for c in cands:
        p = acquire.probe(c.url)
        ok = not p.error
        rows.append({"url": c.url, "ok": ok, "err": p.error})
        if ok:
            probe_ok.append(c)
    parsed = None
    if deep and probe_ok:
        for c in probe_ok[:3]:
            good, detail = parse_check(c.url, project_id)
            if good:
                parsed = {"url": c.url, "detail": detail}
                break
            rows.append({"url": c.url, "ok": False, "err": "parse: " + detail})
    return {"n": len(cands), "probed_ok": len(probe_ok), "rows": rows, "parsed": parsed}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=["catalog", "model"], default="catalog")
    ap.add_argument("--set", choices=["fresh", "designed", "both"], default="fresh")
    ap.add_argument("--deep", action="store_true", help="download and verify, not just probe")
    ap.add_argument("--project", default="catalog01")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    qs = (FRESH if a.set == "fresh" else DESIGNED_AROUND if a.set == "designed"
          else FRESH + DESIGNED_AROUND)
    run = arm_catalog if a.arm == "catalog" else arm_model
    results = {}
    for q in qs:
        t = time.monotonic()
        try:
            r = run(q, a.deep, a.project)
        except Exception as e:
            r = {"n": 0, "probed_ok": 0, "rows": [], "notes": [f"CRASH {type(e).__name__}: {e}"],
                 "parsed": None}
        r["seconds"] = round(time.monotonic() - t, 1)
        results[q] = r
        hit = "PROBE-OK" if r["probed_ok"] else "nothing"
        if a.deep:
            hit += " / PARSED" if r.get("parsed") else " / no parse"
        print(f"[{a.arm}] {hit:22} {r['n']:2} cand {r['seconds']:5.1f}s  {q}")
        sys.stdout.flush()
    got = sum(1 for r in results.values() if r["probed_ok"])
    par = sum(1 for r in results.values() if r.get("parsed"))
    print(f"\n{a.arm}: {got}/{len(qs)} requests with >=1 probe-ok candidate; "
          f"{par}/{len(qs)} with >=1 PARSED")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1)
        print("wrote", a.out)


if __name__ == "__main__":
    main()
