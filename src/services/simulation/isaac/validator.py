"""SIM-06: kiểm tra candidate trong Isaac Sim thật. Chạy bằng Python của Isaac (`./python.sh`), không import từ repo.

    <isaac>/python.sh src/services/simulation/isaac/validator.py --usd scene.usda --out observations.json \\
        [--pairs pairs.json] [--steps 240]

Ghi `observations.json` = {"environment_versions", "checks": [...], "path_results": [...]}; worker SIM-09 đọc file
này và đóng gói thành ValidationReport. Script chỉ ghi kết quả quan sát, không đọc nhãn đánh giá.

Kiểm tra:
- ISAAC_LOAD: mở được stage USD.
- PHYSICS_STEP: chạy đủ số bước vật lý, mọi rigid body còn toạ độ hữu hạn.
- OBJECT_SETTLE: không vật động nào rơi xuyên sàn (z < -FALL_TOLERANCE_M) hoặc trôi xa hơn MAX_DRIFT_M.
- path_results: mỗi cặp Start-Goal quét một khối cầu bán kính robot dọc đoạn thẳng; chạm collider là BLOCKED.

ponytail: chưa chạy trên máy RTX nào; API Isaac (omni.physx scene query, get_rigidbody_transformation) theo tài
liệu Isaac Sim 4.x/5.x và cần SIM-01 xác nhận trên runtime đã khoá.
"""

import argparse
import json
import math
import traceback
from pathlib import Path
from typing import Any

FALL_TOLERANCE_M = 0.5
MAX_DRIFT_M = 2.0
FLOOR_CLEARANCE_M = 0.05


def _check(check_id: str, result: str, message: str) -> dict[str, str]:
    return {"check_id": check_id, "result": result, "message": message}


def _isaac_version() -> str:
    for module, attr in (("isaacsim.core.version", "get_version"), ("omni.isaac.version", "get_version")):
        try:
            version = getattr(__import__(module, fromlist=[attr]), attr)()
            return ".".join(str(part) for part in version[:3]) if isinstance(version, tuple | list) else str(version)
        except (ImportError, AttributeError):
            continue
    import omni.kit.app

    return f"kit {omni.kit.app.get_app().get_build_version()}"


def _body_positions(stage: Any, paths: list[str]) -> dict[str, tuple[float, float, float]]:
    from omni.physx import get_physx_interface
    from pxr import Usd, UsdGeom

    physx = get_physx_interface()
    positions: dict[str, tuple[float, float, float]] = {}
    for path in paths:
        pose = physx.get_rigidbody_transformation(path)
        if pose.get("ret_val"):
            positions[path] = tuple(float(v) for v in pose["position"])
            continue
        matrix = UsdGeom.Xformable(stage.GetPrimAtPath(path)).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
        positions[path] = tuple(float(v) for v in matrix.ExtractTranslation())
    return positions


def _sweep(pair: dict[str, Any]) -> dict[str, Any]:
    from omni.physx import get_physx_scene_query_interface

    radius = float(pair.get("radius_m", 0.3))
    lift = radius + FLOOR_CLEARANCE_M
    start = [float(v) for v in pair["start_xyz"]]
    goal = [float(v) for v in pair["goal_xyz"]]
    start[2] = max(start[2], lift)
    goal[2] = max(goal[2], lift)
    delta = [g - s for s, g in zip(start, goal, strict=True)]
    distance = math.sqrt(sum(d * d for d in delta))
    if distance <= 0:
        return {"pair_id": pair["pair_id"], "result": "ERROR", "message": "start trùng goal"}
    direction = [d / distance for d in delta]
    hit = get_physx_scene_query_interface().sweep_sphere_closest(radius, start, direction, distance)
    if hit.get("hit"):
        return {
            "pair_id": pair["pair_id"],
            "result": "BLOCKED",
            "message": f"chạm {hit.get('collision', '?')} sau {float(hit.get('distance', 0.0)):.2f} m",
        }
    return {"pair_id": pair["pair_id"], "result": "CLEAR", "message": f"thông {distance:.2f} m, bán kính {radius} m"}


def validate(app: Any, usd: Path, steps: int, pairs: list[dict[str, Any]]) -> dict[str, Any]:
    """Chạy các kiểm tra; lỗi của một bước được ghi thành ERROR chứ không bị bỏ qua."""
    import omni.timeline
    import omni.usd
    from pxr import UsdPhysics

    observations: dict[str, Any] = {
        "environment_versions": {"isaac_sim": _isaac_version()},
        "checks": [],
        "path_results": [],
    }
    checks = observations["checks"]
    context = omni.usd.get_context()
    if not context.open_stage(str(usd)) or context.get_stage() is None:
        checks.append(_check("ISAAC_LOAD", "ERROR", f"không mở được {usd.name}"))
        return observations
    stage = context.get_stage()
    checks.append(_check("ISAAC_LOAD", "PASS", f"mở {usd.name}, {sum(1 for _ in stage.Traverse())} prim"))
    if not any(prim.IsA(UsdPhysics.Scene) for prim in stage.Traverse()):
        UsdPhysics.Scene.Define(stage, "/physicsScene")
    bodies = [str(prim.GetPath()) for prim in stage.Traverse() if prim.HasAPI(UsdPhysics.RigidBodyAPI)]

    timeline = omni.timeline.get_timeline_interface()
    try:
        timeline.play()
        app.update()
        start = _body_positions(stage, bodies)
        for _ in range(steps):
            app.update()
        end = _body_positions(stage, bodies)
    except Exception as error:  # noqa: BLE001 - mọi lỗi runtime Isaac phải thành ERROR có thông điệp
        checks.append(_check("PHYSICS_STEP", "ERROR", f"{type(error).__name__}: {error}"))
        checks.append(_check("OBJECT_SETTLE", "ERROR", "không chạy được vật lý"))
        return observations

    broken = [path for path, xyz in end.items() if not all(math.isfinite(v) for v in xyz)]
    checks.append(
        _check("PHYSICS_STEP", "FAIL", f"toạ độ không hữu hạn: {broken}")
        if broken
        else _check("PHYSICS_STEP", "PASS", f"{steps} bước, {len(bodies)} rigid body")
    )
    fallen = [path for path, xyz in end.items() if path not in broken and xyz[2] < -FALL_TOLERANCE_M]
    drifted = [
        path
        for path, xyz in end.items()
        if path not in broken and path in start and math.dist(xyz, start[path]) > MAX_DRIFT_M
    ]
    if fallen or drifted:
        checks.append(_check("OBJECT_SETTLE", "FAIL", f"rơi xuyên sàn: {fallen}; trôi > {MAX_DRIFT_M} m: {drifted}"))
    else:
        checks.append(_check("OBJECT_SETTLE", "PASS", f"{len(bodies)} vật đứng yên trong giới hạn"))

    for pair in pairs:
        try:
            observations["path_results"].append(_sweep(pair))
        except Exception as error:  # noqa: BLE001 - lỗi truy vấn của một cặp là ERROR của cặp đó
            observations["path_results"].append(
                {"pair_id": pair.get("pair_id", "?"), "result": "ERROR", "message": f"{type(error).__name__}: {error}"}
            )
    timeline.stop()
    return observations


def main() -> int:
    parser = argparse.ArgumentParser(description="SIM-06 Isaac validation (chạy trong Python của Isaac Sim).")
    parser.add_argument("--usd", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pairs", type=Path)
    parser.add_argument("--steps", type=int, default=240)
    args = parser.parse_args()
    pairs = json.loads(args.pairs.read_text(encoding="utf-8")) if args.pairs else []

    from isaacsim import SimulationApp

    app = SimulationApp({"headless": True})
    try:
        observations = validate(app, args.usd.resolve(), args.steps, pairs)
    except Exception:  # noqa: BLE001 - ghi lỗi ra file để worker báo ERROR thay vì mất kết quả
        observations = {
            "environment_versions": {},
            "checks": [_check("ISAAC_LOAD", "ERROR", traceback.format_exc(limit=3))],
            "path_results": [],
        }
    args.out.write_text(json.dumps(observations, ensure_ascii=False, indent=2), encoding="utf-8")
    app.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
