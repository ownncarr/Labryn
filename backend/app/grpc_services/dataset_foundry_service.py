import asyncio
import json
import os
from pathlib import Path
import pandas as pd
import grpc

from app.engines.dataset_synthesis_engine import DatasetSourcingError, DatasetSynthesisEngine
from app.grpc_gen.labrynn.common.v1 import common_pb2
from app.grpc_gen.labrynn.dataset_foundry.v1 import dataset_foundry_pb2, dataset_foundry_pb2_grpc


class DatasetFoundryGrpcService(dataset_foundry_pb2_grpc.DatasetFoundryServiceServicer):
    """gRPC Service implementation of the Labrynn Data Foundry Engine."""

    async def AnalyzeRequirements(
        self,
        request: dataset_foundry_pb2.AnalyzeRequirementsRequest,
        context,
    ) -> dataset_foundry_pb2.AnalyzeRequirementsResponse:
        req = DatasetSynthesisEngine.analyze_requirements(request.research_objective)

        return dataset_foundry_pb2.AnalyzeRequirementsResponse(
            target_domain=req.target_domain,
            entity_type=req.entity_type,
            temporal_window=req.temporal_window,
            granularity=req.granularity,
            required_features=req.required_features,
            derived_metrics=req.derived_metrics,
            validation_criteria=req.validation_criteria,
        )

    async def SynthesizeDataset(
        self,
        request: dataset_foundry_pb2.SynthesizeDatasetRequest,
        context,
    ) -> dataset_foundry_pb2.SynthesizeDatasetResponse:
        loop = asyncio.get_running_loop()
        project_id = request.project_id or "default-project"

        try:
            result = await loop.run_in_executor(
                None,
                lambda: DatasetSynthesisEngine.synthesize_dataset(
                    objective=request.research_objective,
                    project_id=project_id,
                ),
            )
        except DatasetSourcingError as e:
            # The foundry builds from real sources only. Surface that as a
            # precondition failure rather than fabricating a response.
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(e))
            return dataset_foundry_pb2.SynthesizeDatasetResponse()

        sources_proto = [
            dataset_foundry_pb2.InformationSourceProto(
                name=s.name,
                url=s.citation_url or "",
                source_type=s.source_type,
                # authority_score is None unless something actually scored the
                # source; emit 0.0 rather than inventing a level.
                authority_level=float(s.authority_score or 0.0),
                citation_format="",
                entities_harvested=int(s.records_extracted),
            )
            for s in result.lineage.sources
        ]

        entities_proto = [
            dataset_foundry_pb2.EntityResolutionProto(
                raw_identifier=e.raw_entity,
                canonical_name=e.canonical_entity,
                ticker=e.ticker or "",
                exchange="",
                sector="",
                confidence=0.0,
            )
            for e in result.lineage.entity_resolutions
        ]

        col_names = [c.name for c in result.profile.columns]

        return dataset_foundry_pb2.SynthesizeDatasetResponse(
            dataset_id=f"ds-{result.profile.fileName.split('.')[0]}",
            file_path=result.csvFilePath,
            row_count=result.profile.rowCount,
            column_count=result.profile.columnCount,
            column_names=col_names,
            sources=sources_proto,
            entities_resolved=entities_proto,
            lineage_report_path=result.lineageFilePath,
            provenance=common_pb2.ProvenanceMetadata(
                source_engine="DataFoundryEngine",
                session_id=project_id,
                created_at=result.lineage.created_at,
                source_urls=[s.citation_url for s in result.lineage.sources if s.citation_url],
                tags={
                    "requirements_derivation": (
                        result.lineage.requirements.derivation_method
                        if result.lineage.requirements else "unspecified"
                    ),
                    "validations_run": str(len(result.lineage.validations)),
                },
            ),
        )

    async def StreamDatasetRecords(
        self,
        request: dataset_foundry_pb2.StreamDatasetRequest,
        context,
    ):
        """Streams dataset records in batches of JSON rows over HTTP/2."""
        batch_size = request.batch_size if request.batch_size > 0 else 50
        
        # Look for the dataset file across the workspace (project data dirs
        # included), matching the requested id only. Falling back to "any recent
        # CSV" would stream a DIFFERENT dataset under the requested id, which is
        # worse than returning nothing.
        from app.config import settings

        csv_candidates = sorted(
            settings.WORKSPACE_ROOT.rglob(f"*{request.dataset_id}*.csv")
        ) if request.dataset_id else []

        if not csv_candidates:
            context.set_code(grpc.StatusCode.NOT_FOUND)
            context.set_details(
                f"Dataset '{request.dataset_id}' not found in workspace. "
                "No substitute dataset will be streamed."
            )
            return

        csv_file = csv_candidates[0]
        df = pd.read_csv(csv_file)
        total_rows = len(df)
        total_batches = (total_rows + batch_size - 1) // batch_size

        for i in range(total_batches):
            batch_df = df.iloc[i * batch_size : (i + 1) * batch_size]
            json_rows = [row.to_json() for _, row in batch_df.iterrows()]
            is_last = (i == total_batches - 1)

            yield dataset_foundry_pb2.DatasetRecordBatch(
                batch_index=i,
                total_batches=total_batches,
                json_rows=json_rows,
                is_last_batch=is_last,
            )
            await asyncio.sleep(0.01)
