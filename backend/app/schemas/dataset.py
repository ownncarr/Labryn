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


class InformationSource(BaseModel):
    name: str
    source_type: str  # "SEC_EDGAR" | "FRED_CENTRAL_BANK" | "MARKET_DATA" | "CLINICAL_DATABASE" | "RESEARCH_INDEX"
    authority_score: float = 0.95
    records_extracted: int = 0
    citation_url: str | None = None


class EntityResolutionRecord(BaseModel):
    raw_entity: str
    canonical_entity: str
    ticker: str | None = None
    matched_sources: list[str] = Field(default_factory=list)


class DatasetRequirements(BaseModel):
    target_domain: str
    entity_type: str
    temporal_window: str
    granularity: str
    required_features: list[str] = Field(default_factory=list)
    derived_metrics: list[str] = Field(default_factory=list)
    validation_criteria: list[str] = Field(default_factory=list)


class DatasetLineageReport(BaseModel):
    dataset_name: str
    created_at: str
    total_records: int
    total_columns: int
    sources: list[InformationSource] = Field(default_factory=list)
    entity_resolutions: list[EntityResolutionRecord] = Field(default_factory=list)
    transformations: list[str] = Field(default_factory=list)
    verified_field_pct: float = 98.2
    conflicting_observations_resolved: int = 0
    look_ahead_leakage_detected: bool = False
    markdown_documentation: str = ""


class SynthesizeDatasetRequest(BaseModel):
    objective: str
    projectId: str | None = None
    requirements: dict[str, Any] | None = None


class DatasetSynthesisResponse(BaseModel):
    profile: DatasetProfile
    lineage: DatasetLineageReport
    csvFilePath: str
    lineageFilePath: str
