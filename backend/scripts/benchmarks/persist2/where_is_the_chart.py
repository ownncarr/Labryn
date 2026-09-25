import sqlite3, json, collections
P = r"C:\Users\Admin\AppData\Local\Labrynn\state\labrynn.db"
c = sqlite3.connect(f"file:{P}?mode=ro", uri=True)
for t,cols in [("steps",["payload"]),("messages",["content","offered"]),("runs",["state"]),("run_nodes",["attrs"]),("findings",["payload"])]:
    for col in cols:
        n = c.execute(f"select count(*) from {t} where {col} like '%grouped-bar%'").fetchone()[0]
        m = c.execute(f"select count(*) from {t} where {col} like '%\"form\"%'").fetchone()[0]
        print(f"{t}.{col}: grouped-bar={n}  has-\"form\"={m}")
print()
print("steps by run prefix:")
for r in c.execute("select substr(run_id,1,12) p, count(*) from steps group by p order by 2 desc limit 15"): print("  ",r[0],r[1])
print()
print("runs by prefix:")
for r in c.execute("select substr(id,1,12) p, count(*) from runs group by p order by 2 desc limit 15"): print("  ",r[0],r[1])
