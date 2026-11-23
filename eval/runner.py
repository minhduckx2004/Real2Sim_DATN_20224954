"""SIM-09 `evaluation-runner run`: chạy protocol đánh giá trên prediction đã đóng băng, tách khỏi simulation worker.

    python -m eval.runner ev-path --validation-report validation_report.json \\
        --candidate candidate_package.json --labels path_labels.json --reference path_labels.ref.json \\
        --out evaluation_report.json

`--labels` là nhãn tham chiếu evaluation-only ({"pair_id": "CLEAR" | "BLOCKED"}); `--reference` là ArtifactRef của
đúng file nhãn đó (data_class ground_truth/evaluation_only) và checksum phải khớp byte file.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from eval.path.ev_path import evaluate_paths
from src.models.contracts.artifacts import ArtifactRef
from src.models.contracts.validation import CandidatePackage, ObservedPathResult, ValidationReport


def run_ev_path(validation_report: Path, candidate: Path, labels: Path, reference: Path) -> str:
    """Trả EvaluationReport dạng JSON; nhãn không khớp ref thì từ chối."""
    ref = ArtifactRef.model_validate_json(reference.read_bytes())
    raw = labels.read_bytes()
    if "sha256:" + hashlib.sha256(raw).hexdigest() != ref.artifact_checksum:
        raise ValueError("file nhãn không khớp artifact_checksum của reference")
    expected = {pair_id: ObservedPathResult(label) for pair_id, label in json.loads(raw).items()}
    report = evaluate_paths(
        ValidationReport.model_validate_json(validation_report.read_bytes()),
        CandidatePackage.model_validate_json(candidate.read_bytes()),
        expected,
        ref,
    )
    return report.model_dump_json(indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evaluation-runner", description="EX-SIM evaluation runner (SIM-09).")
    protocols = parser.add_subparsers(dest="protocol", required=True)
    ev_path = protocols.add_parser("ev-path", help="EV-PATH: CLEAR/BLOCKED quan sát so với nhãn tham chiếu.")
    for name in ("--validation-report", "--candidate", "--labels", "--reference", "--out"):
        ev_path.add_argument(name, type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        payload = run_ev_path(args.validation_report, args.candidate, args.labels, args.reference)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "FAILED", "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2
    args.out.write_text(payload, encoding="utf-8")
    print(json.dumps({"status": "SUCCEEDED", "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
