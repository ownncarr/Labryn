from typing import Any, Literal
from pydantic import BaseModel, Field

ColumnDataType = Literal["numeric", "categorical", "datetime", "boolean", "text"]


class ColumnProfile(BaseModel):
    name: str
    type: ColumnDataType
    sampleValues: list[Any] = Field(default_factory=list)
    nullCount: int = 0
    distinctCount: int = 0
    min: float | None = None
    max: float | None = None
    mean: float | None = None


class DatasetProfile(BaseModel):
    fileName: str
    fileSize: int
    rowCount: int
    columnCount: int
    columns: list[ColumnProfile] = Field(default_factory=list)
    previewRows: list[dict[str, Any]] = Field(default_factory=list)
    targetCandidate: str | None = None
    filePath: str | None = None
