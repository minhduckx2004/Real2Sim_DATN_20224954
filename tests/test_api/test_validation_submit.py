"""SIM-09 → PRODUCT: report của simulation worker vào đúng gói hiện tại, một lần, không ghi đè."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tests.test_orchestration.test_review_workflow import _packaged, _report


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    from src.api import auth
    from src.api.studio import deps
    from src.main import app

    registry, job, candidate = _packaged(tmp_path)
    monkeypatch.setattr(deps, "get_project_registry", lambda: registry)
    monkeypatch.setattr(auth, "current_user", lambda request: None)
    return SimpleNamespace(
        client=TestClient(app), url=f"/api/v1/jobs/{job.job_id}/validation-report", candidate=candidate
    )


def test_worker_report_moves_package_to_review(setup: SimpleNamespace) -> None:
    report = _report(setup.candidate)
    response = setup.client.post(setup.url, json=report.model_dump(mode="json"))

    assert response.status_code == 200
    body = response.json()
    assert body["record"]["status"] == "READY_FOR_REVIEW"
    assert body["record"]["validation_report_checksum"] == report.report_checksum
    assert setup.client.post(setup.url, json=report.model_dump(mode="json")).status_code == 409


def test_report_for_other_candidate_or_tampered_is_rejected(setup: SimpleNamespace) -> None:
    other = _report("sha256:" + "ab" * 32)
    assert setup.client.post(setup.url, json=other.model_dump(mode="json")).status_code == 409

    tampered = _report(setup.candidate).model_dump(mode="json")
    tampered["overall_result"] = "FAIL"
    assert setup.client.post(setup.url, json=tampered).status_code == 422
