# SCENE-10 — Scene Worker Entrypoint

## 1. Metadata

| Field | Value |
|---|---|
| Track | `EX-SCENE` |
| Priority | `P0` |
| Status | `VALIDATING` |
| Owner | Đức |
| Target milestone | `M2` |

## 2. Goal

Expose stable worker/CLI to transform ReconstructionBundle into SceneIR with explicit status/errors/artifacts.

## 3. Why This Task Exists

PRODUCT orchestration must call a track boundary, not scene internals.

Source anchors: [Track Guide](../../../TRACK_IMPLEMENTATION_GUIDE.md), [Contract](../../../TEAM_EXECUTION_CONTRACT.md), [PRD](../../../../PRD.md), [Integration Playbook](../../../INTEGRATION_PLAYBOOK.md), [Architecture](../../../../../ARCHITECTURE.md).

## 4. Dependencies

- SCENE-09 publication path.
- JobManifest/stage lifecycle and artifact resolver.

## 5. Input Contract

- ReconstructionBundle ref, JobManifest and versioned scene config.

Manual evaluation annotations không được feed vào prediction/object creation.

## 6. Output Contract

- Published SceneIR and stage record/error.
- Stable command/interface for PRODUCT-08.

Published artifacts phải có version/checksum/provenance và resolvable refs.

## 7. Code Ownership

Create/modify trong:

- `src/services/scene/`
- `tests/test_scene/`

Không sửa reconstruction, simulation hoặc product implementation. Shared contract change cần producer + consumers review.

## 8. Tool / Repository Strategy

`SELF-CODE` wrapper around extraction/association/confirmation/decomposition publication stages.

Giữ research repos ở mức reference/adapter đã được phê duyệt; không thay project architecture.

## 9. Implementation Plan

Assignee điền files/sequence/failure handling sau khi inspect repository. Không đổi task scope hoặc authority gate.

## 10. Tests

- CLI/config/error unit tests.
- Failed stage cannot publish success negative test.
- Fixture worker smoke and PRODUCT dispatch contract test.

Tách mock/fixture proof khỏi real model/artifact handoff proof.

## 11. Definition of Done

- [x] Stable command runs without manual path edits.
- [x] SUCCEEDED requires valid SceneIR checksum/refs.
- [x] Failure reports exact stage/retryability and preserves prior attempt provenance.
- [x] Focused tests, applicable handoff proof và evidence/limitations được ghi.

## 12. Result / Evidence

Implemented worker boundary in `src/services/scene/worker.py`. The function and
CLI accept a published `ReconstructionBundle` ref plus artifact root, run the
deterministic EX-SCENE path, publish `SceneIR`, and return structured success or
stage-bound `ExecutionError`.

Evidence on 2026-10-11:

- `python -m pytest --noconftest tests/test_scene/test_scene_rush_pipeline.py -q`: 10 passed.
- Success requires a valid logical `SceneIR` checksum and a resolvable byte artifact ref.
- Failure test verifies a bad bundle ref reports `ST-OBJECT-EXTRACT` and does not publish success.

Expected evidence:

- Example command/log.
- Success and controlled failure JobManifest records.
- PRODUCT dispatch proof.

