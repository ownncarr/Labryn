"""Re-exports, resolved on first use (PEP 562) rather than at import.

WHY LAZY. The parent package's `__init__` runs before ANY submodule of it can
be reached, so eagerly importing fifteen engines here made `import
app.engines.step_budget` -- a module whose own imports are `logging` and
`dataclasses` -- cost 7.5-13.0 seconds, because the tree drags in sklearn,
langchain_core, pandas and scipy. That is paid by every test run, every server
boot, and every benchmark process; the benchmark runners are one process per
task, so it is paid per task.

`app/run_health.py` records the same lesson from the other direction: it was
moved out of `agent_loop` because reaching a verdict through it "made them pay
2.8 seconds and 2,428 modules to classify a string".

This is NOT a latency win in the sense that matters to a run: it removes zero
model calls, and a model round trip is 87% of a step. It is throughput -- it
buys back a fixed per-process cost that nothing was using.

WHY `globals()[name] = value` AND NOT A BARE `return`. Two of these names,
`retriever` and `orchestrator`, are ALSO the names of submodules, and the
eager form deliberately rebound the package attribute from the module to the
module-level SINGLETON. Importing `.orchestrator` sets the package attribute
back to the module, so resolving without caching would hand the singleton to
the first caller and the module to the second. Writing the resolved value into
the package globals reproduces the eager binding exactly, and is verified by
execution rather than by reading: see the eager/lazy state diff in PULSE's
Round 2 inbox entry, which compared all twenty names, both aliases and both
singletons; the three misspelled back-compat aliases it listed
(`LabrynState`, `MockLabrynChatModel`, `LabrynOrchestrator`) were deleted at
their definitions in Round 3 -- zero callers in the repo, and no package is
published from it, so there was no out-of-repo caller either.

WHY `__all__` IS DERIVED. It was hand-typed beside the imports and had to be
kept in step with them by hand -- the duplicate-fact defect this codebase
keeps paying for, in miniature. There is now one list.

NOTE FOR SCULPTOR: measured 2026-09-17, nothing in this repository imports any
of these seventeen names from the package. Every caller reaches past it to the
submodule (`from app.engines.orchestrator import orchestrator`). The whole
file is a candidate for deletion rather than laziness; it is kept because
deleting it would change what `from app.engines import orchestrator` means for
any caller outside this repository, and that is a separate decision.
"""
from importlib import import_module

#: exported name -> the submodule that defines it. Grouped by module so the
#: mapping reads as the import list it replaces.
_EXPORTS = {
    name: module
    for module, names in {
        ".state": ("LabrynnState",),
        ".llm_factory": ("get_llm", "MockLabrynnChatModel"),
        ".sandbox": ("ExecutionSandbox",),
        ".data_engine": ("DataEngine",),
        ".context_engine": ("ContextEngine",),
        ".investigation": ("InvestigationEngine",),
        ".model_engine": ("ModelEngine",),
        ".retriever": ("retriever", "ResearchMemoryRetriever"),
        ".verification_engine": ("VerificationEngine",),
        ".fact_checker_engine": ("FactCheckerEngine",),
        ".socratic_engine": ("SocraticInquiryEngine",),
        ".dataset_synthesis_engine": ("DatasetSynthesisEngine",),
        ".artifact_engine": ("ArtifactEngine",),
        ".orchestrator": ("orchestrator", "LabrynnOrchestrator"),
    }.items()
    for name in names
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value  # see WHY above: this rebind is load-bearing
    return value


def __dir__():
    return sorted(set(globals()) | set(_EXPORTS))
