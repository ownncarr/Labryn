import json, pathlib
from app.engines.antihallucination import (
    AntiHallucinationEngine as E, Evidence, EvidenceKind, EvidenceLedger)
WS=pathlib.Path("workspace")
def load(d):
    ev=json.loads((d/"evidence.labrynn").read_text(encoding="utf-8",errors="replace"))
    fi=json.loads((d/"findings.labrynn").read_text(encoding="utf-8",errors="replace"))
    led=EvidenceLedger()
    for it in ((ev.get("body") or {}).get("items") or []):
        try: k=EvidenceKind[str(it.get("kind") or "").upper()]
        except KeyError: k=EvidenceKind.DATASET_PROFILE
        led.add(Evidence(k,str(it.get("content") or ""),ref_id=it.get("ref"),meta=dict(it.get("meta") or {})))
    return str((fi.get("body") or {}).get("answer") or ""), led
for n in ["dab-batch-1464","field-paper-local","proj-4341f933","blade-hurricane",
          "field-c2-refuse","field-unanswerable"]:
    ans,led = load(WS/n)
    d=E.check(ans,led).to_dict()
    print("="*70); print(n, " cert=",d["certifiable"], " conf=",d["confidence"])
    print("ANSWER:", repr(ans[:420]))
    for v in d["verdicts"]:
        print(f"   {v['kind']:12s} {v['text'][:34]!r:38s} {v['verdict']:13s} blocks={v['blocks']} ref={v.get('supporting_ref')}")
