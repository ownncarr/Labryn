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
            code = step.get("codeSnippet")
            if code:
                script_lines.append(f"# --- Step {i+1}: {step.get('title', 'Execution')} ---")
                script_lines.append(code)
                script_lines.append("")

        out_path = self.dirs["scripts"] / "reproduce_pipeline.py"
        with open(out_path, "w") as f:
            f.write("\n".join(script_lines))
        return str(out_path)

    def get_file_tree(self) -> list[dict[str, Any]]:
        """Returns recursive file tree of the project workspace."""
        tree = []
        for folder_name, folder_path in self.dirs.items():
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
            })
        return tree
