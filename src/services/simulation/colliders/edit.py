"""SIM-02A: kiểm tra collider sau khi người dùng sửa và tạo SceneIR revision mới."""

import math
from typing import Any

from pydantic import BaseModel

from src.models.contracts.artifacts import Checksum, Identifier
from src.models.contracts.scene import ColliderType, SceneIR
from src.services.simulation.colliders.generator import MIN_COLLIDER_EXTENT_M
from src.services.simulation.enrichment.service import _build_and_seal_scene, _resolve_next_revision

BOX_TYPES = frozenset({ColliderType.AABB, ColliderType.OBB})
IDENTITY_ROTATION = (0.0, 0.0, 0.0, 1.0)


class ColliderEditError(ValueError):
    """Sửa collider không hợp lệ; `field` cho PRODUCT hiển thị lỗi đúng ô nhập."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(f"{field}: {message}")
        self.field = field
        self.message = message


class ColliderEdit(BaseModel):
    """Lệnh sửa collider của một SceneObject; trường None giữ nguyên giá trị cũ."""

    object_id: Identifier
    collider_type: ColliderType | None = None
    dimensions_xyz_m: tuple[float, float, float] | None = None
    offset_xyz: tuple[float, float, float] | None = None
    rotation_xyzw: tuple[float, float, float, float] | None = None
    parameters: dict[str, Any] | None = None


class ColliderEditResult(BaseModel):
    """SceneIR revision mới và revision/checksum cũ mà validation/approval phải coi là stale."""

    scene: SceneIR
    invalidated_scene_revision: Identifier
    invalidated_scene_ir_checksum: Checksum


def apply_collider_edit(scene: SceneIR, edit: ColliderEdit) -> ColliderEditResult:
    """Validate lệnh sửa; hợp lệ thì trả revision mới, không thì raise ColliderEditError."""
    target = next((item for item in scene.objects if item.id == edit.object_id), None)
    if target is None:
        raise ColliderEditError("object_id", f"không có SceneObject '{edit.object_id}'")
    if target.collider is None:
        raise ColliderEditError("object_id", f"SceneObject '{edit.object_id}' chưa có collider để sửa")

    current = target.collider
    collider_type = edit.collider_type or current.collider_type
    dimensions = edit.dimensions_xyz_m or current.dimensions_xyz_m
    offset = edit.offset_xyz or current.local_transform.translation_xyz
    rotation = edit.rotation_xyzw or current.local_transform.rotation_quaternion_xyzw
    parameters = current.parameters if edit.parameters is None else edit.parameters

    if collider_type in BOX_TYPES:
        if dimensions is None:
            raise ColliderEditError("dimensions_xyz_m", f"{collider_type} cần kích thước 3 trục")
        if any(not math.isfinite(d) or d < MIN_COLLIDER_EXTENT_M for d in dimensions):
            raise ColliderEditError(
                "dimensions_xyz_m", f"mỗi cạnh phải hữu hạn và >= {MIN_COLLIDER_EXTENT_M} m, nhận {dimensions}"
            )
    elif current.geometry_ref is None:
        raise ColliderEditError("collider_type", f"{collider_type} cần geometry_ref; collider hiện tại không có")

    if any(not math.isfinite(v) for v in offset):
        raise ColliderEditError("offset_xyz", f"offset phải hữu hạn, nhận {offset}")
    if any(not math.isfinite(v) for v in rotation) or not 0.98 <= sum(v * v for v in rotation) <= 1.02:
        raise ColliderEditError("rotation_xyzw", f"quaternion phải hữu hạn và chuẩn hóa, nhận {rotation}")
    if collider_type == ColliderType.AABB and any(
        not math.isclose(a, b, abs_tol=1e-6) for a, b in zip(rotation, IDENTITY_ROTATION, strict=True)
    ):
        raise ColliderEditError("rotation_xyzw", "AABB không được xoay; đổi sang OBB nếu cần xoay")
    for key, value in parameters.items():
        if not isinstance(value, str | bool | int | float) or (isinstance(value, float) and not math.isfinite(value)):
            raise ColliderEditError(f"parameters.{key}", f"giá trị phải là chuỗi, bool hoặc số hữu hạn, nhận {value!r}")

    collider = current.model_copy(
        update={
            "collider_type": collider_type,
            "dimensions_xyz_m": dimensions,
            "local_transform": current.local_transform.model_copy(
                update={"translation_xyz": offset, "rotation_quaternion_xyzw": rotation}
            ),
            "parameters": parameters,
            "provenance": {**current.provenance, "edited_by": "user", "edit_stage": "SIM-02A"},
        }
    )
    objects = [
        item.model_copy(update={"collider": collider}) if item.id == target.id else item for item in scene.objects
    ]
    provenance = {
        **scene.provenance,
        "previous_revision": scene.scene_revision,
        "last_scene_operation": "collider_edit",
        "invalidates_validation": True,
    }
    edited = _build_and_seal_scene(
        scene, _resolve_next_revision(scene.scene_revision), scene.environment, objects, provenance
    )
    return ColliderEditResult(
        scene=edited,
        invalidated_scene_revision=scene.scene_revision,
        invalidated_scene_ir_checksum=scene.scene_ir_checksum,
    )
