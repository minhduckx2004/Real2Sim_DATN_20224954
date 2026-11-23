"""SIM-07: ValidationReport gắn đúng candidate, đủ check/cặp đường đi, không biến ERROR thành PASS."""

import json
from pathlib import Path

import pytest

from src.models.contracts.validation import (
    CandidatePackage,
    ObservedPathResult,
    PathResult,
    RuleResult,
    ValidationCheck,
    ValidationReport,
)
from src.services.simulation.validation.report import build_validation_report, verify_validation_report

FIXTURES = Path(__file__).parents[2] / "fixtures"
REQUIRED = ["ISAAC_LOAD", "COLLISION", "SPAWN"]
PAIRS = ["pair-001", "pair-002"]


@pytest.fixture
def candidate() -> CandidatePackage:
    return CandidatePackage.model_validate(
        json.loads((FIXTURES / "candidate" / "candidate_package.json").read_text(encoding="utf-8"))
    )


def _checks(**overrides: RuleResult) -> list[ValidationCheck]:
    return [
        ValidationCheck(check_id=cid, result=overrides.get(cid, RuleResult.PASS), evidence_refs=[]) for cid in REQUIRED
    ]


def _paths(**overrides: ObservedPathResult) -> list[PathResult]:
    return [
        PathResult(pair_id=pid, result=overrides.get(pid.replace("-", "_"), ObservedPathResult.CLEAR), evidence_refs=[])
        for pid in PAIRS
    ]


def _build(candidate: CandidatePackage, checks: list[ValidationCheck], paths: list[PathResult]) -> ValidationReport:
    return build_validation_report(
        candidate, "sim-validator-test", {"isaac_sim": "UNVERIFIED"}, checks, paths, REQUIRED, PAIRS
    )


def test_report_binds_candidate_and_roundtrips(candidate: CandidatePackage) -> None:
    """PRODUCT đọc lại JSON đã publish và xác minh mà không cần chuyển đổi tay."""
    report = _build(candidate, _checks(), _paths())
    assert report.overall_result == RuleResult.PASS
    assert report.candidate_checksum == candidate.candidate_checksum

    restored = ValidationReport.model_validate_json(report.model_dump_json())
    verify_validation_report(restored, candidate)


def test_blocked_path_is_observation_not_failure(candidate: CandidatePackage) -> None:
    """BLOCKED là kết quả quan sát; expected label nằm ở EvaluationReport, không ở đây."""
    report = _build(candidate, _checks(), _paths(pair_002=ObservedPathResult.BLOCKED))
    assert report.overall_result == RuleResult.PASS


@pytest.mark.parametrize(
    ("checks", "paths", "expected"),
    [
        ({"COLLISION": RuleResult.FAIL}, {}, RuleResult.FAIL),
        ({"SPAWN": RuleResult.ERROR}, {}, RuleResult.ERROR),
        ({}, {"pair_001": ObservedPathResult.ERROR}, RuleResult.ERROR),
        ({"COLLISION": RuleResult.FAIL}, {"pair_001": ObservedPathResult.ERROR}, RuleResult.FAIL),
    ],
)
def test_error_or_fail_never_becomes_pass(
    candidate: CandidatePackage,
    checks: dict[str, RuleResult],
    paths: dict[str, ObservedPathResult],
    expected: RuleResult,
) -> None:
    report = _build(candidate, _checks(**checks), _paths(**paths))
    assert report.overall_result == expected


def test_missing_required_check_or_pair_is_rejected(candidate: CandidatePackage) -> None:
    with pytest.raises(ValueError, match="thiếu check bắt buộc"):
        _build(candidate, _checks()[:2], _paths())
    with pytest.raises(ValueError, match="path_results"):
        _build(candidate, _checks(), _paths()[:1])


def test_report_for_other_candidate_or_tampered_result_is_rejected(candidate: CandidatePackage) -> None:
    report = _build(candidate, _checks(COLLISION=RuleResult.FAIL), _paths())
    other = candidate.model_copy(update={"candidate_checksum": "sha256:" + "f" * 64})
    with pytest.raises(ValueError, match="candidate"):
        verify_validation_report(report, other)

    forged = report.model_copy(update={"overall_result": RuleResult.PASS})
    with pytest.raises(ValueError):
        verify_validation_report(forged, candidate)


@pytest.mark.parametrize("name", ["validation_report.json", "failed_validation_report.json"])
def test_existing_fixtures_pass_consumer_check(candidate: CandidatePackage, name: str) -> None:
    report = ValidationReport.model_validate(
        json.loads((FIXTURES / "validation_report" / name).read_text(encoding="utf-8"))
    )
    verify_validation_report(report, candidate)
