"""The byte cost of the change: the same node, two attribute values."""
import json
before = {"path": "out.csv", "sha256": "a"*64, "bytes": 1234,
          "type": "raw_data", "typeBasis": "assumed",
          "preserved": True, "preserveSkipped": ""}
after = dict(before, type="cleaned_data", typeBasis="structural")
b = len(json.dumps(before, default=str)); a = len(json.dumps(after, default=str))
print("attrs JSON before:", b, "after:", a, "delta per produced-file node:", a - b)
print("a 40-step run writing 10 files:", (a - b) * 10, "bytes")
print("(a step ROW is 2,327 bytes; this adds no row, no node and no key)")
