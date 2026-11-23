# SIM-09 — Simulation And Evaluation Worker Entrypoints

## 1. Metadata

| Field | Value |
|---|---|
| Track | `EX-SIM` |
| Priority | `P0` |
| Status | `IN_PROGRESS` |
| Owner | Đức |
| Target milestone | `M2/M3` |

## 2. Goal

Expose separate stable simulation-worker and evaluation-runner interfaces.

## 3. Why This Task Exists

Evaluation-only access must not leak into generic Isaac validation or PRODUCT prediction path.

Source anchors: [Track Guide](../../../TRACK_IMPLEMENTATION_GUIDE.md), [Contract](../../../TEAM_EXECUTION_CONTRACT.md), [PRD](../../../../PRD.md), [Dataset Playbook](../../../../DATASET_PLAYBOOK.md), [Integration Playbook](../../../INTEGRATION_PLAYBOOK.md), [Architecture](../../../../../ARCHITECTURE.md).

## 4. Dependencies

- SIM-06/07 product validation path.
- SIM-08 evaluator path.
- Job/artifact lifecycle contracts.

## 5. Input Contract

- `simulation-worker validate <scene-ir|candidate>` product inputs.
- `evaluation-runner run <prediction> <protocol>` controlled evaluator inputs.

Evaluation-only references chỉ được đọc trong evaluator theo protocol.

## 6. Output Contract

- Published candidate/validation artifacts and separate evaluation report/stage records.
- Stable dispatch contracts for PRODUCT-08.

Artifacts/reports phải bind đúng subject/candidate checksum, version và evidence refs.

## 7. Code Ownership

Create/modify trong:

- `src/services/simulation/`
- `eval/` entrypoints
- `tests/test_simulation/`

Không sửa scene/product/reconstruction internals. Shared contract change cần producer + consumers review.

## 8. Tool / Repository Strategy

`SELF-CODE` wrappers preserving process/data boundary and distinct permissions.

**Architecture Reference (Audit #3):**
- Candidate reference: [`zst1406217/VR-Robo`](https://github.com/zst1406217/VR-Robo) (xem chi tiết tại [`docs/execution/audits/03_vr_robo.md`](../../../audits/03_vr_robo.md)).
- Pattern tham khảo (**`ADAPT`**): Tách biệt môi trường thực thi (process isolation) giữa IsaacLab simulation worker và Gaussian renderer worker, chạy trên các container độc lập để tránh dependency/driver conflicts.

## 9. Implementation Plan

1. Thiết kế CLI wrapper riêng biệt cho `simulation-worker` (validation) và `evaluation-runner` (benchmark).
2. Áp dụng quy tắc ranh giới tiến trình (process boundary), đảm bảo worker thực thi độc lập và giao tiếp qua file artifacts/status JSON.
3. `simulation-worker validate`: `python -m src.services.simulation.worker validate --package <zip> --out report.json
   [--pairs pairs.json] [--isaac-python <isaac>/python.sh]`. Giải nén gói từ `/simulation-package/download`, kiểm
   `scene.usda` đúng `entrypoint_usd.artifact_checksum`, chạy `isaac/validator.py` trong process Isaac, đóng gói bằng
   SIM-07 `build_validation_report`. Không có Isaac → mọi check ERROR, `isaac_sim = UNVERIFIED (...)`.
4. `evaluation-runner run`: `python -m eval.runner ev-path --validation-report ... --candidate ... --labels ...
   --reference ... --out ...`; nhãn phải khớp checksum của reference. Worker validation không import `eval/`.
5. PRODUCT nhận report qua `POST /jobs/{job_id}/validation-report` (Studio, quyền Editor) → `record_validation_report`;
   ReviewPanel có ô nộp file khi gói ở `CANDIDATE_READY`. Chưa có dispatch tự động từ Product tới máy Isaac.

## 10. Tests

- CLI/config/status/error unit tests.
- Validator denied evaluation-only refs negative test.
- Worker smoke and PRODUCT dispatch contract tests.

Ghi rõ local/mock proof khác real Isaac/GPU/locked-acceptance proof.

## 11. Definition of Done

- [ ] Two entrypoints are operationally and permission-wise separate.
- [ ] Stage success requires valid outputs/checksums; retries preserve attempt provenance.
- [ ] PRODUCT can dispatch validation without evaluator credentials/data.
- [ ] Focused tests, required real-runtime/handoff proof và evidence/limitations được ghi.

## 12. Result / Evidence

Evidence on 2026-11-23 (Isaac giả lập, chưa chạy runtime thật):

- `pytest tests/test_simulation/test_simulation_worker.py`: 6 passed (PASS có runtime proof; không Isaac → ERROR +
  UNVERIFIED; check/cặp thiếu → ERROR; gói sai byte bị từ chối; CLI; evaluation runner kiểm checksum nhãn).
- `pytest tests/test_api/test_validation_submit.py`: 2 passed (report vào READY_FOR_REVIEW; nộp lại 409; sai gói 409;
  sửa nội dung 422).
- `vitest tests/review-panel.test.tsx`: 9 passed (nộp file report từ ReviewPanel).

Expected evidence:

- Example commands/logs.
- Access-boundary negative proof.
- JobManifest stage records and PRODUCT handoff.

