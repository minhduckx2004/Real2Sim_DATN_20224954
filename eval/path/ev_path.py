"""SIM-08 EV-PATH: so CLEAR/BLOCKED quan sát trong Isaac với nhãn tham chiếu đã khóa.

Nhãn tham chiếu là evaluation-only; chỉ evaluator đọc, không quay lại ValidationReport hay runtime.
"""

from src.models.contracts.artifacts import ArtifactDataClass, ArtifactRef, Checksum, Identifier
from src.models.contracts.identity import canonical_content_checksum
from src.models.contracts.validation import (
    CandidatePackage,
    EvaluationReport,
    EvaluationSubjectType,
    ObservedPathResult,
    PathEvaluationComparison,
    ValidationReport,
)
from src.services.simulation.validation.report import verify_validation_report

PROTOCOL_ID = "EV-PATH"
SCHEMA_VERSION = "1.0"
REFERENCE_CLASSES = frozenset({ArtifactDataClass.GROUND_TRUTH, ArtifactDataClass.EVALUATION_ONLY})


def path_metrics(comparisons: list[PathEvaluationComparison]) -> dict[str, float | int | None]:
    """Lớp dương là BLOCKED; unsafe false-clear = quan sát CLEAR trong khi tham chiếu BLOCKED."""
    blocked = [c for c in comparisons if c.expected_result == ObservedPathResult.BLOCKED]
    tp = sum(c.observed_result == ObservedPathResult.BLOCKED for c in blocked)
    fp = sum(
        c.observed_result == ObservedPathResult.BLOCKED and c.expected_result == ObservedPathResult.CLEAR
        for c in comparisons
    )
    fn = len(blocked) - tp
    false_clear = sum(c.observed_result == ObservedPathResult.CLEAR for c in blocked)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = None
    if precision is not None and recall is not None:
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "pair_count": len(comparisons),
        "agreement_rate": sum(c.agreement for c in comparisons) / len(comparisons),
        "observed_error_count": sum(c.observed_result == ObservedPathResult.ERROR for c in comparisons),
        "unsafe_false_clear_count": false_clear,
        "unsafe_false_clear_rate": false_clear / len(blocked) if blocked else None,
        "blocked_precision": precision,
        "blocked_recall": recall,
        "blocked_f1": f1,
    }


def evaluate_paths(
    report: ValidationReport,
    candidate: CandidatePackage,
    expected: dict[Identifier, ObservedPathResult],
    reference: ArtifactRef,
    split_manifest_checksum: Checksum | None = None,
) -> EvaluationReport:
    """Tạo EvaluationReport EV-PATH gắn với candidate đã validation."""
    verify_validation_report(report, candidate)
    if reference.data_class not in REFERENCE_CLASSES:
        raise ValueError(f"tham chiếu EV-PATH phải là ground_truth/evaluation_only, nhận {reference.data_class}")
    if any(label == ObservedPathResult.ERROR for label in expected.values()):
        raise ValueError("nhãn tham chiếu chỉ được là CLEAR hoặc BLOCKED")
    observed = {item.pair_id: item.result for item in report.path_results}
    if not observed:
        raise ValueError("ValidationReport không có path_results để đánh giá")
    if set(observed) != set(expected):
        raise ValueError(
            f"cặp Start-Goal không khớp; thiếu nhãn {sorted(set(observed) - set(expected))}, "
            f"thừa nhãn {sorted(set(expected) - set(observed))}"
        )

    comparisons = [
        PathEvaluationComparison(
            pair_id=pair_id,
            observed_result=observed[pair_id],
            expected_result=expected[pair_id],
            agreement=observed[pair_id] == expected[pair_id],
        )
        for pair_id in sorted(observed)
    ]
    unsealed = EvaluationReport(
        schema_version=SCHEMA_VERSION,
        subject_type=EvaluationSubjectType.CANDIDATE_PACKAGE,
        subject_id=candidate.candidate_manifest.candidate_id,
        subject_checksum=candidate.candidate_checksum,
        evaluation_protocol_id=PROTOCOL_ID,
        split_manifest_checksum=split_manifest_checksum,
        references_used=[reference],
        preprocessing_dependencies=[],
        metrics=[{"protocol": PROTOCOL_ID, **path_metrics(comparisons)}],
        path_comparisons=comparisons,
        report_checksum="sha256:" + "0" * 64,
    )
    return unsealed.model_copy(update={"report_checksum": canonical_content_checksum(unsealed, "report_checksum")})
