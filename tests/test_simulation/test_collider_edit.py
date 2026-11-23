"""SIM-02A: chỉ collider hợp lệ được lưu, mỗi lần sửa tạo revision mới và làm stale kết quả cũ."""

import json
import math
from pathlib import Path

import pytest

from src.models.contracts.identity import verify_content_checksum
from src.models.contracts.scene import ColliderType, SceneIR
from src.models.contracts.validation import RuleResult
from src.services.simulation.colliders.edit import ColliderEdit, ColliderEditError, apply_collider_edit
from src.services.simulation.preflight.engine import run_preflight

FIXTURE_PATH = Path(__file__).parents[2] / "fixtures" / "scene_ir" / "scene.json"
OBJECT_ID = "object-pallet-001"
QUARTER_TURN_Z = (0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4))


@pytest.fixture
def scene() -> SceneIR:
    return SceneIR.model_validate(json.loads(FIXTURE_PATH.read_text(encoding="utf-8")))


def test_valid_resize_creates_new_revision_and_marks_old_one_stale(scene: SceneIR) -> None:
    """Sửa hợp lệ phải tạo revision mới; candidate/report của revision cũ không còn khớp checksum."""
    result = apply_collider_edit(scene, ColliderEdit(object_id=OBJECT_ID, dimensions_xyz_m=(1.2, 0.8, 0.5)))

    edited = result.scene
    collider = next(item for item in edited.objects if item.id == OBJECT_ID).collider
    assert collider is not None
    assert collider.dimensions_xyz_m == (1.2, 0.8, 0.5)
    assert edited.scene_revision == "rev-002"
    assert edited.provenance["previous_revision"] == "rev-001"
    assert edited.provenance["invalidates_validation"] is True
    assert result.invalidated_scene_revision == scene.scene_revision
    assert result.invalidated_scene_ir_checksum == scene.scene_ir_checksum
    assert edited.scene_ir_checksum != scene.scene_ir_checksum
    verify_content_checksum(edited, "scene_ir_checksum")


def test_rotating_requires_obb_not_aabb(scene: SceneIR) -> None:
    """AABB xoay là collider sai nghĩa; đổi sang OBB thì được chấp nhận."""
    with pytest.raises(ColliderEditError) as error:
        apply_collider_edit(scene, ColliderEdit(object_id=OBJECT_ID, rotation_xyzw=QUARTER_TURN_Z))
    assert error.value.field == "rotation_xyzw"

    result = apply_collider_edit(
        scene, ColliderEdit(object_id=OBJECT_ID, collider_type=ColliderType.OBB, rotation_xyzw=QUARTER_TURN_Z)
    )
    collider = next(item for item in result.scene.objects if item.id == OBJECT_ID).collider
    assert collider is not None and collider.collider_type == ColliderType.OBB


@pytest.mark.parametrize(
    ("edit", "field"),
    [
        ({"dimensions_xyz_m": (0.0, 1.0, 1.0)}, "dimensions_xyz_m"),
        ({"dimensions_xyz_m": (-1.0, 1.0, 1.0)}, "dimensions_xyz_m"),
        ({"dimensions_xyz_m": (math.inf, 1.0, 1.0)}, "dimensions_xyz_m"),
        ({"dimensions_xyz_m": (math.nan, 1.0, 1.0)}, "dimensions_xyz_m"),
        ({"offset_xyz": (0.0, math.nan, 0.0)}, "offset_xyz"),
        ({"rotation_xyzw": (0.0, 0.0, 0.0, 2.0)}, "rotation_xyzw"),
        ({"parameters": {"friction": math.inf}}, "parameters.friction"),
        ({"parameters": {"nested": {"a": 1}}}, "parameters.nested"),
        ({"object_id": "object-missing"}, "object_id"),
    ],
)
def test_invalid_edit_is_rejected_with_field(scene: SceneIR, edit: dict[str, object], field: str) -> None:
    """Sửa sai không tạo revision và báo đúng trường để PRODUCT hiển thị."""
    payload = {"object_id": OBJECT_ID, **edit}
    with pytest.raises(ColliderEditError) as error:
        apply_collider_edit(scene, ColliderEdit.model_validate(payload))
    assert error.value.field == field


def test_mesh_type_without_geometry_ref_is_rejected(scene: SceneIR) -> None:
    """Đổi sang collider dạng lưới cần geometry_ref; không có thì không cho lưu."""
    objects = [
        item.model_copy(update={"collider": item.collider.model_copy(update={"geometry_ref": None})})
        if item.id == OBJECT_ID and item.collider is not None
        else item
        for item in scene.objects
    ]
    stripped = scene.model_copy(update={"objects": objects})
    with pytest.raises(ColliderEditError) as error:
        apply_collider_edit(stripped, ColliderEdit(object_id=OBJECT_ID, collider_type=ColliderType.CONVEX_HULL))
    assert error.value.field == "collider_type"


def test_edited_revision_passes_preflight(scene: SceneIR) -> None:
    """Edit → revision mới → preflight: collider đã sửa vẫn đi tiếp được tới candidate build."""
    result = apply_collider_edit(
        scene, ColliderEdit(object_id=OBJECT_ID, dimensions_xyz_m=(1.1, 1.1, 0.9), offset_xyz=(0.0, 0.0, 0.05))
    )
    report = run_preflight(result.scene)
    assert report.blocking_result == RuleResult.PASS
