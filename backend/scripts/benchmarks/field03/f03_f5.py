"""F5 multibyte test. Runs the REAL AgentLoop._paging_instead_of_querying and
the REAL workspace_tools.read_file. The only stand-in is `self`."""
from app.engines.agent_loop import AgentLoop, observation_cap, _PAGES_BEFORE_A_SCRIPT
from app.engines import workspace_tools as wt

class Stub:
    project_id = "f03-utf8probe"
    _reachable_this_turn = {"read_file", "run_python", "transform_data", "inspect_rows"}
    _steps_so_far = []                       # ZERO pages taken
    def _window_tokens(self): return 131072
    _bytes_on_disk = AgentLoop._bytes_on_disk
    _paging_instead_of_querying = AgentLoop._paging_instead_of_querying

s = Stub()
print("st_size seen by the guard:", s._bytes_on_disk("dye_lots.csv"))
verdict = s._paging_instead_of_querying("dye_lots.csv")
print("\nGUARD ON PAGE ZERO ->", "REFUSED" if verdict else "allowed")
print(verdict[:400] if verdict else "")

print("\n--- does it actually need more than 3 pages? REAL read_file ---")
cap = observation_cap(131072); off = 0; page = 0
while page < 6:
    out = wt.read_file("f03-utf8probe", "dye_lots.csv", offset=off, max_bytes=cap)
    got = out.get("content") or ""
    page += 1
    print(f"  page {page}: chars={len(got):6d} truncated={out.get('truncated')} next_offset={off+len(got)}")
    off += len(got)
    if not out.get("truncated"): break
print(f"  => file FINISHED in {page} page(s); budget is {_PAGES_BEFORE_A_SCRIPT}")

print("\n--- the ASCII control: same CHARACTER count, single-byte ---")
import pathlib
p = pathlib.Path("workspace/f03-utf8probe/dye_lots_ascii.csv")
p.write_text("x" * 52043, encoding="utf-8")
print("  ascii bytes:", p.stat().st_size,
      " guard ->", "REFUSED" if s._paging_instead_of_querying("dye_lots_ascii.csv") else "ALLOWED")
