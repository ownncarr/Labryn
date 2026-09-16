import json
from pathlib import Path
from typing import Any, Optional
from app.config import settings


class ArtifactEngine:
    """Manages the persistent workspace filesystem, dataset lineage, and reproducibility scripts."""

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.project_dir = settings.WORKSPACE_ROOT / project_id
        self.dirs = {
            "data": self.project_dir / "data",
            "datasets": self.project_dir / "datasets",
            "experiments": self.project_dir / "experiments",
            "models": self.project_dir / "models",
            "plots": self.project_dir / "plots",
            "reports": self.project_dir / "reports",
            "scripts": self.project_dir / "scripts",
            "state": self.project_dir / "state",
        }
        self._initialize_structure()

    def _initialize_structure(self) -> None:
        for d in self.dirs.values():
            d.mkdir(parents=True, exist_ok=True)

    def save_state_snapshot(self, state_dict: dict[str, Any]) -> str:
        out_path = self.dirs["state"] / "latest_state.json"
        with open(out_path, "w") as f:
            json.dump(state_dict, f, indent=2, default=str)
        return str(out_path)

    def generate_reproducibility_script(
        self,
        steps: list[dict[str, Any]],
        dataset_path: str,
    ) -> str:
        """Assembles all validated execution snippets into a self-contained reproduction script."""
        script_lines = [
            "#!/usr/bin/env python3",
            "# =====================================================================",
            "# LABRYNN AUTONOMOUS RESEARCH REPRODUCTION SCRIPT",
            f"# Project: {self.project_id}",
            "# =====================================================================",
            "import os, sys",
            "import pandas as pd",
            "import numpy as np",
            "",
            f"DATASET_PATH = {repr(dataset_path)}",
            "print(f'Loading research dataset from {DATASET_PATH}...')",
            "",
        ]

        for i, step in enumerate(steps):
            # A STEP THAT IS NOT AN OBJECT IS SKIPPED, NOT RAISED. Same round
            # trip that turned an `ops` list into a string turns a step into
            # one, and `'...'.get` raised AttributeError out of the function
            # that writes a FINISHED run's script.
            code = step.get("codeSnippet") if isinstance(step, dict) else None
            if code:
                script_lines.append(f"# --- Step {i+1}: {step.get('title', 'Execution')} ---")
                script_lines.append(code)
                script_lines.append("")

        # AND THE ANALYSIS ITSELF, when the run performed one.
        #
        # Without this the script stops at the derivations: it rebuilds the
        # frame and then says nothing about what was done to it. A reader
        # reproducing a result needs the model that produced the result, and a
        # reviewer needs to see which column played which role -- neither is
        # recoverable from prose, and both are already in the steps.
        #
        # `analysis_spec` reads them off; anything it could not recover it names
        # rather than invents, so the script carries those notes verbatim.
        from app.engines import analysis_spec

        # FAILS OPEN, structurally. This runs after the research is finished:
        # the one thing it must never do is lose the script it was called to
        # write. Every known crash is fixed at its source in `analysis_spec`;
        # this is the guarantee that the NEXT one costs a missing section
        # rather than the run.
        try:
            spec = analysis_spec.from_steps(steps, dataset_path)
        except Exception as exc:  # pragma: no cover - the guarantee, not a path
            spec = None
            script_lines += ["", f"# THE ANALYSIS COULD NOT BE READ BACK: {exc!r}"]
        if spec is not None:
            script_lines += [
                "",
                "# =====================================================================",
                "# THE ANALYSIS THIS RUN PERFORMED",
                f"# over {spec.frame_path}",
            ]
            script_lines += [f"#   {v}" for v in spec.variables]
            script_lines += [f"#   NOT RECOVERED: {g}" for g in spec.gaps]
            script_lines += [
                "# =====================================================================",
                "",
                spec.transform_code,
                spec.model_code,
            ]

        out_path = self.dirs["scripts"] / "reproduce_pipeline.py"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write("\n".join(script_lines))
        return str(out_path)

    #: Folders the user may see and download. The product rule is that a user
    #: can take their DATA and RESULTS out but not the pipeline infrastructure:
    #: `scripts/` holds the generated reproduce_pipeline.py and `state/` holds
    #: the serialised graph state, and both were listed and downloadable.
    EXPORTABLE = ("data", "datasets", "experiments", "models", "plots", "reports")

    def get_file_tree(self) -> list[dict[str, Any]]:
        """The project's file tree: its research state, then its artifacts.

        The `.labrynn` files come FIRST and are not in a folder, because they
        are what the project IS — what was asked, what the data turned out to
        be, which direction was taken, what it concluded. The six folders below
        are what it produced.

        They are listed here and refused by `/download`, and that is not an
        inconsistency: `EXPORTABLE` names folders, these sit at the root, so
        `boundaries.export_lane` already returns None for every one of them.
        Visible, readable, not removable — the constraint holding by
        construction rather than by a rule someone has to remember.
        """
        from app.engines import workspace_files

        tree: list[dict[str, Any]] = []
        state_files = workspace_files.listing(self.project_id)
        if state_files:
            tree.append({
                "folder": "research state",
                "files": state_files,
                "exportable": False,
            })
        for folder_name, folder_path in self.dirs.items():
            if folder_name not in self.EXPORTABLE:
                continue
            files = []
            if folder_path.exists():
                for f in folder_path.iterdir():
                    if f.is_file():
                        files.append({
                            "name": f.name,
                            "path": str(f.relative_to(self.project_dir)),
                            "size": f.stat().st_size,
                        })
            tree.append({
                "folder": folder_name,
                "files": files,
                "exportable": True,
            })
        return tree
