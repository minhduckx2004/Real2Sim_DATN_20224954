"""SIM-07: đóng gói kết quả quan sát từ simulator thành ValidationReport gắn đúng một candidate."""

from collections.abc import Iterable

from src.models.contracts.artifacts import Identifier
from src.models.contracts.identity import canonical_content_checksum, verify_content_checksum
from src.models.contracts.validation import (
    CandidatePackage,
    ObservedPathResult,
    PathResult,
    RuleResult,
    ValidationCheck,
    ValidationReport,
)
from src.services.simulation.preflight.engine import evaluate_blocking_result

SCHEMA_VERSION = "1.0"
PLACEHOLDER_CHECKSUM = "sha256:" + "0" * 64


def overall_result(checks: list[ValidationCheck], path_results: list[PathResult]) -> RuleResult:
    """ERROR/FAIL không bao giờ thành PASS; BLOCKED chỉ là quan sát, không phải lỗi.

    ponytail: thứ tự check trước, path ERROR sau theo fixture `failed_validation_report.json`;
    contract §3.9 chưa khóa thứ tự này.
    """
    result = evaluate_blocking_result(checks)
    if result == RuleResult.PASS and any(item.result == ObservedPathResult.ERROR for item in path_results):
        return RuleResult.ERROR
    return result


def build_validation_report(
    candidate: CandidatePackage,
    validator_version: str,
    environment_versions: dict[Identifier, str],
    checks: list[ValidationCheck],
    path_results: list[PathResult],
    required_check_ids: Iterable[Identifier],
    configured_pair_ids: Iterable[Identifier],
) -> ValidationReport:
    """Tạo report có checksum; thiếu check bắt buộc hoặc thiếu/thừa cặp Start-Goal thì raise."""
    check_ids = [item.check_id for item in checks]
    pair_ids = [item.pair_id for item in path_results]
    if len(set(check_ids)) != len(check_ids):
        raise ValueError(f"check_id bị trùng: {check_ids}")
    if len(set(pair_ids)) != len(pair_ids):
        raise ValueError(f"pair_id bị trùng: {pair_ids}")
    missing_checks = set(required_check_ids) - set(check_ids)
    if missing_checks:
        raise ValueError(f"thiếu check bắt buộc: {sorted(missing_checks)}")
    configured = set(configured_pair_ids)
    if set(pair_ids) != configured:
        raise ValueError(
            f"path_results phải đủ đúng các cặp đã cấu hình; thiếu {sorted(configured - set(pair_ids))}, "
            f"thừa {sorted(set(pair_ids) - configured)}"
        )

    unsealed = ValidationReport(
        schema_version=SCHEMA_VERSION,
        candidate_checksum=candidate.candidate_checksum,
        validator_version=validator_version,
        environment_versions=environment_versions,
        checks=checks,
        path_results=path_results,
        overall_result=overall_result(checks, path_results),
        report_checksum=PLACEHOLDER_CHECKSUM,
    )
    return unsealed.model_copy(update={"report_checksum": canonical_content_checksum(unsealed, "report_checksum")})


def verify_validation_report(report: ValidationReport, candidate: CandidatePackage) -> None:
    """Cho PRODUCT đọc trực tiếp: checksum đúng, đúng candidate, overall_result khớp checks/paths."""
    verify_content_checksum(report, "report_checksum")
    if report.candidate_checksum != candidate.candidate_checksum:
        raise ValueError("ValidationReport không gắn với candidate này")
    expected = overall_result(report.checks, report.path_results)
    if report.overall_result != expected:
        raise ValueError(f"overall_result={report.overall_result} không khớp kết quả quan sát {expected}")
