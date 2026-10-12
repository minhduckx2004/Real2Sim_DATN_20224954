"""Lệnh review ứng viên của EX-SCENE: confirm/ignore trên SceneIR không đổi contract."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.models.contracts.identity import verify_content_checksum
from src.models.contracts.scene import SceneIR, SceneObjectState
from src.services.orchestration.scene.objects import apply_object_action
from src.services.scene.editing.commands import confirm_object, ignore_object, merge_objects

_SCENE = Path(__file__).parents[2] / "fixtures" / "scene_ir" / "scene.json"


def _candidate_scene() -> SceneIR:
    scene = SceneIR.model_validate(json.loads(_SCENE.read_text(encoding="utf-8")))
    first = scene.objects[0].model_copy(update={"state": SceneObjectState.CANDIDATE, "active": False})
    return scene.model_copy(update={"objects": [first, *scene.objects[1:]]})


def test_confirm_activates_candidate() -> None:
    scene = _candidate_scene()
    target = confirm_object(scene, scene.objects[0].id).objects[0]
    assert target.state == SceneObjectState.CONFIRMED and target.active
    assert target.provenance["review"] == "CONFIRMED"


def test_ignore_keeps_candidate_for_audit_but_inactive() -> None:
    scene = _candidate_scene()
    updated = ignore_object(scene, scene.objects[0].id)
    target = updated.objects[0]
    assert target.state == SceneObjectState.CANDIDATE and not target.active
    assert target.provenance["review"] == "IGNORED"
    assert len(updated.objects) == len(scene.objects)
    assert updated.provenance["last_scene_operation"] == "ignore"


def test_ignore_refuses_confirmed_object() -> None:
    scene = _candidate_scene()
    with pytest.raises(ValueError):
        ignore_object(scene, scene.objects[1].id)


def test_merge_keeps_primary_and_disables_secondary_for_audit() -> None:
    scene = _candidate_scene()
    primary_id = scene.objects[0].id
    secondary_id = scene.objects[1].id

    merged = merge_objects(scene, primary_id, secondary_id)
    primary = next(item for item in merged.objects if item.id == primary_id)
    secondary = next(item for item in merged.objects if item.id == secondary_id)

    assert primary.active is True
    assert primary.provenance["merged_object_ids"] == [secondary_id]
    assert secondary.active is False
    assert secondary.provenance["review"] == "MERGED"
    assert secondary.provenance["merged_into"] == primary_id
    assert merged.provenance["last_scene_operation"] == "merge"
    verify_content_checksum(merged, "scene_ir_checksum")


def test_merge_rejects_same_object() -> None:
    scene = _candidate_scene()
    with pytest.raises(ValueError, match="itself"):
        merge_objects(scene, scene.objects[0].id, scene.objects[0].id)


def test_orchestration_merge_invokes_scene_domain_without_importing_internals() -> None:
    scene = _candidate_scene()
    primary_id = scene.objects[0].id
    secondary_id = scene.objects[1].id

    class Editor:
        def current(self, job_id: str):
            return SimpleNamespace(scene=scene)

        def publish_next(self, job_id: str, expected_revision: str, updated: SceneIR, operation: str):
            return SimpleNamespace(scene=updated, operation=operation)

    result = apply_object_action(
        Editor(),
        "job-fixture-001",
        primary_id,
        "merge",
        scene.scene_revision,
        target_object_id=secondary_id,
    )

    secondary = next(item for item in result.scene.objects if item.id == secondary_id)
    assert result.operation == "merge"
    assert secondary.active is False
    assert secondary.provenance["merged_into"] == primary_id
