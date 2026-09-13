import datetime
import logging
import re
import uuid
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from app.config import settings
from app.engines.data_engine import DataEngine
from app.engines.llm import Budget, LabrynnLLM, PromptPlan
from app.engines.llm_factory import describe_active_model
from app.schemas.dataset import (
    DatasetLineageReport,
    DatasetProfile,
    DatasetRequirements,
    DatasetSynthesisResponse,
    EntityResolutionRecord,
    InformationSource,
)

logger = logging.getLogger("labrynn.data_foundry")

# File types the foundry can actually ingest today.
_INGESTIBLE_SUFFIXES = {".csv", ".tsv", ".parquet", ".json", ".jsonl"}

# The seven keys analyze_requirements consumes. Every field is required and none
# is nullable: an absent key would arrive as null, be stripped by the LLM layer,
# and silently become "Unspecified" — a fabricated spec wearing a model's badge.
_REQUIREMENTS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "target_domain": {"type": "string"},
        "entity_type": {"type": "string"},
        "temporal_window": {"type": "string"},
        "granularity": {"type": "string"},
        "required_features": {"type": "array", "items": {"type": "string"}},
        "derived_metrics": {"type": "array", "items": {"type": "string"}},
        "validation_criteria": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "target_domain", "entity_type", "temporal_window", "granularity",
        "required_features", "derived_metrics", "validation_criteria",
    ],
}


#: A field whose VALUE is the statement that it has no value.
#:
#: `_REQUIREMENTS_SCHEMA` makes all seven keys required, non-nullable strings —
#: deliberately, because an absent key would arrive as null and be silently
#: read as "Unspecified", a fabricated spec wearing a model's badge. The cost
#: is that a model with nothing to say writes a SENTENCE saying so, and
#: "Not specified in the objective" is then an ordinary string like any other.
#:
#: MEASURED: it went straight into a data search as
#: "Revenue Analysis Region Not specified in the objective". This is a fact
#: about English negation, not a list of product terms — there is no registry
#: of ways to say "I don't know" to derive it from.
_ABSENCE_RE = re.compile(
    r"\b(?:not\s+(?:specified|stated|given|provided|available|applicable)"
    r"|unspecified|unstated|unknown|none|n/?a)\b",
    re.I,
)


def _states_its_own_absence(value: str) -> bool:
    """Is this field's value a way of saying the field is empty?"""
    return bool(_ABSENCE_RE.search(str(value)))


class DatasetSourcingError(RuntimeError):
    """Raised when the foundry has no real source data to build a dataset from.

    The foundry never invents rows. If nothing is connected, callers get this
    error plus the derived requirements spec, so the user knows exactly what to
    supply.
    """

    def __init__(self, message: str, requirements: Optional[DatasetRequirements] = None):
        super().__init__(message)
        self.requirements = requirements


class DatasetSynthesisEngine:
    """The Data Foundry: builds auditable, ML-ready datasets from REAL sources.

    Design rule: this engine never fabricates observations. Every row it emits
    is traceable to a file the user supplied or a connector that actually
    fetched it, and every number in the lineage report is measured from the
    resulting frame rather than asserted.
    """

    # -------------------------------------------------------------------------
    # REQUIREMENTS ANALYSIS
    # -------------------------------------------------------------------------
    @classmethod
    def analyze_requirements(cls, objective: str) -> DatasetRequirements:
        """Derive a dataset specification from a natural-language objective.

        This produces a PLAN, not data. When an LLM is configured the plan is
        model-derived; otherwise a transparent heuristic is used and labelled as
        such, so nobody mistakes keyword matching for domain understanding.
        """
        # No is-a-model-configured gate here: LabrynnLLM.complete() resolves the
        # provider itself and returns ok=False when there is none, so the check
        # and the call can no longer disagree (describe_active_model() reports
        # the LAST resolution, which may be stale).
        return cls._llm_requirements(objective) or cls._heuristic_requirements(objective)

    @classmethod
    def _llm_requirements(cls, objective: str) -> Optional[DatasetRequirements]:
        """Ask the configured model for a dataset spec via the LLM choke point.

        Returns None — never a partial or invented spec — whenever the layer
        could not produce a schema-valid answer, so the caller falls through to
        the honest heuristic.
        """
        from app.engines.llm import turn_scope

        with turn_scope("data_foundry/requirements") as scope:
            result = LabrynnLLM(scope=scope, temperature=0.0).complete(
                PromptPlan(
                    # Stable prefix: fixed instructions only. The objective is the
                    # single volatile block, so the cacheable prefix is
                    # byte-identical across objectives.
                    stable=[
                        "You are a data engineer. Given a research objective, produce a "
                        "dataset specification.",
                        "Only describe what the objective actually implies. Do not invent "
                        "a domain the objective does not mention. If the objective does "
                        "not state something, say so in that field rather than guessing.",
                    ],
                    volatile=[f"OBJECTIVE: {objective}"],
                ),
                schema=_REQUIREMENTS_SCHEMA,
                # One analysis call; the layer's own repair attempt is the only reask.
                budget=Budget(max_total_tokens=20_000, max_calls=3, scope=scope),
            )
        if not result.ok or not isinstance(result.data, dict):
            logger.info(
                "LLM requirement analysis unavailable (%s); using heuristic.", result.reason
            )
            return None

        data = result.data
        return DatasetRequirements(
            target_domain=str(data.get("target_domain") or "Unspecified"),
            entity_type=str(data.get("entity_type") or "Unspecified"),
            temporal_window=str(data.get("temporal_window") or "Unspecified"),
            granularity=str(data.get("granularity") or "Unspecified"),
            required_features=[str(x) for x in (data.get("required_features") or [])],
            derived_metrics=[str(x) for x in (data.get("derived_metrics") or [])],
            validation_criteria=[str(x) for x in (data.get("validation_criteria") or [])],
            # Provenance comes from what actually answered, not from what was
            # configured. This marker is what stops a keyword guess being read as
            # model-derived understanding.
            derivation_method=f"llm:{result.provider}/{result.model}",
        )

    @classmethod
    def _heuristic_requirements(cls, objective: str) -> DatasetRequirements:
        """Transparent, honest fallback.

        Extracts candidate feature names from the objective itself rather than
        asserting a domain. Previous behaviour keyword-matched a handful of
        domains and confidently returned an unrelated specification (a query
        about European EV manufacturers matched 'battery' and returned US
        grid-storage economics).
        """
        cleaned = objective.strip()
        stop = {
            "find", "all", "the", "and", "with", "for", "from", "show", "me", "get",
            "list", "their", "which", "that", "of", "in", "on", "by", "a", "an",
            "how", "why", "what", "when", "where", "are", "is", "was", "were", "do",
            "does", "did", "our", "we", "us", "per", "each", "between", "over",
        }
        # Tokenise on non-word boundaries. A chunk-then-split approach produced
        # overlapping regex matches that sliced words in half ("manufac"/"turers").
        features: list[str] = []
        for token in re.findall(r"[a-z][a-z0-9_]{2,}", cleaned.lower()):
            if token not in stop and token not in features:
                features.append(token)
        features = features[:15]

        # Non-capturing group: with (19|20) findall returns the group ("20"),
        # not the matched year, yielding windows like "20-20".
        years = re.findall(r"\b(?:19|20)\d{2}\b", cleaned)
        window = (
            f"{min(years)}-{max(years)}" if len(set(years)) >= 2
            else (years[0] if years else "Unspecified")
        )

        return DatasetRequirements(
            target_domain="Derived from objective text (no domain model applied)",
            entity_type="Unspecified — supply source data to resolve",
            temporal_window=window,
            granularity="Unspecified — inferred from source data at ingestion",
            required_features=features,
            derived_metrics=[],
            validation_criteria=[
                "Schema conformance against supplied sources",
                "Null density per column",
                "Duplicate record detection",
                "Constant / zero-variance column detection",
                "Target leakage screen (near-perfect predictors)",
            ],
            derivation_method="heuristic:keyword-extraction (no LLM configured)",
        )

    # -------------------------------------------------------------------------
    # DATASET CONSTRUCTION — REAL SOURCES ONLY
    # -------------------------------------------------------------------------
    @classmethod
    def discover_sources(cls, project_id: str) -> list[Path]:
        """Return ingestible files actually present in the project workspace."""
        data_dir = settings.WORKSPACE_ROOT / project_id / "data"
        if not data_dir.exists():
            return []
        return sorted(
            p for p in data_dir.iterdir()
            if p.is_file() and p.suffix.lower() in _INGESTIBLE_SUFFIXES
        )

    @staticmethod
    def _load(path: Path) -> pd.DataFrame:
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return pd.read_csv(path)
        if suffix == ".tsv":
            return pd.read_csv(path, sep="\t")
        if suffix == ".parquet":
            return pd.read_parquet(path)
        if suffix == ".jsonl":
            return pd.read_json(path, lines=True)
        if suffix == ".json":
            return pd.read_json(path)
        raise ValueError(f"Unsupported source type: {path.suffix}")

    @classmethod
    def synthesize_dataset(
        cls,
        objective: str,
        project_id: Optional[str] = None,
        custom_requirements: Optional[dict[str, Any]] = None,
        acquire_if_missing: bool = True,
    ) -> DatasetSynthesisResponse:
        """Build an ML-ready dataset from the project's real source files.

        Raises DatasetSourcingError when the project has no ingestible sources.
        """
        proj_id = project_id or f"proj-{uuid.uuid4().hex[:8]}"
        data_dir = settings.WORKSPACE_ROOT / proj_id / "data"
        reports_dir = settings.WORKSPACE_ROOT / proj_id / "reports"
        data_dir.mkdir(parents=True, exist_ok=True)
        reports_dir.mkdir(parents=True, exist_ok=True)

        req = cls.analyze_requirements(objective)
        if custom_requirements:
            req = req.model_copy(update=custom_requirements)

        sources = cls.discover_sources(proj_id)
        if not sources and acquire_if_missing:
            # GO AND GET SOME. `acquire` has fetched, verified and provenanced
            # real published files since it was written — and this engine, whose
            # whole job is building datasets, never called it. A project with
            # nothing uploaded was told to upload something, while the machinery
            # to find a real source for the stated requirement sat unused one
            # import away.
            #
            # Never invents rows: `acquire.download` + `verify` admit a file
            # only if it really parsed, and every one carries its URL and
            # licence into the lineage below.
            cls._acquire_sources(proj_id, req, objective)
            sources = cls.discover_sources(proj_id)

        if not sources:
            raise DatasetSourcingError(
                "No source data available for this project. The Data Foundry builds datasets "
                "from real sources and does not generate observations. Upload one or more files "
                f"(supported: {', '.join(sorted(_INGESTIBLE_SUFFIXES))}) to "
                f"workspace/{proj_id}/data/, or connect a data source, then retry.",
                requirements=req,
            )

        frames: list[tuple[Path, pd.DataFrame]] = []
        source_records: list[InformationSource] = []
        for path in sources:
            # A single unreadable file must not silently vanish from the lineage.
            try:
                df = cls._load(path)
            except Exception as e:
                logger.warning("Skipping unreadable source %s: %s", path.name, e)
                source_records.append(
                    InformationSource(
                        name=path.name,
                        source_type="LOCAL_FILE",
                        records_extracted=0,
                        citation_url=str(path.resolve()),
                        read_error=str(e),
                    )
                )
                continue
            frames.append((path, df))
            source_records.append(
                InformationSource(
                    name=path.name,
                    source_type="LOCAL_FILE",
                    records_extracted=int(len(df)),
                    citation_url=str(path.resolve()),
                )
            )

        if not frames:
            raise DatasetSourcingError(
                "Every source file in this project failed to load. See lineage for per-file errors.",
                requirements=req,
            )

        combined, transformations, resolutions = cls._combine_safely(frames)
        combined, clean_transforms, validations = cls._clean_and_validate(combined)
        transformations.extend(clean_transforms)

        out_name = f"{re.sub(r'[^a-z0-9]+', '_', objective.lower()).strip('_')[:48] or 'dataset'}.built.csv"
        csv_path = data_dir / out_name
        combined.to_csv(csv_path, index=False)

        profile = DataEngine.profile_file(csv_path)

        # THE REST OF THE SPECIFICATION, acted on rather than filed.
        #
        # `derived_metrics` and `validation_criteria` were computed by the
        # requirements call, written into the lineage, and never used: 3 of 3
        # metrics uncomputed and 3 of 3 criteria unchecked on the measured run.
        # `dataset_spec` computes what the data can answer and says plainly
        # what it cannot — a criterion it could not check reads `not_checked`,
        # never `holds`.
        from app.engines import dataset_spec

        combined, metric_results = dataset_spec.compute_metrics(
            combined, getattr(req, "derived_metrics", []) or [])
        checks = dataset_spec.check_criteria(
            combined, getattr(req, "validation_criteria", []) or [])
        for metric in metric_results:
            transformations.append(
                f"METRIC {metric.asked!r}: "
                + (f"computed as {metric.column!r}" if metric.column
                   else metric.reason or "not computed"))
        for check in checks:
            validations.append(f"{check.outcome.upper()} — {check.criterion}: {check.detail}")

        satisfied, unsatisfied = cls._requirement_coverage(req, combined)
        if unsatisfied:
            # Into the transformations too, because that is the list a reader
            # actually reads. A spec silently unmet is the failure this whole
            # comparison exists to surface.
            transformations.append(
                "NOT SATISFIED: the derived specification asked for "
                + ", ".join(f"'{f}'" for f in unsatisfied)
                + " and no source supplies them. The dataset below is what the "
                "attached sources support, which is less than was asked for."
            )

        lineage_report = DatasetLineageReport(
            satisfied_features=satisfied,
            unsatisfied_features=unsatisfied,
            metrics=[m.to_dict() for m in metric_results],
            checks=[c.to_dict() for c in checks],
            dataset_name=out_name,
            created_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            total_records=int(len(combined)),
            total_columns=int(len(combined.columns)),
            sources=source_records,
            entity_resolutions=resolutions,
            transformations=transformations,
            validations=validations,
            requirements=req,
            markdown_documentation="",
        )
        lineage_md = cls._render_lineage_md(objective, lineage_report)
        lineage_report.markdown_documentation = lineage_md

        lineage_path = reports_dir / "lineage.md"
        lineage_path.write_text(lineage_md, encoding="utf-8")

        return DatasetSynthesisResponse(
            profile=profile,
            lineage=lineage_report,
            csvFilePath=str(csv_path.resolve()),
            lineageFilePath=str(lineage_path.resolve()),
        )

    # -------------------------------------------------------------------------
    # REAL TRANSFORMATIONS
    # -------------------------------------------------------------------------
    @classmethod
    def search_query(cls, req: DatasetRequirements, objective: str) -> str:
        """What to go looking for, built from the SPEC rather than the sentence.

        The objective is prose — "help me understand why churn is rising". The
        requirements are the machine's reading of it, naming the domain, the
        entity and the window, and those are the words a data search needs.
        Falling back to the raw objective when the spec is empty, because a
        weak query beats no query.
        """
        parts = [
            str(getattr(req, "target_domain", "") or ""),
            str(getattr(req, "entity_type", "") or ""),
            str(getattr(req, "temporal_window", "") or ""),
        ]
        parts = [p for p in parts if p and not _states_its_own_absence(p)]
        query = " ".join(parts).strip()
        return query or objective

    @classmethod
    def _acquire_sources(
        cls, project_id: str, req: DatasetRequirements, objective: str
    ) -> list[str]:
        """Fetch real published files for this specification.

        Never raises: acquisition is best-effort, and a project with no sources
        must still reach the `DatasetSourcingError` below with its requirements
        attached — that error is what tells the user exactly what to supply.
        """
        try:
            from app.engines import acquire
        except Exception:  # pragma: no cover - acquisition unavailable
            logger.warning("acquisition unavailable", exc_info=True)
            return []
        query = cls.search_query(req, objective)
        try:
            verified, failed = acquire.find_all(query, project_id)
        except Exception:  # pragma: no cover - transport
            logger.warning("acquisition failed for %r", query, exc_info=True)
            return []
        logger.info(
            "acquisition for %r: %d verified, %d failed", query, len(verified), len(failed)
        )
        return [getattr(c, "url", "") for c in verified]

    @staticmethod
    def _normalise(name: str) -> str:
        """A column name reduced to its letters, for comparing specs to reality.

        A spec says `revenue_amount`; a file has `Revenue Amount`, `revenue`, or
        `amount_revenue`. Exact matching would report every one of those as
        missing and the coverage figure would be noise.
        """
        return re.sub(r"[^a-z0-9]+", "", str(name).lower())

    @classmethod
    def _requirement_coverage(
        cls, req: DatasetRequirements, df: pd.DataFrame
    ) -> tuple[list[str], list[str]]:
        """Which required features the built dataset carries, and which it does not.

        MEASURED before this existed: asked to explain revenue per region over
        time, the engine derived `region_id`, `region_name`, `date_or_timestamp`
        and `revenue_amount`, built a dataset with NONE of them, and reported
        success. The specification was computed and then used only as
        decoration in the lineage.

        Matching is deliberately generous — normalised, then containment either
        way — because the alternative is a coverage figure that is mostly false
        negatives, which nobody would trust and everybody would ignore. A
        generous match that occasionally over-credits is still the difference
        between "4 of 4 missing" and silence.
        """
        wanted = [str(f) for f in (getattr(req, "required_features", None) or [])]
        if not wanted:
            return [], []
        have = {cls._normalise(c): str(c) for c in df.columns}
        satisfied, unsatisfied = [], []
        for feature in wanted:
            norm = cls._normalise(feature)
            hit = norm in have or any(
                norm and (norm in existing or existing in norm) for existing in have
            )
            (satisfied if hit else unsatisfied).append(feature)
        return satisfied, unsatisfied

    @classmethod
    def _combine_safely(
        cls, frames: list[tuple[Path, pd.DataFrame]]
    ) -> tuple[pd.DataFrame, list[str], list[EntityResolutionRecord]]:
        """Combine sources through `dataset_combine`, which refuses a fan-out.

        MEASURED on the version this replaces: two files sharing a `region`
        column that was NOT unique on the right produced

            input  revenue total 300.0  (2 rows)
            output revenue total 700.0  (5 rows)

        and the lineage recorded "2 -> 5 rows" as if that were a fact about the
        data. `data_engine.join` has refused exactly this since it was written
        — "a bigger, wrong frame that every downstream statistic is computed
        over" — and this module had its own merge that checked nothing and
        joined on whichever column name the two files happened to share first.

        A source left out with its reason attached is strictly better than a
        frame whose totals are wrong in a way no profile would reveal.
        """
        from app.engines import dataset_combine

        result = dataset_combine.combine(frames)
        transformations = [str(d) for d in result.decisions]
        resolutions = [
            EntityResolutionRecord(
                raw_entity=d.source,
                canonical_entity=frames[0][0].name,
                matched_sources=[frames[0][0].name, d.source],
                join_key=d.key,
            )
            for d in result.decisions if d.action == "join"
        ]
        return result.frame, transformations, resolutions

    @classmethod
    def _combine(
        cls, frames: list[tuple[Path, pd.DataFrame]]
    ) -> tuple[pd.DataFrame, list[str], list[EntityResolutionRecord]]:
        """Combine sources, recording only joins that actually happened."""
        transformations: list[str] = []
        resolutions: list[EntityResolutionRecord] = []

        if len(frames) == 1:
            path, df = frames[0]
            transformations.append(f"Loaded single source '{path.name}' ({len(df)} rows, {len(df.columns)} columns)")
            return df.copy(), transformations, resolutions

        base_path, base = frames[0]
        base = base.copy()
        transformations.append(f"Base source '{base_path.name}' ({len(base)} rows, {len(base.columns)} columns)")

        for path, df in frames[1:]:
            shared = [c for c in base.columns if c in df.columns]
            if shared:
                key = shared[0]
                before = len(base)
                base = base.merge(df, on=key, how="left", suffixes=("", f"__{path.stem}"))
                transformations.append(
                    f"Left-joined '{path.name}' on shared key '{key}' "
                    f"({before} -> {len(base)} rows; join keys shared: {shared})"
                )
                resolutions.append(
                    EntityResolutionRecord(
                        raw_entity=path.name,
                        canonical_entity=base_path.name,
                        matched_sources=[base_path.name, path.name],
                        join_key=key,
                    )
                )
            else:
                before = len(base)
                base = pd.concat([base, df], ignore_index=True, sort=False)
                transformations.append(
                    f"Concatenated '{path.name}' (no shared column with base; "
                    f"{before} -> {len(base)} rows, union of columns)"
                )
        return base, transformations, resolutions

    @classmethod
    def _clean_and_validate(cls, df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], list[str]]:
        """Apply cleaning steps and record what was measured, not what was hoped."""
        transformations: list[str] = []
        validations: list[str] = []
        out = df.copy()

        original_cols = list(out.columns)
        out.columns = [re.sub(r"[^0-9a-zA-Z]+", "_", str(c)).strip("_").lower() for c in out.columns]
        renamed = sum(1 for a, b in zip(original_cols, out.columns) if str(a) != b)
        if renamed:
            transformations.append(f"Normalised {renamed} column name(s) to snake_case")

        empty_cols = [c for c in out.columns if out[c].isna().all()]
        if empty_cols:
            out = out.drop(columns=empty_cols)
            transformations.append(f"Dropped {len(empty_cols)} all-null column(s): {empty_cols}")

        dup_count = int(out.duplicated().sum())
        if dup_count:
            out = out.drop_duplicates().reset_index(drop=True)
            transformations.append(f"Removed {dup_count} exact duplicate row(s)")
        validations.append(f"Duplicate rows found: {dup_count}")

        constant_cols = [c for c in out.columns if out[c].nunique(dropna=True) <= 1]
        if constant_cols:
            validations.append(f"Zero-variance columns (no predictive signal): {constant_cols}")

        null_rates = {
            c: round(float(out[c].isna().mean()) * 100, 2)
            for c in out.columns
            if out[c].isna().any()
        }
        if null_rates:
            worst = sorted(null_rates.items(), key=lambda kv: -kv[1])[:10]
            validations.append("Null density %: " + ", ".join(f"{c}={v}" for c, v in worst))
        else:
            validations.append("Null density: no nulls present")

        # Genuine leakage screen: a numeric column almost perfectly correlated with
        # another is a candidate duplicate/derived target, not proof of leakage.
        numeric = out.select_dtypes(include="number")
        if numeric.shape[1] >= 2:
            corr = numeric.corr(numeric_only=True).abs()
            flagged = []
            cols = list(corr.columns)
            for i, a in enumerate(cols):
                for b in cols[i + 1:]:
                    val = corr.loc[a, b]
                    if pd.notna(val) and val > 0.999:
                        flagged.append(f"{a}~{b}")
            validations.append(
                f"Near-perfect numeric correlations (possible leakage/duplication): {flagged}"
                if flagged else
                "Near-perfect numeric correlations: none detected"
            )
        else:
            validations.append("Leakage screen: skipped (fewer than 2 numeric columns)")

        return out, transformations, validations

    @classmethod
    def _render_lineage_md(cls, objective: str, report: DatasetLineageReport) -> str:
        active = describe_active_model()
        lines = [
            f"# Dataset Lineage — {report.dataset_name}",
            "",
            f"**Objective:** {objective}",
            f"**Built:** {report.created_at}",
            f"**Records:** {report.total_records}  |  **Columns:** {report.total_columns}",
            f"**Requirements derived via:** {report.requirements.derivation_method if report.requirements else 'n/a'}",
            f"**Reasoning model:** {active.get('provider')}/{active.get('model')}"
            + ("  _(mock — no model reasoning performed)_" if active.get("is_mock") else ""),
            "",
            "## Sources",
        ]
        for s in report.sources:
            status = f" — **READ FAILED:** {s.read_error}" if s.read_error else ""
            lines.append(f"- `{s.name}` ({s.source_type}) — {s.records_extracted} records{status}")
            if s.citation_url:
                lines.append(f"  - path: `{s.citation_url}`")

        lines += ["", "## Transformations applied"]
        lines += [f"{i}. {t}" for i, t in enumerate(report.transformations, 1)] or ["_none_"]

        lines += ["", "## Validation results"]
        lines += [f"- {v}" for v in report.validations] or ["_none_"]

        if report.entity_resolutions:
            lines += ["", "## Joins"]
            for r in report.entity_resolutions:
                lines.append(f"- `{r.raw_entity}` -> `{r.canonical_entity}` on `{r.join_key}`")

        lines += [
            "",
            "---",
            "_Every figure above is measured from the produced dataset. "
            "Labrynn does not generate observations; all records originate from the listed sources._",
        ]
        return "\n".join(lines)
