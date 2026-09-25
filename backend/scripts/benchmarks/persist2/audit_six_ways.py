import sqlite3, json, collections
P = r"C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db"
c = sqlite3.connect(f"file:{P}?mode=ro", uri=True); c.row_factory = sqlite3.Row

def q(sql, *a): return c.execute(sql, a).fetchall()

print("=== 1. RUN ===")
print(" runs:", q("select count(*) n from runs")[0]["n"])
print(" by status:", {r[0]: r[1] for r in q("select status,count(*) from runs group by status")})
print(" with state json non-null:", q("select count(*) from runs where state is not null and state!=''")[0][0])
print(" with finished_at:", q("select count(*) from runs where finished_at is not null")[0][0])

print("\n=== 2. STEP ===")
print(" steps rows:", q("select count(*) from steps")[0][0], "over runs:", q("select count(distinct run_id) from steps")[0][0])
print(" runs with 0 steps:", q("select count(*) from runs where id not in (select run_id from steps)")[0][0])
# step id shape
shapes = collections.Counter()
for r in q("select payload from steps limit 5000"):
    try: p = json.loads(r[0])
    except Exception: continue
    shapes[tuple(sorted(p.keys()))[:0] or "?"] += 0
keys = collections.Counter()
for r in q("select payload from steps"):
    try: p = json.loads(r[0])
    except Exception: continue
    for k in p: keys[k] += 1
print(" payload keys (count):", dict(keys.most_common(25)))

print("\n=== 3. ARTIFACT ===")
print(" tables named artifact*:", [r[0] for r in q("select name from sqlite_master where name like '%artifact%'")])
# artifacts derive from steps: which step payloads carry blocks?
nblocks = 0; nchart = 0; forms = collections.Counter(); kinds = collections.Counter()
for r in q("select payload from steps"):
    try: p = json.loads(r[0])
    except Exception: continue
    res = p.get("result") or {}
    blocks = (res.get("blocks") if isinstance(res, dict) else None) or p.get("blocks") or []
    if isinstance(blocks, list):
        for b in blocks:
            if not isinstance(b, dict): continue
            nblocks += 1
            kinds[b.get("kind") or b.get("type") or "?"] += 1
            f = b.get("form") or b.get("chart_form") or b.get("chartForm")
            if f: nchart += 1; forms[f] += 1
print(" blocks in step payloads:", nblocks, " kinds:", dict(kinds.most_common(12)))
print(" blocks carrying a form:", nchart, dict(forms))

print("\n=== 5. EVIDENCE ===")
print(" run_nodes by kind:", {r[0]: r[1] for r in q("select kind,count(*) from run_nodes group by kind order by 2 desc")})
print(" run_edges by kind:", {r[0]: r[1] for r in q("select kind,count(*) from run_edges group by kind order by 2 desc")})

print("\n=== MODEL PER TURN ===")
tot = mod = 0; models = collections.Counter(); runs_with = set(); runs_all = set()
for r in q("select run_id, attrs from run_nodes where kind='llm_call'"):
    tot += 1
    a = json.loads(r[1]) if r[1] else {}
    runs_all.add(r[0])
    if a.get("model"): mod += 1; models[a["model"]] += 1; runs_with.add(r[0])
print(" llm_call nodes:", tot, " with non-empty model:", mod)
print(" models:", dict(models))
print(" runs having >=1 llm_call:", len(runs_all), "of", q("select count(*) from runs")[0][0])
# step nodes carrying model
st = stm = 0
for r in q("select attrs from run_nodes where kind in ('tool_call','transform')"):
    a = json.loads(r[0]) if r[0] else {}
    st += 1
    if a.get("model"): stm += 1
print(" tool_call/transform nodes:", st, " with model attr set:", stm)

print("\n=== 6. CLARIFICATION ===")
print(" tables named clarif*:", [r[0] for r in q("select name from sqlite_master where name like '%clarif%'")])
print(" messages:", q("select count(*) from messages")[0][0], {r[0]:r[1] for r in q("select role,count(*) from messages group by role")})
print(" messages with offered non-null:", q("select count(*) from messages where offered is not null")[0][0])
print(" socratic kinds:", {r[0]:r[1] for r in q("select kind,count(*) from socratic group by kind")})
