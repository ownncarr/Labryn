"""Re-derive F2 and F3 over the recorded corpus. No model. Read-only."""
import json, pathlib, collections, sys
from app.engines.antihallucination import (
    AntiHallucinationEngine as E, Evidence, EvidenceKind, EvidenceLedger)

WS = pathlib.Path("workspace")
def load(d):
    try:
        ev = json.loads((d/"evidence.labrynn").read_text(encoding="utf-8", errors="replace"))
        fi = json.loads((d/"findings.labrynn").read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    ans = str((fi.get("body") or {}).get("answer") or "")
    if not ans.strip():
        return None
    led = EvidenceLedger()
    for it in ((ev.get("body") or {}).get("items") or []):
        k = str(it.get("kind") or "").upper()
        try: kind = EvidenceKind[k]
        except KeyError: kind = EvidenceKind.DATASET_PROFILE
        led.add(Evidence(kind, str(it.get("content") or ""),
                         ref_id=it.get("ref"), meta=dict(it.get("meta") or {})))
    return ans, led, (fi.get("body") or {})

pairs = []
for d in sorted(WS.iterdir()):
    if not d.is_dir(): continue
    r = load(d)
    if r: pairs.append((d.name, *r))
print(f"CORPUS PAIRS: {len(pairs)}")

cert = 0; safe = 0
partials = []
stop_of = {}
for name, ans, led, body in pairs:
    g = E.check(ans, led)
    d = g.to_dict()
    cert += bool(d["certifiable"]); safe += bool(d["safe"])
    stop_of[name] = body.get("stopped_reason")
    rec = (body.get("gate") or {})
    if rec:
        pass
    # partial reports: the harness's own deterministic fallback
    if "PARTIAL RESULT" in ans.upper() or str(body.get("stopped_reason","")).endswith("_partial"):
        partials.append((name, d, ans))
print(f"LIVE: certifiable={cert}  safe={safe}  (of {len(pairs)})")

# F2: the six named runs
SIX = ["blade-hurricane","dab-batch-1464","field-c2-refuse","field-paper-local",
       "field-unanswerable","proj-4341f933"]
print("\n=== F2: the six named runs, RE-DERIVED ===")
for name, ans, led, body in pairs:
    if name in SIX or name.startswith("field_t4h") or name=="field-t4h":
        d = E.check(ans, led).to_dict()
        rec = (body.get("gate") or {})
        print(f"  {name:24s} recorded_cert={rec.get('certifiable')} "
              f"LIVE cert={d['certifiable']} safe={d['safe']} conf={d['confidence']} "
              f"stop={body.get('stopped_reason')}")
print("  names containing t4h:", [n for n,_,_,_ in pairs if "t4h" in n])

# F3: partial-report residue
print(f"\n=== F3: partial-report run-units: {len(partials)} ===")
blocking = [p for p in partials if p[1]["blocking_count"] > 0]
print(f"  carrying blocking claims NOW: {len(blocking)}")
kinds = collections.Counter()
for name, d, ans in blocking:
    for v in d["verdicts"]:
        if v.get("blocks"):
            kinds[(v["kind"], v["text"][:30])] += 1
print("  commonest blocking survivors:")
for (k,t),n in kinds.most_common(12):
    print(f"    {n:3d}  {k:12s} {t!r}")
