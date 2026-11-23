# SIM-02A — Collider Edit And Resize Validation

## 1. Metadata

| Field | Value |
|---|---|
| Track | `EX-SIM` |
| Priority | `P0` |
| Status | `VALIDATING` |
| Owner | Đức |
| Target milestone | `M2/M4` |

## 2. Goal

Validate collider type, dimensions, local transform and parameters after user edit and force a new SceneIR revision.

## 3. Why This Task Exists

P0 allows collider inspection/editing; invalid edits must not reach candidate build.

Source anchors: [Track Guide](../../../TRACK_IMPLEMENTATION_GUIDE.md), [Contract](../../../TEAM_EXECUTION_CONTRACT.md), [PRD](../../../../PRD.md), [Dataset Playbook](../../../../DATASET_PLAYBOOK.md), [Integration Playbook](../../../INTEGRATION_PLAYBOOK.md), [Architecture](../../../../../ARCHITECTURE.md).

## 4. Dependencies

- SIM-02 ColliderSpec outputs.
- Scene revision invalidation rules.
- PRODUCT-07A is UI consumer.

## 5. Input Contract

- Existing ColliderSpec, edit command and SceneIR revision.

Evaluation-only references chỉ được đọc trong evaluator theo protocol.

## 6. Output Contract

- Validated edited ColliderSpec in new SceneIR revision or deterministic validation error.
- Invalidation event for stale candidate/reports.

Artifacts/reports phải bind đúng subject/candidate checksum, version và evidence refs.

## 7. Code Ownership

Create/modify trong:

- `src/services/simulation/colliders/`
- `src/services/simulation/validation/`
- `tests/test_simulation/`

Không sửa scene/product/reconstruction internals. Shared contract change cần producer + consumers review.

## 8. Tool / Repository Strategy

`SELF-CODE` against ColliderSpec and revision contracts.

Research systems chỉ là references trừ khi change control chấp nhận runtime dependency.

## 9. Implementation Plan

- `src/services/simulation/colliders/edit.py`: `ColliderEdit` (lệnh sửa), `apply_collider_edit()`
  validate rồi tạo SceneIR revision mới qua `_build_and_seal_scene`; lỗi là `ColliderEditError`
  có `field` để PRODUCT hiển thị đúng ô nhập.
- Luật: AABB/OBB cần kích thước hữu hạn `>= MIN_COLLIDER_EXTENT_M`; AABB không được xoay;
  CONVEX_HULL/SIMPLIFIED_MESH/CONVEX_DECOMPOSITION cần `geometry_ref`; offset hữu hạn;
  quaternion chuẩn hóa; `parameters` chỉ nhận chuỗi/bool/số hữu hạn.
- Danh sách khóa `parameters` được phép chưa có authority; hiện chỉ kiểm kiểu giá trị.

## 10. Tests

- Type/dimensions/local-transform/parameter unit tests.
- Negative/zero/non-finite/unsupported edit negative tests.
- Edit→revision→preflight integration test.

Ghi rõ local/mock proof khác real Isaac/GPU/locked-acceptance proof.

## 11. Definition of Done

- [x] Only allowed collider types/parameters persist.
- [x] Every accepted edit creates new revision and invalidates stale validation/approval.
- [x] PRODUCT can display actionable errors without duplicating validation logic. (API `POST /jobs/{job_id}/scene/colliders/{object_id}` trả 422 `detail = "<field>: <lý do>"`; UI chưa nối.)
- [x] Focused tests, required real-runtime/handoff proof và evidence/limitations được ghi.

## 12. Result / Evidence

Evidence on 2026-11-23:

- `python -m pytest tests/test_simulation/test_collider_edit.py -q`: 13 passed.
- `python -m pytest tests/test_simulation -q`: 61 passed, 1 skipped.
- Edit → revision `rev-002` → `run_preflight` blocking result `PASS`.
- Giới hạn: chỉ local/mock proof; chưa có Isaac runtime proof; PRODUCT chưa nối endpoint.

Expected evidence:

- Before/after ColliderSpec/SceneIR.
- Validation/invalidation tests.
- Invalid edit examples.

