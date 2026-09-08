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
    source_type: str  # "LOCAL_FILE" | "SEC_EDGAR" | "MARKET_DATA" | "CLINICAL_DATABASE" | ...
    # No default: a score is only meaningful if something actually scored the
    # source. A default silently stamps unverified provenance as high-authority.
    authority_score: float | None = None
    records_extracted: int = 0
    citation_url: str | None = None
    read_error: str | None = None


class EntityResolutionRecord(BaseModel):
    raw_entity: str
    canonical_entity: str
    ticker: str | None = None
    matched_sources: list[str] = Field(default_factory=list)
    join_key: str | None = None


class DatasetRequirements(BaseModel):
    target_domain: str
    entity_type: str
    temporal_window: str
    granularity: str
    required_features: list[str] = Field(default_factory=list)
    derived_metrics: list[str] = Field(default_factory=list)
    validation_criteria: list[str] = Field(default_factory=list)
    # How this spec was produced, so a heuristic guess is never mistaken for
    # model-derived domain understanding.
    derivation_method: str = "unspecified"


class DatasetLineageReport(BaseModel):
    dataset_name: str
    created_at: str
    total_records: int
    total_columns: int
    sources: list[InformationSource] = Field(default_factory=list)
    entity_resolutions: list[EntityResolutionRecord] = Field(default_factory=list)
    transformations: list[str] = Field(default_factory=list)
    # Measured validation outcomes. Replaces verified_field_pct /
    # conflicting_observations_resolved / look_ahead_leakage_detected, which
    # defaulted to flattering constants nobody computed.
    validations: list[str] = Field(default_factory=list)
    requirements: DatasetRequirements | None = None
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
