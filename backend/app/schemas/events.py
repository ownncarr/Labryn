from typing import Any, Literal
from pydantic import BaseModel, Field


class StreamEvent(BaseModel):
    event: Literal[
        "connected",
        "step_created",
        "code_output",
        "finding_added",
        "action_options_ready",
        "model_tournament_updated",
        "workflow_completed",
        "error",
    ]
    data: dict[str, Any] = Field(default_factory=dict)
