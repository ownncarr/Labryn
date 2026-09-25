"""F8: does a THIRD refusal quote a nested nest? Real recovery module."""
from app.engines import recovery as R

# HERBARIUM. Three refusals in a row on one tool, plus one REAL failure.
steps = [
    dict(index=0, tool="read_file", args={"path": "sheets.csv"}, ok=False,
         error_class="PagingInsteadOfQuerying", observation="REFUSED. sheets.csv is a structured file..."),
    dict(index=1, tool="inspect_rows", args={"path": "sheets.csv"}, ok=False,
         error_class="ExecutionFailed", observation="could not parse column accession_no"),
]
print("=== growing a chain of refusals, one at a time ===")
for n in (1, 2, 3):
    chain = steps + [
        dict(index=1+i, tool="read_file", args={"path": "sheets.csv"}, ok=False,
             error_class="RefusedBeforeExecution",
             observation=f"NOT RUN: refusal {i}") for i in range(1, n+1)]
    att = R.attempts_from_steps(chain)
    rec = R.assess("read_file", {"path": "sheets.csv"}, att, steps=chain)
    d = rec.to_dict() if hasattr(rec, "to_dict") else dict(rec)
    reason = str(d.get("reason") or d.get("message") or "")
    print(f"  refusals={n}: attempts={len(att)}  "
          f"'NOT RUN' inside the reason: {'NOT RUN' in reason}  "
          f"nested-nest depth: {reason.count('NOT RUN')}")
    print(f"     reason head: {reason[:150]!r}")
    print(f"     options: {d.get('options')}")
