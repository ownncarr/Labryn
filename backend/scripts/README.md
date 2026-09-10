# `backend/scripts`

One script.

## `compile_proto.sh`

Regenerates the gRPC stubs in `app/grpc_gen/` from the `.proto` sources in
`app/proto/`.

**When to run it:** only after editing a `.proto` file — adding a service,
adding or renumbering a field, changing a message. Never as part of a normal
build, a test run or a deploy. `app/grpc_gen/` is committed, so a fresh checkout
already has working stubs and `app/grpc_services/server.py` imports them
directly.

**How to run it:**

```bash
cd backend
bash scripts/compile_proto.sh
```

It compiles six protos in a fixed order (`common`, `sandbox`, `fact_checker`,
`dataset_foundry`, `socratic`, `orchestrator`), then does two things `protoc`
does not:

1. **`touch`es an `__init__.py` into every directory** under `app/grpc_gen/`,
   so the generated tree is importable as ordinary Python packages.
2. **Rewrites the generated imports.** `protoc` emits `from labrynn.sandbox.v1
   import ...`, which only resolves if `app/grpc_gen/` is itself on
   `sys.path`. The script rewrites those to `from app.grpc_gen.labrynn....` in
   every `_pb2.py` and `_pb2_grpc.py`, which is the spelling `server.py` and
   `client_pool.py` use.

### Known trap: the interpreter

The script calls **`python3`** in two places — once for
`python3 -m grpc_tools.protoc`, once for the import-rewriting one-liner.

On this machine `python3` does not resolve at all — it hits the Windows Store
app-execution alias and prints *"Python was not found"*. `python` resolves to
3.15.0a6 with none of the dependencies installed. `grpcio-tools` is installed in
`backend/.venv` (verified: `./.venv/Scripts/python.exe -c "import grpc_tools"`
succeeds) and nowhere on `PATH`.

Run it with the venv on `PATH`, or edit the two `python3` calls to
`./.venv/Scripts/python.exe`. This is the same trap `run.sh` already avoids —
`run.sh` probes `./.venv/Scripts/python.exe`, then `./.venv/bin/python`, then
`python3`, and `compile_proto.sh` has not been given the same probe.

The script also uses `find ... -exec` and `bash`-isms, so on Windows run it
under Git Bash rather than PowerShell.

### After running it

`git diff app/grpc_gen/` should show only the change you intended plus the usual
`protoc` version stamp churn. Then run the three bus tests:

```bash
./.venv/Scripts/python.exe -m pytest tests/test_grpc_services.py \
    tests/test_grpc_bus_auth.py tests/test_grpc_fact_checker_guard.py
```

A field renamed in a `.proto` will not fail at import — it fails when a servicer
reads an attribute that no longer exists, which is at call time.

---

## Not in here

Things you might expect to find in a `scripts/` directory and will not:

- **Running the server** — `backend/run.sh`.
- **Running tests** — `./.venv/Scripts/python.exe -m pytest` from `backend/`;
  `pytest.ini` supplies `pythonpath`, `testpaths` and `asyncio_mode`.
- **Database migrations** — there is no migration framework. `app/store.py`
  applies its `SCHEMA` with `CREATE TABLE IF NOT EXISTS` on first connect, and
  `_migrate_db_out_of_workspace()` handles the one relocation that has happened.
- **Seeding or fixtures** — tests build their own state under the
  `temp_workspace` fixture. Nothing seeds the real database, and
  `tests/test_tests_do_not_touch_the_real_database.py` exists to keep it that
  way.
- **Playwright's browser download** — `python -m playwright install chromium`,
  run by hand once. `requirements.txt` says so on the `playwright` line.
