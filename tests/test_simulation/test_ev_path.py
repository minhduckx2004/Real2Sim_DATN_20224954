"""SIM-08 EV-PATH: báo đúng unsafe false-clear và chỉ chạy trên report/candidate/tham chiếu hợp lệ."""

import json
from pathlib import Path

import pytest

from eval.path.ev_path import evaluate_paths
from src.models.contracts.artifacts import ArtifactRef
from src.models.contracts.identity import verify_content_checksum
from src.models.contracts.validation import (
    CandidatePackage,
    EvaluationSubjectType,
    ObservedPathResult,
    PathResult,
    RuleResult,
    ValidationCheck,
    ValidationReport,
)
from src.services.simulation.validation.report import build_validation_report

FIXTURES = Path(__file__).parents[2] / "fixtures"
CLEAR, BLOCKED, ERROR = ObservedPathResult.CLEAR, ObservedPathResult.BLOCKED, ObservedPathResult.ERROR
OBSERVED = {"p1": CLEAR, "p2": CLEAR, "p3": BLOCKED, "p4": BLOCKED}


def _json(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def candidate() -> CandidatePackage:
    return CandidatePackage.model_validate(_json("candidate/candidate_package.json"))


@pytest.fixture
def reference() -> ArtifactRef:
    return ArtifactRef.model_validate(_json("evaluation/ground_truth_ref.json"))


def _report(candidate: CandidatePackage, observed: dict[str, ObservedPathResult]) -> ValidationReport:
    checks = [ValidationCheck(check_id="ISAAC_LOAD", result=RuleResult.PASS, evidence_refs=[])]
    paths = [PathResult(pair_id=pid, result=result, evidence_refs=[]) for pid, result in observed.items()]
    return build_validation_report(candidate, "v-test", {}, checks, paths, ["ISAAC_LOAD"], list(observed))


def test_unsafe_false_clear_is_counted(candidate: CandidatePackage, reference: ArtifactRef) -> None:
    """Một đường thật bị chặn nhưng sim báo CLEAR là lỗi nguy hiểm nhất; phải hiện trong metric."""
    expected = {"p1": CLEAR, "p2": BLOCKED, "p3": BLOCKED, "p4": CLEAR}
    result = evaluate_paths(_report(candidate, OBSERVED), candidate, expected, reference)

    metrics = result.metrics[0]
    assert metrics["unsafe_false_clear_count"] == 1
    assert metrics["unsafe_false_clear_rate"] == 0.5
    assert metrics["agreement_rate"] == 0.5
    assert metrics["blocked_precision"] == 0.5 and metrics["blocked_recall"] == 0.5
    assert result.subject_type == EvaluationSubjectType.CANDIDATE_PACKAGE
    assert result.subject_checksum == candidate.candidate_checksum
    assert [c.pair_id for c in result.path_comparisons if not c.agreement] == ["p2", "p4"]
    verify_content_checksum(result, "report_checksum")


def test_perfect_agreement(candidate: CandidatePackage, reference: ArtifactRef) -> None:
    result = evaluate_paths(_report(candidate, OBSERVED), candidate, dict(OBSERVED), reference)
    metrics = result.metrics[0]
    assert metrics["agreement_rate"] == 1.0
    assert metrics["unsafe_false_clear_count"] == 0
    assert metrics["blocked_f1"] == 1.0


def test_observed_error_is_disagreement(candidate: CandidatePackage, reference: ArtifactRef) -> None:
    observed = {**OBSERVED, "p3": ERROR}
    result = evaluate_paths(_report(candidate, observed), candidate, dict(OBSERVED), reference)
    assert result.metrics[0]["observed_error_count"] == 1
    assert result.metrics[0]["agreement_rate"] == 0.75


def test_product_ref_cannot_be_reference(candidate: CandidatePackage, reference: ArtifactRef) -> None:
    derived = reference.model_copy(update={"data_class": "derived"})
    with pytest.raises(ValueError, match="ground_truth"):
        evaluate_paths(_report(candidate, OBSERVED), candidate, dict(OBSERVED), derived)


def test_wrong_candidate_or_pairs_are_rejected(candidate: CandidatePackage, reference: ArtifactRef) -> None:
    report = _report(candidate, OBSERVED)
    other = candidate.model_copy(update={"candidate_checksum": "sha256:" + "e" * 64})
    with pytest.raises(ValueError, match="candidate"):
        evaluate_paths(report, other, dict(OBSERVED), reference)
    with pytest.raises(ValueError, match="cặp Start-Goal"):
        evaluate_paths(report, candidate, {"p1": CLEAR}, reference)
    with pytest.raises(ValueError, match="CLEAR hoặc BLOCKED"):
        evaluate_paths(report, candidate, {**OBSERVED, "p1": ERROR}, reference)
