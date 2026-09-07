from typing import Any, Optional


class ResearchMemoryRetriever:
    """Episodic and semantic memory index for hypotheses, findings, and experiment logs."""

    def __init__(self):
        self._hypotheses_store: list[dict[str, Any]] = []
        self._findings_store: list[dict[str, Any]] = []
        self._experiments_store: list[dict[str, Any]] = []

    def index_finding(self, finding: dict[str, Any], project_id: str) -> None:
        item = {**finding, "project_id": project_id}
        self._findings_store.append(item)

    def index_hypothesis(self, hypothesis: dict[str, Any], project_id: str) -> None:
        item = {**hypothesis, "project_id": project_id}
        self._hypotheses_store.append(item)

    def search_similar_findings(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        """Simple token-overlap relevance search over accumulated findings."""
        tokens = set(query.lower().split())
        scored = []
        for f in self._findings_store:
            text = f"{f.get('title', '')} {f.get('description', '')}".lower()
            score = sum(1 for t in tokens if t in text)
            if score > 0:
                scored.append((score, f))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:top_k]]

    def get_project_history(self, project_id: str) -> dict[str, Any]:
        return {
            "hypotheses": [h for h in self._hypotheses_store if h.get("project_id") == project_id],
            "findings": [f for f in self._findings_store if f.get("project_id") == project_id],
            "experiments": [e for e in self._experiments_store if e.get("project_id") == project_id],
        }


# Global in-memory retriever instance
retriever = ResearchMemoryRetriever()
