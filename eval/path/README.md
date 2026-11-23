# Path evaluation

Path evaluation protocols và evaluators.

- `ev_path.py`: EV-PATH (SIM-08), so CLEAR/BLOCKED quan sát trong `ValidationReport` với nhãn tham chiếu
  evaluation-only, xuất `EvaluationReport` có unsafe false-clear rate.
- `path_clearance.py`, `lidar_clearance.py`: benchmark collision mesh không chặn giả đường robot đã đi.
