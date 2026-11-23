"""SIM-09 `simulation-worker validate`: gói mô phỏng của Product → Isaac (process riêng) → ValidationReport.

    python -m src.services.simulation.worker validate --package job-rev-simulation.zip --out validation_report.json \\
        [--pairs pairs.json] [--steps 240] [--isaac-python <isaac>/python.sh]

Worker này không đọc dữ liệu đánh giá (evaluation-only); EV-PATH chạy ở `eval/runner.py` với quyền riêng.
Không có Isaac (thiếu `--isaac-python`/`ISAAC_PYTHON`, process lỗi, không ghi kết quả) thì mọi check là ERROR và
`environment_versions.isaac_sim` bắt đầu bằng UNVERIFIED — report không bao giờ PASS khi Isaac chưa chạy.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.models.contracts.validation import (
    CandidatePackage,
    ObservedPathResult,
    PathResult,
    RuleResult,
    ValidationCheck,
    ValidationReport,
)
from src.services.simulation.validation.report import build_validation_report

VALIDATOR_VERSION = "real2sim-isaac-validator-1.0"
REQUIRED_CHECKS = ("ISAAC_LOAD", "PHYSICS_STEP", "OBJECT_SETTLE")
ISAAC_SCRIPT = Path(__file__).resolve().parent / "isaac" / "validator.py"
ISAAC_TIMEOUT_S = 1800

#: (usd, pairs file | None, steps, observations out) → chạy Isaac; trả mô tả lỗi nếu không chạy được.
IsaacRunner = Callable[[Path, Path | None, int, Path], str | None]


def isaac_subprocess(isaac_python: str | None) -> IsaacRunner:
    """Chạy `isaac/validator.py` bằng Python của Isaac trong process riêng (tách driver/dependency khỏi worker)."""

    def run(usd: Path, pairs: Path | None, steps: int, out: Path) -> str | None:
        if not isaac_python:
            return "không có Isaac Sim: đặt --isaac-python hoặc ISAAC_PYTHON tới python.sh của Isaac"
        command = [isaac_python, str(ISAAC_SCRIPT), "--usd", str(usd), "--out", str(out), "--steps", str(steps)]
        if pairs is not None:
            command += ["--pairs", str(pairs)]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=ISAAC_TIMEOUT_S, check=False)
        except (OSError, subprocess.TimeoutExpired) as error:
            return f"không chạy được Isaac: {type(error).__name__}: {error}"
        if not out.is_file():
            tail = (completed.stderr or completed.stdout).strip().splitlines()[-3:]
            return f"Isaac thoát mã {completed.returncode} và không ghi kết quả: {' | '.join(tail)}"
        return None

    return run


def _extract(package: Path, workdir: Path) -> CandidatePackage:
    """Giải nén gói và kiểm `scene.usda` đúng byte của candidate (không chạy nhầm gói khác)."""
    with zipfile.ZipFile(package) as archive:
        for name in archive.namelist():
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"đường dẫn không an toàn trong gói: {name}")
        archive.extractall(workdir)
    candidate = CandidatePackage.model_validate_json((workdir / "candidate_package.json").read_bytes())
    digest = "sha256:" + hashlib.sha256((workdir / "scene.usda").read_bytes()).hexdigest()
    if digest != candidate.entrypoint_usd.artifact_checksum:
        raise ValueError("scene.usda không khớp entrypoint của candidate_package.json")
    return candidate


def _observed(raw: dict[str, Any], pair_ids: list[str], failure: str | None) -> tuple[dict, list, list]:
    """Quan sát → checks/paths; check bắt buộc hoặc cặp không có kết quả thì ghi ERROR (không im lặng bỏ qua)."""
    checks = {item["check_id"]: item for item in raw.get("checks", [])}
    paths = {item["pair_id"]: item for item in raw.get("path_results", [])}
    reason = failure or "Isaac không chạy tới kiểm tra này"
    for check_id in REQUIRED_CHECKS:
        checks.setdefault(check_id, {"check_id": check_id, "result": "ERROR", "message": reason})
    for pair_id in pair_ids:
        paths.setdefault(pair_id, {"pair_id": pair_id, "result": "ERROR", "message": reason})
    versions = raw.get("environment_versions") or {}
    if failure or not versions.get("isaac_sim"):
        versions = {**versions, "isaac_sim": f"UNVERIFIED ({failure or 'Isaac không báo phiên bản'})"[:200]}
    check_models = [
        ValidationCheck(
            check_id=c["check_id"], result=RuleResult(c["result"]), evidence_refs=[], message=c.get("message")
        )
        for c in checks.values()
    ]
    path_models = [
        PathResult(
            pair_id=p["pair_id"], result=ObservedPathResult(p["result"]), evidence_refs=[], message=p.get("message")
        )
        for p in paths.values()
        if p["pair_id"] in pair_ids
    ]
    return versions, check_models, path_models


def validate_package(package: Path, pairs: Path | None, steps: int, run_isaac: IsaacRunner) -> ValidationReport:
    """Một lần validation trên đúng candidate trong gói."""
    pair_ids = [item["pair_id"] for item in json.loads(pairs.read_text(encoding="utf-8"))] if pairs else []
    with tempfile.TemporaryDirectory(prefix="r2s-sim-") as tmp:
        workdir = Path(tmp)
        candidate = _extract(package, workdir)
        out = workdir / "observations.json"
        failure = run_isaac(workdir / "scene.usda", pairs, steps, out)
        raw = json.loads(out.read_text(encoding="utf-8")) if failure is None else {}
    versions, checks, paths = _observed(raw, pair_ids, failure)
    return build_validation_report(candidate, VALIDATOR_VERSION, versions, checks, paths, REQUIRED_CHECKS, pair_ids)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="simulation-worker", description="EX-SIM simulation worker (SIM-09).")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="Chạy Isaac validation trên gói mô phỏng của Product.")
    validate.add_argument("--package", type=Path, required=True, help="zip tải từ /simulation-package/download")
    validate.add_argument("--out", type=Path, required=True)
    validate.add_argument("--pairs", type=Path, help='JSON [{"pair_id","start_xyz","goal_xyz","radius_m"}]')
    validate.add_argument("--steps", type=int, default=240)
    validate.add_argument("--isaac-python", default=os.environ.get("ISAAC_PYTHON"))
    args = parser.parse_args(argv)

    try:
        report = validate_package(args.package, args.pairs, args.steps, isaac_subprocess(args.isaac_python))
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(json.dumps({"status": "FAILED", "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False))
        return 2
    args.out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "status": "SUCCEEDED",
                "overall_result": report.overall_result,
                "candidate_checksum": report.candidate_checksum,
                "report_checksum": report.report_checksum,
                "isaac_sim": report.environment_versions.get("isaac_sim"),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
