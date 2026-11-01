from typing import Any, Literal
from pydantic import BaseModel, Field

#: `nested` is a column whose CELLS hold collections — a list of codes, a dict
#: of attributes. Ordinary in JSON and impossible in a CSV, which is why it was
#: missing.
#:
#: MEASURED, DABstep tasks 1273 and 1305. `fees.json` has three of them
#: (`account_type`, `merchant_category_code`, `aci`) and the PROFILER ITSELF
#: crashed on the file: `_infer_column_type` called `series.nunique()`, which
#: hashes values, and a list is unhashable. So no profile could be produced, the
#: run was never told the cells were lists, and it wrote five scripts that
#: treated them as scalars — dying on `unhashable type: 'list'` and
#: `'list' object has no attribute 'items'` until the step budget ran out.
#:
#: A column of lists changes what code is valid against it, so naming the type
#: is what lets a caller write the right code the first time.
ColumnDataType = Literal[
    "numeric", "categorical", "datetime", "boolean", "text", "nested"
]


class ColumnProfile(BaseModel):
    name: str
    type: ColumnDataType
    sampleValues: list[Any] = Field(default_factory=list)
    #: EVERY distinct value, for a column with few enough of them to list.
    #:
    #: `sampleValues` is five rows off the top, which answers "what does this
    #: look like" and not "what values exist". The anti-hallucination gate
    #: needs the second question: a categorical LEVEL is part of the entity
    #: universe, and a run naming one is making a true statement about the
    #: data.
    #:
    #: MEASURED, alpha 13B: `app_channel` holds exactly three levels —
    #: branch, broker, web — and its first five rows are
    #: ['web','broker','web','web','web']. A correct answer about branch
    #: applications was refused with "no column named 'branch' exists". The
    #: profiler had computed distinctCount=3 and carried none of them.
    levels: list[str] = Field(default_factory=list)
    nullCount: int = 0
    distinctCount: int = 0
    #: Two populated value scales in one numeric column, orders of magnitude
    #: apart -- the signature of two crews entering the same quantity in
    #: different units. EMPTY means no split was found, which is the ordinary
    #: case; it never means "the units are consistent", because this reads
    #: magnitudes and not units.
    #:
    #: Why a profile and not a check: a mean over a column holding both grams
    #: and kilograms is arithmetically perfect and physically meaningless, and
    #: nothing downstream can notice once the mean exists. The split has to be
    #: visible at the moment the column is first described. Measured: five
    #: consecutive live runs computed a mean over such a column and no answer
    #: mentioned units at all.
    scaleSplit: str = ""
    #: Two populated value scales in one numeric column, orders of magnitude
    #: apart -- the signature of two crews entering the same quantity in
    #: different units. EMPTY means no split was found, which is the ordinary
    #: case; it never means "the units are consistent", because this reads
    #: magnitudes and not units.
    #:
    #: Why a profile and not a check: a mean over a column holding both grams
    #: and kilograms is arithmetically perfect and physically meaningless, and
    #: nothing downstream can notice once the mean exists. The split has to be
    #: visible at the moment the column is first described. Measured: five
    #: consecutive live runs computed a mean over such a column and no answer
    #: mentioned units at all.
    scaleSplit: str = ""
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
    declaredExcludedColumns: list[str] = Field(default_factory=list)
    declaredSchemaSource: str = ""
    #: WHICH RULE produced `targetCandidate`: "keyword", "keyword_substring",
    #: "positional_guess", "sidecar_declaration" or "none". A closed vocabulary, so it
    #: is safe in front of a model. It exists because the positional fallback
    #: names a target on every file that has columns at all, and a reader that
    #: cannot tell that pick from a keyword hit will pre-register research
    #: against a coin flip. See ledgers/FIELD_12.md.
    targetCandidateRule: str = "none"
    #: Which datetime columns systematically FOLLOW which others, when the file
    #: holds more than one. EMPTY means no consistent ordering was found --
    #: never that the columns are safe to use together.
    #:
    #: Why a profile field: a column recorded after an outcome cannot predict
    #: it, and nothing about the number itself says so. An association between
    #: them computes perfectly and ranks well, which is the most dangerous
    #: output this system can emit. The ordering is visible in the dates and
    #: invisible in the correlation, so it has to be stated where the file is
    #: first described. Measured: `precedenceChecked` failed on 4 of 5 live
    #: runs over a file whose log date followed its outcome date on every row.
    dateOrder: str = ""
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
    #: WHICH of `requirements.required_features` the built dataset actually
    #: carries, and which it does not.
    #:
    #: MEASURED before this existed: asked to "explain revenue per region over
    #: time", the engine derived a spec naming `region_id`, `region_name`,
    #: `date_or_timestamp` and `revenue_amount`, produced NONE of them, and
    #: reported success. The spec was computed, written into the lineage as
    #: decoration, and never compared to the result — so a dataset that met
    #: none of its requirements was indistinguishable from one that met them
    #: all.
    satisfied_features: list[str] = Field(default_factory=list)
    unsatisfied_features: list[str] = Field(default_factory=list)
    #: What became of the rest of the specification. `derived_metrics` and
    #: `validation_criteria` were asked for, written into this report, and never
    #: acted on — 3 of 3 and 3 of 3 respectively on the measured run. Each entry
    #: says what was computed or measured, or why it could not be.
    #:
    #: A criterion nobody could check reads `not_checked`, NEVER `holds`: this
    #: report exists to be trusted, and "we could not check this" and "this is
    #: fine" are opposite statements to a reader deciding whether to use the
    #: data.
    metrics: list[dict[str, Any]] = Field(default_factory=list)
    checks: list[dict[str, Any]] = Field(default_factory=list)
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
