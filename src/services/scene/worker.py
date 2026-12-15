"""Stable EX-SCENE worker boundary for fixture-first processing."""

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from src.models.contracts.artifacts import ArtifactDataClass, ArtifactRef, JsonObject, ProductArtifactRef
from src.models.contracts.manifests import ExecutionError, StageArtifact, StageId, StageStatus
from src.models.contracts.retryability import classify_retryability
from src.models.contracts.scene import SceneIR
from src.services.orchestration.artifacts.errors import ArtifactStoreError
from src.services.orchestration.artifacts.store import ArtifactResolver, FilesystemArtifactStore
from src.services.scene.association.baseline import associate_masks
from src.services.scene.bundle_consumer import load_reconstruction_bundle
from src.services.scene.candidates.builder import build_candidates
from src.services.scene.candidates.operations import confirm_candidate
from src.services.scene.decomposition.baseline import decompose_scene
from src.services.scene.extraction.deterministic import extract_fixture_masks
from src.services.scene.publisher import build_scene_ir, publish_scene_ir

T = TypeVar("T")


@dataclass(frozen=True)
class SceneWorkerResult:
    """Worker result with either SceneIR or structured stage error."""

    status: str
    scene_ir: SceneIR | None
    scene_ir_ref: ProductArtifactRef | None
    error: ExecutionError | None
    diagnostics: JsonObject
    stage_artifacts: tuple[StageArtifact, ...]


# Không frozen: `contextlib.contextmanager` gán `__traceback__` khi lỗi đi qua khối `with`; bản frozen biến
# lỗi thành FrozenInstanceError và mất stage lỗi. eq=False giữ so sánh và hash theo identity như mọi exception.
@dataclass(eq=False)
class SceneWorkerStageError(Exception):
    """Internal stage failure used to report the exact worker boundary."""

    stage_id: StageId
    message: str
    details: JsonObject | None = None


def run_fixture_scene_worker(reference: ArtifactRef, resolver: ArtifactResolver) -> SceneWorkerResult:
    """Run the local deterministic scene path from bundle ref to SceneIR."""
    started_at = datetime.now(UTC)
    try:
        scene_ir = _run_pipeline(reference, resolver)
        scene_ir_ref = _stage(
            StageId.SCENE_DECOMPOSE,
            lambda: publish_scene_ir(scene_ir, FilesystemArtifactStore(resolver)),
        )
    except SceneWorkerStageError as error:
        return _failed(error)
    return SceneWorkerResult(
        status="SUCCEEDED",
        scene_ir=scene_ir,
        scene_ir_ref=scene_ir_ref,
        error=None,
        diagnostics={
            "mode": "deterministic_fixture",
            "scene_ir_checksum": scene_ir.scene_ir_checksum,
            "scene_ir_artifact_checksum": scene_ir_ref.artifact_checksum,
        },
        stage_artifacts=(
            StageArtifact(
                stage_id=StageId.SCENE_DECOMPOSE,
                status=StageStatus.SUCCEEDED,
                artifact_type=scene_ir_ref.artifact_type,
                artifact_uri=scene_ir_ref.artifact_uri,
                artifact_checksum=scene_ir_ref.artifact_checksum,
                data_class=scene_ir_ref.data_class,
                started_at=started_at,
                completed_at=datetime.now(UTC),
            ),
        ),
    )


def _run_pipeline(reference: ArtifactRef, resolver: ArtifactResolver) -> SceneIR:
    view = _stage(StageId.OBJECT_EXTRACT, lambda: load_reconstruction_bundle(reference, resolver))
    mask_set = _stage(StageId.OBJECT_EXTRACT, lambda: extract_fixture_masks(view))
    groups = _stage(StageId.OBJECT_ASSOC, lambda: associate_masks(mask_set, view))
    candidates = _stage(
        StageId.OBJECT_CONFIRM,
        lambda: tuple(confirm_candidate(item, "scene-worker")[0] for item in build_candidates(groups)),
    )
    decomposition = _stage(StageId.SCENE_DECOMPOSE, lambda: decompose_scene(candidates, view))
    return _stage(StageId.SCENE_DECOMPOSE, lambda: build_scene_ir(decomposition, view))


def _stage(stage_id: StageId, action: Callable[[], T]) -> T:
    try:
        return action()
    except (ValueError, OSError, ArtifactStoreError) as error:
        details: JsonObject = {"exception_type": type(error).__name__}
        raise SceneWorkerStageError(stage_id, str(error), details) from error


def _failed(failure: SceneWorkerStageError) -> SceneWorkerResult:
    error = ExecutionError(
        error_code="SCENE_WORKER_FAILED",
        stage_id=failure.stage_id,
        human_message=failure.message,
        retryable=classify_retryability("SCENE_WORKER_FAILED", failure.details),
        details=failure.details,
    )
    return SceneWorkerResult(
        status="FAILED",
        scene_ir=None,
        scene_ir_ref=None,
        error=error,
        diagnostics={"mode": "deterministic_fixture"},
        stage_artifacts=(StageArtifact(stage_id=failure.stage_id, status=StageStatus.FAILED, error=error),),
    )


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for local worker smoke runs."""
    parser = argparse.ArgumentParser(description="Run EX-SCENE deterministic worker.")
    parser.add_argument("--artifact-root", required=True)
    parser.add_argument("--bundle-uri", required=True)
    parser.add_argument("--bundle-checksum", required=True)
    parser.add_argument("--job-id", required=True)
    args = parser.parse_args(argv)

    reference = ArtifactRef(
        artifact_type="ReconstructionBundle",
        schema_version="1.0",
        artifact_uri=args.bundle_uri,
        artifact_checksum=args.bundle_checksum,
        data_class=ArtifactDataClass.DERIVED,
        producer_stage=StageId.METRIC_CANONICALIZE,
        job_id=args.job_id,
    )
    result = run_fixture_scene_worker(reference, ArtifactResolver(Path(args.artifact_root)))
    print(
        json.dumps(
            {
                "status": result.status,
                "scene_ir_ref": result.scene_ir_ref.model_dump(mode="json") if result.scene_ir_ref else None,
                "error": result.error.model_dump(mode="json") if result.error else None,
                "diagnostics": result.diagnostics,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0 if result.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
