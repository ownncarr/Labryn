"""Pinned read-only corpus loader for BUILD_GATE3. No model, no writes.

Pinned by g3_manifest.json (md5 of every evidence/findings pair at snapshot
time); any pair whose bytes moved under us is REPORTED, not silently used.
"""
import json, pathlib, hashlib

WS = pathlib.Path(__file__).resolve().parent / "workspace"
MAN = json.loads((pathlib.Path(__file__).resolve().parent / "g3_manifest.json").read_text())


def _mk_ledger(mod, ev):
    led = mod.EvidenceLedger()
    for it in ((ev.get("body") or {}).get("items") or []):
        try:
            kind = mod.EvidenceKind[str(it.get("kind") or "").upper()]
        except KeyError:
            kind = mod.EvidenceKind.DATASET_PROFILE
        led.add(mod.Evidence(kind, str(it.get("content") or ""),
                             ref_id=it.get("ref"), meta=dict(it.get("meta") or {})))
    return led


def pairs(mod):
    """(name, answer, ledger, findings_body) for every pinned pair with an answer."""
    out, drifted = [], []
    for name, (me, mf) in sorted(MAN.items()):
        d = WS / name
        e, f = d / "evidence.labrynn", d / "findings.labrynn"
        if not (e.exists() and f.exists()):
            drifted.append(name); continue
        eb, fb = e.read_bytes(), f.read_bytes()
        if hashlib.md5(eb).hexdigest() != me or hashlib.md5(fb).hexdigest() != mf:
            drifted.append(name); continue
        try:
            ev = json.loads(eb.decode("utf-8", "replace"))
            fi = json.loads(fb.decode("utf-8", "replace"))
        except Exception:
            continue
        body = fi.get("body") or {}
        ans = str(body.get("answer") or "")
        if not ans.strip():
            continue
        out.append((name, ans, _mk_ledger(mod, ev), body))
    return out, drifted


def is_partial(ans, body):
    return ("PARTIAL RESULT" in ans.upper()
            or str(body.get("stopped_reason", "")).endswith("_partial"))
