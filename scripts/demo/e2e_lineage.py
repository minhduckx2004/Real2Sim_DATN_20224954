"""PRODUCT-12: kiểm một job đã phát hành đi hết một lineage và ghi bằng chứng checksum.

Chạy trên máy chạy Studio, cùng `.env`/Settings với API (đọc registry và artifact store thật):

    python -m scripts.demo.e2e_lineage --job-id job-abc --out data/demo/evidence/job-abc-lineage.json

Kiểm: job manifest → SceneIR revision hiện tại → gói mô phỏng → ValidationReport (Isaac thật) → ApprovalRecord
APPROVE → ReleaseManifest, cùng một candidate/report/input. Mã thoát 0 khi mọi mắt xích khớp, 1 khi có lỗi
(danh sách lỗi nằm trong file bằng chứng). Không đọc dữ liệu evaluation-only.
"""

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.models.contracts.release import ApprovalDecision, SceneRevisionStatus
from src.models.contracts.validation import RuleResult
from src.services.orchestration.projects.registry import ProjectRegistry, get_project_registry
from src.services.orchestration.review.workflow import review_state


def collect(registry: ProjectRegistry, job_id: str) -> dict[str, Any]:
    """Bằng chứng lineage + danh sách mắt xích bị đứt (rỗng nghĩa là đi hết một lineage)."""
    job = registry.get_job(job_id)
    state = review_state(registry, job_id)
    problems: list[str] = list(state.blockers)
    package, report, approval, release = state.package, state.validation, state.approval, state.release
    candidate = package.candidate if package else None

    if state.record.status != SceneRevisionStatus.RELEASED:
        problems.append(f"revision {state.record.scene_revision} đang {state.record.status}, chưa RELEASED")
    if report is not None:
        if report.overall_result != RuleResult.PASS:
            problems.append(f"validation {report.overall_result}")
        if not state.isaac_runtime_proof:
            problems.append("ValidationReport không có bằng chứng chạy Isaac thật (isaac_sim UNVERIFIED/thiếu)")
    if approval is not None and approval.decision != ApprovalDecision.APPROVE:
        problems.append(f"quyết định là {approval.decision}")
    if release is not None and candidate is not None and report is not None:
        expected = {
            "candidate_checksum": candidate.candidate_checksum,
            "validation_report_checksum": report.report_checksum,
            "input_manifest_checksum": job.input_manifest_checksum,
            "job_manifest_checksum": job.job_manifest_checksum,
        }
        for field, value in expected.items():
            if getattr(release, field) != value:
                problems.append(f"ReleaseManifest.{field} không khớp lineage")
        if approval is not None and release.approval_record.record_checksum != approval.record_checksum:
            problems.append("ReleaseManifest.approval_record không khớp ApprovalRecord")

    return {
        "job_id": job_id,
        "collected_at": datetime.now(UTC).isoformat(),
        "complete": not problems,
        "problems": problems,
        "lineage": {
            "input_manifest_checksum": job.input_manifest_checksum,
            "job_manifest_checksum": job.job_manifest_checksum,
            "scene_revision": state.record.scene_revision,
            "scene_ir_checksum": state.record.scene_ir_checksum,
            "candidate_checksum": candidate.candidate_checksum if candidate else None,
            "preflight_report_checksum": package.preflight.report_checksum if package else None,
            "validation_report_checksum": report.report_checksum if report else None,
            "validator_version": report.validator_version if report else None,
            "environment_versions": report.environment_versions if report else None,
            "approval_record_checksum": approval.record_checksum if approval else None,
            "release_manifest_checksum": release.release_manifest_checksum if release else None,
            "release_archive_uri": state.release_archive.artifact_uri if state.release_archive else None,
        },
        "release_inventory": [item.model_dump(mode="json") for item in release.artifact_inventory] if release else [],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kiểm lineage E2E của một job đã phát hành (PRODUCT-12).")
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        print(f"{args.out} đã tồn tại; không ghi đè bằng chứng cũ", file=sys.stderr)
        return 2
    evidence = collect(get_project_registry(), args.job_id)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"complete": evidence["complete"], "problems": evidence["problems"]}, ensure_ascii=False))
    return 0 if evidence["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
