"""For every finished run in the corpus, which of the filed tuple's fields can
be rebuilt from the store alone, and from WHICH carrier."""
import sqlite3, json, collections
P = r"C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db"
c = sqlite3.connect(f"file:{P}?mode=ro", uri=True); c.row_factory = sqlite3.Row

FIELDS = ["answer","stoppedReason","stoppedDetail","runStatus","completed",
          "gate","evidenceCount","stepCount"]
carrier = {f: collections.Counter() for f in FIELDS}
runs = list(c.execute("select id, project_id, status, error, state from runs"))
for r in runs:
    st = json.loads(r["state"]) if r["state"] else {}
    st = st if isinstance(st, dict) else {}
    out = c.execute("select attrs from run_nodes where node_id=? and project_id=?",
                    (f"output:{r['id']}", r["project_id"])).fetchone()
    oa = json.loads(out[0]) if out and out[0] else {}
    nsteps_tbl = c.execute("select count(*) from steps where run_id=?", (r["id"],)).fetchone()[0]
    nsteps_gr = c.execute("select count(*) from run_nodes where run_id=? and kind in ('tool_call','transform')",
                          (r["id"],)).fetchone()[0]
    def pick(f, from_state, from_node, other=None):
        if from_state not in (None, "", [], {}): carrier[f]["state blob"] += 1
        elif from_node not in (None, "", [], {}): carrier[f]["output node"] += 1
        elif other: carrier[f][other] += 1
        else: carrier[f]["NOWHERE"] += 1
    pick("answer", st.get("answer"), oa.get("answer"))
    pick("stoppedReason", st.get("stoppedReason"), oa.get("stoppedReason"))
    pick("stoppedDetail", st.get("stoppedDetail"), None,
         "runs.error" if r["error"] else None)
    pick("runStatus", st.get("runStatus"), oa.get("status"), "runs.status")
    # `completed` is filed by the loop; nothing stores it by that name
    pick("completed", st.get("completed"), oa.get("completed"),
         "derivable from status" if r["status"] else None)
    pick("gate", st.get("gate"), oa.get("blockedBy") if oa.get("blockedBy") else None,
         "gate_results table" if c.execute(
             "select count(*) from gate_results where project_id=?", (r["project_id"],)
         ).fetchone()[0] else None)
    pick("evidenceCount", st.get("evidenceCount"), oa.get("evidenceCount"))
    pick("stepCount", (st.get("steps") and len(st["steps"])) or None,
         nsteps_gr or None, "steps table" if nsteps_tbl else None)

print(f"{len(runs)} runs. Where each filed field can be read from:\n")
for f in FIELDS:
    tot = sum(carrier[f].values())
    parts = "  ".join(f"{k}={v}" for k, v in carrier[f].most_common())
    print(f"  {f:15s} {parts}")
