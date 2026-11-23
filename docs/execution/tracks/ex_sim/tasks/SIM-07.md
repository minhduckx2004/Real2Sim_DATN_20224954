# SIM-07 — Structured ValidationReport

## 1. Metadata

| Field | Value |
|---|---|
| Track | `EX-SIM` |
| Priority | `P0` |
| Status | `IN_PROGRESS` |
| Owner | Đức |
| Target milestone | `M2/M4` |

## 2. Goal

Serialize candidate-bound runtime checks and per-path observations into ValidationReport consumed directly by PRODUCT.

## 3. Why This Task Exists

A single opaque result cannot prove required load/collision/spawn/path behavior.

Source anchors: [Track Guide](../../../TRACK_IMPLEMENTATION_GUIDE.md), [Contract](../../../TEAM_EXECUTION_CONTRACT.md), [PRD](../../../../PRD.md), [Dataset Playbook](../../../../DATASET_PLAYBOOK.md), [Integration Playbook](../../../INTEGRATION_PLAYBOOK.md), [Architecture](../../../../../ARCHITECTURE.md).

## 4. Dependencies

- SIM-06 observed validation evidence.
- Normative structured `checks[]`, observed `path_results[]`, environment versions and overall result are locked.

## 5. Input Contract

- SIM-06 observed evidence and environment/validator versions.
- Candidate checksum and validation config checksum.

Evaluation-only references chỉ được đọc trong evaluator theo protocol.

## 6. Output Contract

- Structured ValidationReport with checks, path_results, overall_result and report checksum.
- Published report ref.
- `checks[].evidence_refs[]` và `path_results[].evidence_refs[]` chỉ trỏ tới
  media/log artifacts đã publish, bind đúng candidate; không thêm replay status
  field vào normative report schema.

Artifacts/reports phải bind đúng subject/candidate checksum, version và evidence refs.

## 7. Code Ownership

Create/modify trong:

- `src/services/simulation/validation/`
- `src/models/contracts/validation.py` and fixture with PRODUCT review
- `tests/test_contracts/` and `tests/test_simulation/`

Không sửa scene/product/reconstruction internals. Shared contract change cần producer + consumers review.

## 8. Tool / Repository Strategy

`SELF-CODE` against accepted shared contract; no ad-hoc result blob.

Research systems chỉ là references trừ khi change control chấp nhận runtime dependency.

## 9. Implementation Plan

- `src/services/simulation/validation/report.py`: `build_validation_report()` nhận checks/path_results
  đã quan sát, kiểm đủ check bắt buộc và đúng tập cặp Start-Goal đã cấu hình, tính
  `overall_result`, niêm phong `report_checksum`. `verify_validation_report()` cho PRODUCT kiểm
  checksum, candidate binding và `overall_result`.
- `overall_result`: check ERROR/FAIL theo `evaluate_blocking_result`; nếu check PASS mà có path
  `ERROR` thì `ERROR`; `BLOCKED` là quan sát, không phải lỗi.
- Open policy: contract §3.9 chưa khóa thứ tự FAIL/ERROR giữa checks và paths; thứ tự hiện tại
  theo fixture `failed_validation_report.json`. Danh sách `required_check_ids` chưa khóa; caller truyền vào.
- Worker SIM-09 dùng builder này cho observations của `isaac/validator.py`; Product nhận qua `/validation-report`.
- Chưa làm: evidence refs (MP4/screenshot/log), phụ thuộc capture của SIM-01/06.

## 10. Tests

- Report roundtrip/checksum/per-pair unit tests.
- Wrong candidate, missing required check and ERROR-as-PASS negative tests.
- PRODUCT direct-consumer contract test.
- Missing/corrupt replay case giữ nguyên observed validation result, loại bỏ
  invalid evidence ref và báo capture/publication issue qua boundary riêng.

Ghi rõ local/mock proof khác real Isaac/GPU/locked-acceptance proof.

## 11. Definition of Done

- [ ] Report binds exact candidate and validator/environment/config versions.
- [ ] Required checks and every configured path are structured and evidenced.
- [ ] No hidden expected label is read or serialized by ValidationReport.
- [ ] PRODUCT reads report without manual conversion.
- [ ] Available evidence refs resolve và checksum match; capture failure không
  biến `overall_result = PASS` thành `FAIL` hoặc tạo ref trỏ file không tồn tại.
- [ ] Focused tests, required real-runtime/handoff proof và evidence/limitations được ghi.

## 12. Result / Evidence

Evidence on 2026-11-23 (local/mock, chưa chạy Isaac):

- `python -m pytest tests/test_simulation/test_validation_report.py -q`: pass (roundtrip, candidate binding,
  ERROR/FAIL không thành PASS, thiếu check/cặp bị từ chối, 2 fixture hiện có qua `verify_validation_report`).
- `python -m pytest tests/test_simulation -q`: 71 passed, 1 skipped.

Expected evidence:

- ValidationReport/checksum.
- Contract/consumer test output.
- Malformed/mismatched report rejection.
- Same-candidate evidence ref resolution và missing-media diagnostic.
