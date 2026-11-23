"""SIM-09: worker validation gắn đúng candidate, không bao giờ PASS khi Isaac chưa chạy; evaluation runner tách riêng."""

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from eval.runner import run_ev_path
from src.models.contracts.validation import RuleResult, ValidationReport
from src.services.orchestration.review.lifecycle import has_isaac_runtime_proof
from src.services.simulation.worker import main, validate_package

FIXTURES = Path(__file__).parents[2] / "fixtures"
USD = FIXTURES / "artifact_store/jobs/job-fixture-001/simulation/candidate.usda"
CANDIDATE = FIXTURES / "candidate/candidate_package.json"
PASSED = [
    {"check_id": "ISAAC_LOAD", "result": "PASS", "message": "ok"},
    {"check_id": "PHYSICS_STEP", "result": "PASS", "message": "240 bước"},
    {"check_id": "OBJECT_SETTLE", "result": "PASS", "message": "đứng yên"},
]


def _package(tmp_path: Path, usd: bytes | None = None) -> Path:
    path = tmp_path / "package.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("scene.usda", usd if usd is not None else USD.read_bytes())
        archive.writestr("candidate_package.json", CANDIDATE.read_bytes())
    return path


def _isaac(observations: dict):  # noqa: ANN202 - runner giả cho test
    def run(usd: Path, pairs: Path | None, steps: int, out: Path) -> str | None:
        assert usd.name == "scene.usda" and usd.is_file()
        out.write_text(json.dumps(observations), encoding="utf-8")
        return None

    return run


def _pairs(tmp_path: Path) -> Path:
    path = tmp_path / "pairs.json"
    pairs = [{"pair_id": pid, "start_xyz": [0, 0, 0], "goal_xyz": [3, 0, 0]} for pid in ("p1", "p2")]
    path.write_text(json.dumps(pairs), encoding="utf-8")
    return path


def test_real_isaac_observations_become_pass_report_with_runtime_proof(tmp_path: Path) -> None:
    run = _isaac({"environment_versions": {"isaac_sim": "5.0.0"}, "checks": PASSED, "path_results": []})
    report = validate_package(_package(tmp_path), None, 240, run)

    assert report.overall_result == RuleResult.PASS
    assert report.candidate_checksum == json.loads(CANDIDATE.read_text())["candidate_checksum"]
    assert has_isaac_runtime_proof(report)


def test_without_isaac_every_check_is_error_and_unverified(tmp_path: Path) -> None:
    """Máy không có Isaac không được tạo report trông như đã chạy simulator."""
    report = validate_package(_package(tmp_path), _pairs(tmp_path), 240, lambda *_: "không có Isaac Sim")

    assert report.overall_result == RuleResult.ERROR
    assert {check.result for check in report.checks} == {RuleResult.ERROR}
    assert {path.pair_id for path in report.path_results} == {"p1", "p2"}
    assert report.environment_versions["isaac_sim"].startswith("UNVERIFIED")
    assert not has_isaac_runtime_proof(report)


def test_missing_check_or_pair_result_is_error_not_skipped(tmp_path: Path) -> None:
    observations = {
        "environment_versions": {"isaac_sim": "5.0.0"},
        "checks": PASSED[:1],
        "path_results": [{"pair_id": "p1", "result": "BLOCKED", "message": "chạm kệ"}],
    }
    report = validate_package(_package(tmp_path), _pairs(tmp_path), 240, _isaac(observations))

    results = {check.check_id: check.result for check in report.checks}
    assert results == {"ISAAC_LOAD": "PASS", "PHYSICS_STEP": "ERROR", "OBJECT_SETTLE": "ERROR"}
    assert {path.pair_id: path.result for path in report.path_results} == {"p1": "BLOCKED", "p2": "ERROR"}
    assert report.overall_result == RuleResult.ERROR


def test_package_with_other_scene_bytes_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="scene.usda"):
        validate_package(_package(tmp_path, b"#usda 1.0\n"), None, 240, _isaac({}))


def test_cli_without_isaac_writes_error_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ISAAC_PYTHON", raising=False)
    out = tmp_path / "report.json"
    assert main(["validate", "--package", str(_package(tmp_path)), "--out", str(out)]) == 0
    report = ValidationReport.model_validate_json(out.read_bytes())
    assert report.overall_result == RuleResult.ERROR


def test_evaluation_runner_binds_labels_to_reference(tmp_path: Path) -> None:
    observations = {
        "environment_versions": {"isaac_sim": "5.0.0"},
        "checks": PASSED,
        "path_results": [
            {"pair_id": "p1", "result": "CLEAR", "message": ""},
            {"pair_id": "p2", "result": "CLEAR", "message": ""},
        ],
    }
    report_path = tmp_path / "validation.json"
    report_path.write_text(
        validate_package(_package(tmp_path), _pairs(tmp_path), 240, _isaac(observations)).model_dump_json(),
        encoding="utf-8",
    )
    labels = tmp_path / "labels.json"
    labels.write_bytes(json.dumps({"p1": "CLEAR", "p2": "BLOCKED"}).encode())
    reference = tmp_path / "labels.ref.json"
    ref = json.loads((FIXTURES / "evaluation/ground_truth_ref.json").read_text())
    ref["artifact_checksum"] = "sha256:" + hashlib.sha256(labels.read_bytes()).hexdigest()
    reference.write_text(json.dumps(ref), encoding="utf-8")

    result = json.loads(run_ev_path(report_path, CANDIDATE, labels, reference))
    assert result["metrics"][0]["unsafe_false_clear_count"] == 1

    labels.write_bytes(json.dumps({"p1": "CLEAR", "p2": "CLEAR"}).encode())
    with pytest.raises(ValueError, match="checksum"):
        run_ev_path(report_path, CANDIDATE, labels, reference)
