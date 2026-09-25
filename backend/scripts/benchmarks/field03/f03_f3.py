"""F3 residue: partial reports whose ONLY blocking claims are bare years."""
import json, pathlib, collections
from app.engines.antihallucination import (
    AntiHallucinationEngine as E, Evidence, EvidenceKind, EvidenceLedger)
WS=pathlib.Path("workspace")
def load(d):
    try:
        ev=json.loads((d/"evidence.labrynn").read_text(encoding="utf-8",errors="replace"))
        fi=json.loads((d/"findings.labrynn").read_text(encoding="utf-8",errors="replace"))
    except Exception: return None
    ans=str((fi.get("body") or {}).get("answer") or "")
    if not ans.strip(): return None
    led=EvidenceLedger()
    for it in ((ev.get("body") or {}).get("items") or []):
        try: k=EvidenceKind[str(it.get("kind") or "").upper()]
        except KeyError: k=EvidenceKind.DATASET_PROFILE
        led.add(Evidence(k,str(it.get("content") or ""),ref_id=it.get("ref"),meta=dict(it.get("meta") or {})))
    return ans, led, (fi.get("body") or {})

runs=0; only_year=[]; any_block=0
for d in sorted(WS.iterdir()):
    if not d.is_dir(): continue
    r=load(d)
    if not r: continue
    ans, led, body = r
    if not ("PARTIAL RESULT" in ans.upper() or str(body.get("stopped_reason","")).endswith("_partial")):
        continue
    runs+=1
    dd=E.check(ans,led).to_dict()
    blocks=[v for v in dd["verdicts"] if v.get("blocks")]
    if blocks: any_block+=1
    if blocks and all(v["kind"]=="temporal" and v["text"].strip().isdigit() and len(v["text"].strip())==4
                      for v in blocks):
        only_year.append((d.name, body.get("stopped_reason"), [v["text"] for v in blocks],
                          dd["safe"], dd["confidence"], ans))
print(f"partial-report run-units: {runs}   carrying blocking claims: {any_block}")
print(f"whose blocking claims are ALL bare years: {len(only_year)}")
for n,stop,txt,safe,conf,ans in only_year[:4]:
    print(f"\n  {n}  stop={stop}  safe={safe} conf={conf}  blocking={txt}")
    print("   answer head:", repr(ans[:300]))
