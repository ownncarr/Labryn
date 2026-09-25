"""Attribute each moved run to ONE of the two changes. base vs variant, by path."""
import importlib.util, sys, pathlib
import g3_corpus

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m); return m

base = load("m_base", sys.argv[1])
var  = load("m_var",  sys.argv[2])
assert base is not var and base.__file__ != var.__file__
bp, _ = g3_corpus.pairs(base); vp, _ = g3_corpus.pairs(var)
cert, safe, conf, claims = [], [], 0, 0
for (n, a, bl, _b), (_, _, vl, _v) in zip(bp, vp):
    B = base.AntiHallucinationEngine.check(a, bl).to_dict()
    V = var.AntiHallucinationEngine.check(a, vl).to_dict()
    if B["certifiable"] != V["certifiable"]: cert.append((n, B["certifiable"], V["certifiable"]))
    if B["safe"] != V["safe"]: safe.append((n, B["safe"], V["safe"]))
    if B["confidence"] != V["confidence"]: conf += 1
    claims += B["claims_checked"] - V["claims_checked"]
print(f"{sys.argv[3]}: safe flips {len(safe)}  certifiable flips {len(cert)}  "
      f"confidence moved {conf}  claims dropped {claims}")
for n, b, v in safe: print(f"   SAFE {n:26s} {b} -> {v}")
for n, b, v in cert: print(f"   CERT {n:26s} {b} -> {v}")
