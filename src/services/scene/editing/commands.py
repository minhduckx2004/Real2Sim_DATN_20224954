"""Backend SceneIR edit operations owned by EX-SCENE."""

import math
from dataclasses import dataclass

from src.models.contracts.artifacts import ProductArtifactRef
from src.models.contracts.coordinates import Transform
from src.models.contracts.scene import ObjectPhysics, SceneIR, SceneObject, SceneObjectOrigin, SceneObjectState
from src.services.scene.publisher import with_scene_checksum


def move_object(scene: SceneIR, object_id: str, transform: Transform) -> SceneIR:
    """Create a new revision with one object's canonical transform changed."""
    target = _find_object(scene, object_id)
    if transform.local_frame != target.local_frame:
        raise ValueError("edit transform local_frame must match SceneObject.local_frame")
    updated = target.model_copy(update={"transform": transform}, deep=True)
    return _replace_object(scene, updated, "move")


def rename_object(scene: SceneIR, object_id: str, name: str) -> SceneIR:
    """Create a new revision with a renamed object."""
    if not name.strip():
        raise ValueError("object name cannot be empty")
    updated = _find_object(scene, object_id).model_copy(update={"name": name.strip()}, deep=True)
    return _replace_object(scene, updated, "rename")


def set_object_active(scene: SceneIR, object_id: str, active: bool) -> SceneIR:
    """Hide/show or logically delete an object from active consumers."""
    updated = _find_object(scene, object_id).model_copy(update={"active": active}, deep=True)
    operation = "show" if active else "delete"
    return _replace_object(scene, updated, operation)


def confirm_object(scene: SceneIR, object_id: str) -> SceneIR:
    """Người dùng xác nhận ứng viên là vật thể thật: CONFIRMED và active cho mô phỏng."""
    target = _find_object(scene, object_id)
    review = {**target.provenance, "review": "CONFIRMED"}
    updated = target.model_copy(
        update={"state": SceneObjectState.CONFIRMED, "active": True, "provenance": review}, deep=True
    )
    return _replace_object(scene, updated, "confirm")


def ignore_object(scene: SceneIR, object_id: str) -> SceneIR:
    """Loại ứng viên: SceneIR chỉ có CANDIDATE/CONFIRMED nên giữ CANDIDATE, tắt active, ghi IGNORED.

    Không xoá khỏi revision để còn audit và khôi phục (PRD: confirm/ignore/correct là metric vận hành).
    """
    target = _find_object(scene, object_id)
    if target.state == SceneObjectState.CONFIRMED:
        raise ValueError("vật thể đã xác nhận; ẩn/xoá thay vì loại ứng viên")
    review = {**target.provenance, "review": "IGNORED"}
    updated = target.model_copy(update={"active": False, "provenance": review}, deep=True)
    return _replace_object(scene, updated, "ignore")


def merge_objects(scene: SceneIR, primary_id: str, secondary_id: str) -> SceneIR:
    """Keep the primary object and mark the secondary as merged for audit/recovery."""
    if primary_id == secondary_id:
        raise ValueError("cannot merge an object into itself")
    primary = _find_object(scene, primary_id)
    secondary = _find_object(scene, secondary_id)
    merged_ids = primary.provenance.get("merged_object_ids", [])
    if not isinstance(merged_ids, list):
        merged_ids = []
    primary_provenance = {
        **primary.provenance,
        "merged_object_ids": [*merged_ids, secondary_id],
        "merge_note": "secondary object disabled; geometry artifacts are not rewritten",
    }
    secondary_provenance = {**secondary.provenance, "review": "MERGED", "merged_into": primary_id}
    updated_primary = primary.model_copy(update={"active": True, "provenance": primary_provenance}, deep=True)
    updated_secondary = secondary.model_copy(update={"active": False, "provenance": secondary_provenance}, deep=True)
    return _replace_objects(
        scene,
        [
            updated_primary if item.id == primary_id else updated_secondary if item.id == secondary_id else item
            for item in scene.objects
        ],
        "merge",
    )


def delete_object(scene: SceneIR, object_id: str) -> SceneIR:
    """Xoá vật khỏi scene.

    Vật người dùng thêm bị gỡ hẳn. Vật tái dựng giữ lại trong revision (audit, khôi phục) nhưng tắt
    active và ghi `review=DELETED` — khác "ẩn" ở chỗ UI xếp nó vào nhóm đã xoá, không hiện trong scene.
    """
    target = _find_object(scene, object_id)
    if target.origin == SceneObjectOrigin.USER_ADDED:
        return _replace_objects(scene, [item for item in scene.objects if item.id != object_id], "delete")
    review = {**target.provenance, "review": "DELETED"}
    updated = target.model_copy(update={"active": False, "provenance": review}, deep=True)
    return _replace_object(scene, updated, "delete")


def restore_object(scene: SceneIR, object_id: str) -> SceneIR:
    """Đưa vật đã xoá/loại trở lại trạng thái trước đó (ứng viên chờ xác nhận, hoặc đã xác nhận + active)."""
    target = _find_object(scene, object_id)
    provenance = {key: value for key, value in target.provenance.items() if key != "review"}
    confirmed = target.state == SceneObjectState.CONFIRMED
    if confirmed:
        provenance["review"] = "CONFIRMED"
    updated = target.model_copy(update={"active": confirmed, "provenance": provenance}, deep=True)
    return _replace_object(scene, updated, "restore")


def duplicate_object(scene: SceneIR, object_id: str, new_id: str, offset_xyz: tuple[float, float, float]) -> SceneIR:
    """Nhân bản một vật (dùng chung visual/geometry bất biến) và đặt lệch `offset_xyz` mét."""
    if new_id in {item.id for item in scene.objects}:
        raise ValueError(f"duplicate SceneObject.id in SceneIR: {new_id}")
    source = _find_object(scene, object_id)
    translation = tuple(
        value + delta for value, delta in zip(source.transform.translation_xyz, offset_xyz, strict=True)
    )
    transform = source.transform.model_copy(update={"local_frame": new_id, "translation_xyz": translation})
    collider = source.collider
    if collider is not None:
        collider = collider.model_copy(
            update={
                "collider_id": f"{new_id}-collider",
                "local_transform": collider.local_transform.model_copy(
                    update={"parent_frame": new_id, "local_frame": f"{new_id}-collider"}
                ),
            }
        )
    copy = SceneObject.model_validate(
        {
            **source.model_dump(),
            "id": new_id,
            "name": f"{source.name} (bản sao)",
            "local_frame": new_id,
            "transform": transform.model_dump(),
            "collider": collider.model_dump() if collider else None,
            "state": SceneObjectState.CONFIRMED,
            "active": True,
            "provenance": {**source.provenance, "review": "CONFIRMED", "duplicated_from": object_id},
        }
    )
    return _replace_objects(scene, [*scene.objects, copy], "duplicate")


def set_object_semantics(
    scene: SceneIR, object_id: str, semantic_class: str | None, physics: ObjectPhysics | None
) -> SceneIR:
    """Gán nhãn lớp và thuộc tính vật lý (người dùng xác nhận; hệ thống chỉ gợi ý)."""
    label = semantic_class.strip() if semantic_class else None
    updated = _find_object(scene, object_id).model_copy(
        update={"semantic_class": label or None, "physics": physics}, deep=True
    )
    return _replace_object(scene, updated, "label")


def add_primitive_object(scene: SceneIR, command: "PrimitiveObjectCommand") -> SceneIR:
    """Add a user-defined primitive object with explicit metric dimensions."""
    if command.object_id in {item.id for item in scene.objects}:
        raise ValueError(f"duplicate SceneObject.id in SceneIR: {command.object_id}")
    _require_dimensions(command.dimensions_xyz_m)
    added = _primitive_object(command)
    return _replace_objects(scene, [*scene.objects, added], "add_primitive")


def add_asset_object(scene: SceneIR, command: "AssetObjectCommand") -> SceneIR:
    """Add a catalog asset with an immutable asset ref and explicit metric size."""
    if command.object_id in {item.id for item in scene.objects}:
        raise ValueError(f"duplicate SceneObject.id in SceneIR: {command.object_id}")
    _require_dimensions(command.size_xyz_m)
    added = _asset_object(command)
    return _replace_objects(scene, [*scene.objects, added], "add_asset")


def _find_object(scene: SceneIR, object_id: str) -> SceneObject:
    for item in scene.objects:
        if item.id == object_id:
            return item
    raise ValueError(f"unknown SceneObject.id: {object_id}")


def _replace_object(scene: SceneIR, updated: SceneObject, operation: str) -> SceneIR:
    objects = [updated if item.id == updated.id else item for item in scene.objects]
    return _replace_objects(scene, objects, operation)


def _replace_objects(scene: SceneIR, objects: list[SceneObject], operation: str) -> SceneIR:
    provenance = {**scene.provenance, "last_scene_operation": operation, "invalidates_validation": True}
    changed = scene.model_copy(update={"objects": objects, "provenance": provenance}, deep=True)
    return with_scene_checksum(changed)


def _primitive_object(command: "PrimitiveObjectCommand") -> SceneObject:
    name = _require_name(command.name)
    return SceneObject(
        id=command.object_id,
        name=name,
        state=SceneObjectState.CONFIRMED,
        origin=SceneObjectOrigin.USER_ADDED,
        active=True,
        local_frame=command.object_id,
        transform=command.transform,
        geometry_ref=command.geometry_ref,
        asset_ref=command.asset_ref,
        primitive_dimensions_xyz_m=command.dimensions_xyz_m,
        semantic_class=command.semantic_class,
        physics=command.physics,
        provenance={"origin": "user_added", "operation": "add_primitive", **(command.provenance or {})},
    )


def _asset_object(command: "AssetObjectCommand") -> SceneObject:
    name = _require_name(command.name)
    return SceneObject(
        id=command.object_id,
        name=name,
        state=SceneObjectState.CONFIRMED,
        origin=SceneObjectOrigin.USER_ADDED,
        active=True,
        local_frame=command.object_id,
        transform=command.transform,
        geometry_ref=command.geometry_ref,
        asset_ref=command.asset_ref,
        primitive_dimensions_xyz_m=command.size_xyz_m,
        semantic_class=command.semantic_class,
        physics=command.physics,
        provenance={"origin": "user_added", "operation": "add_asset", **(command.provenance or {})},
    )


def _require_name(name: str) -> str:
    stripped = name.strip()
    if not stripped:
        raise ValueError("object name cannot be empty")
    return stripped


def _require_dimensions(dimensions_xyz_m: tuple[float, float, float]) -> None:
    if len(dimensions_xyz_m) != 3 or any(not math.isfinite(value) or value <= 0 for value in dimensions_xyz_m):
        raise ValueError("object dimensions must be positive finite meters")


@dataclass(frozen=True)
class PrimitiveObjectCommand:
    """Command object keeps add_primitive_object within the parameter budget."""

    object_id: str
    name: str
    transform: Transform
    geometry_ref: ProductArtifactRef
    dimensions_xyz_m: tuple[float, float, float]
    asset_ref: ProductArtifactRef | None = None
    semantic_class: str | None = None
    physics: ObjectPhysics | None = None
    provenance: dict | None = None


@dataclass(frozen=True)
class AssetObjectCommand:
    """Command for adding a user-selected asset with explicit metric sizing."""

    object_id: str
    name: str
    transform: Transform
    geometry_ref: ProductArtifactRef
    asset_ref: ProductArtifactRef
    size_xyz_m: tuple[float, float, float]
    semantic_class: str | None = None
    physics: ObjectPhysics | None = None
    provenance: dict | None = None
