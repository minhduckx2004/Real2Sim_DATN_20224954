"""PRODUCT-12 lineage: gói của Product → simulation-worker → ValidationReport → duyệt → phát hành, cùng checksum."""

import json
from pathlib import Path

from scripts.demo.e2e_lineage import collect
from src.models.contracts.release import ApprovalDecision, SceneRevisionStatus
from src.services.orchestration.review.simulation_package import current_package
from src.services.orchestration.review.workflow import decide, record_validation_report, review_state
from src.services.simulation.worker import validate_package
from tests.test_orchestration.test_review_workflow import _packaged

CHECKS = [{"check_id": c, "result": "PASS", "message": "ok"} for c in ("ISAAC_LOAD", "PHYSICS_STEP", "OBJECT_SETTLE")]


def _isaac(version: str):  # noqa: ANN202 - Isaac giả: ghi observations như isaac/validator.py
    def run(usd: Path, pairs: Path | None, steps: int, out: Path) -> str | None:
        out.write_text(json.dumps({"environment_versions": {"isaac_sim": version}, "checks": CHECKS}), encoding="utf-8")
        return None

    return run


def test_worker_report_flows_to_release_on_one_lineage(tmp_path: Path) -> None:
    registry, job, candidate = _packaged(tmp_path)
    archive = registry.runtime_resolver.require(current_package(registry, job.job_id).package_ref)

    report = validate_package(archive, None, 240, _isaac("5.0.0"))
    assert report.candidate_checksum == candidate
    record_validation_report(registry, job.job_id, report)
    assert collect(registry, job.job_id)["complete"] is False  # chưa duyệt thì chưa đi hết lineage

    released = decide(
        registry, job.job_id, "u-rev", ApprovalDecision.APPROVE, candidate, report.report_checksum, [], None
    )
    assert released.record.status == SceneRevisionStatus.RELEASED

    evidence = collect(registry, job.job_id)
    assert evidence["problems"] == [] and evidence["complete"] is True
    assert evidence["lineage"]["candidate_checksum"] == candidate
    assert evidence["lineage"]["validation_report_checksum"] == report.report_checksum
    assert evidence["lineage"]["environment_versions"]["isaac_sim"] == "5.0.0"


def test_report_without_isaac_never_completes_lineage(tmp_path: Path) -> None:
    registry, job, _ = _packaged(tmp_path)
    archive = registry.runtime_resolver.require(current_package(registry, job.job_id).package_ref)

    record_validation_report(registry, job.job_id, validate_package(archive, None, 240, lambda *_: "không có Isaac"))

    state = review_state(registry, job.job_id)
    assert state.record.status == SceneRevisionStatus.DRAFT
    problems = collect(registry, job.job_id)["problems"]
    assert any("Isaac thật" in item for item in problems)
