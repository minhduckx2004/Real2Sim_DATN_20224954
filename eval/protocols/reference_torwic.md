# Đối chứng trên TorWIC: `recon_pose`, `metric_scale`, `recon_geometry`

**Câu hỏi:** scene dựng từ một video của TorWIC đúng tới đâu so với ground truth của dataset.

**Ranh giới dữ liệu:** `traj_gt.txt` và `groundtruth_map.ply` là evaluation-only (DATASET_PLAYBOOK). Evaluator đọc job
đã chạy xong qua registry của deployment; không có đường nào đưa ground truth vào runtime sản phẩm.

**Ghép frame:** frame `i` của video là ảnh `start + i` của traversal (video demo ghép từ ảnh liên tiếp). Truyền đúng
`--start` của video; sai thì ATE tăng vọt.

## Chạy

Cần biến môi trường của deployment (`DATABASE_URL`, `ARTIFACT_ROOT`, … như API đang dùng) để đọc job.

```bash
python -m eval.pose.trajectory_error --job <job-id> --traversal "<dataset>/Aisle_CW" \
    --calibration "<dataset>/calibrations.txt" --start <start> --label <nhãn> --out-dir eval/results
python -m eval.geometry.surface_error --job <job-id> --traversal "<dataset>/Aisle_CW" \
    --calibration "<dataset>/calibrations.txt" --map "<dataset>/groundtruth_map.ply" --start <start> \
    --label <nhãn> --out-dir eval/results
```

Mỗi lệnh ghi bản ghi theo job (`artifact://jobs/<job>/benchmark/<mã>/attempt-<n>.json`, Studio hiện lượt mới nhất) và
một dòng vào `eval/results/<mã>/<nhãn>.jsonl`.

## Chỉ số

| Mã | Chỉ số | Cách tính |
| --- | --- | --- |
| `recon_pose` | ATE (RMSE, trung vị, p90, lớn nhất; mét) | Khớp đồng dạng tâm camera của job vào ground truth, đo khoảng cách còn lại |
| `recon_pose` | RPE dịch chuyển (mét), RPE góc quay (độ) | Giữa hai frame đã đăng ký liên tiếp, sau khi đưa về hệ ground truth |
| `metric_scale` | Sai số tỉ lệ (%) | `1/scale − 1` của phép đồng dạng pose hệ mét → ground truth; âm = scene nhỏ hơn thật |
| `metric_scale` | ATE khớp cứng (mét) | Như ATE nhưng không cho đổi tỉ lệ |
| `recon_geometry` | Accuracy, completeness, Chamfer (mét) | Tâm Gaussian có độ đục ≥ 0,5 ↔ bản đồ chuẩn, trong 8 m quanh đường camera |
| `recon_geometry` | Precision / Recall / F-score ở 5 cm và 10 cm | Tỉ lệ điểm có khoảng cách dưới ngưỡng, hai chiều |

### Sai số của đề xuất tỉ lệ tự động

```bash
python -m eval.pose.scale_proposal_error --job <job-id> --traversal "<dataset>/Aisle_CW" \
    --calibration "<dataset>/calibrations.txt" --start <start> --label <nhãn> --out-dir eval/results [--create]
```

So `MetricProposal` của job (MoGe-2 cho job chỉ có video) với tỉ lệ thật = hệ số đồng dạng pose SfM → ground truth.
`--create` chạy đúng bước đề xuất của sản phẩm cho job cũ chưa có đề xuất. Bản ghi theo job dùng mã
`metric_scale_proposal`; dòng tổng hợp nằm trong `eval/results/metric_scale/<nhãn>.jsonl` với `subject:
automatic_proposal`.

## Đọc số cho đúng

- Job dựng từ **gói LiDAR có quỹ đạo ground truth** đã dùng chính quỹ đạo này (`job_used_this_trajectory: true`):
  `recon_pose` và `metric_scale` khi đó đo mức bám quỹ đạo, không phải độ chính xác độc lập. Muốn số độc lập, chấm job
  chỉ có video của cùng đoạn.
- `metric_scale` của scene đã xác nhận ghi `distance_source` và `scale_is_independent`: nguồn `lidar_demo` (số đo lấy
  từ LiDAR qua căn chỉnh quỹ đạo ground truth) cho sai số 0% theo định nghĩa, không phải bằng chứng độc lập.
- Completeness và recall là cận dưới: bản đồ chuẩn có cả chỗ camera không nhìn thấy.
- Mọi số hình học đã gồm sai số của phép khớp (`alignment_rms_m`) và mật độ bản đồ (`reference_spacing_p50_m`).
- Chưa có ngưỡng đạt/không đạt nào được chấp nhận cho các chỉ số này; Studio chỉ hiện số.

## Kết quả đã đo

`aisle-cw-100-lidar-job-local` — job `job-101e9b56344c` (Aisle_CW frame 100–599, 100 frame, Brush ở mức preview trên
máy local, dựng bám quỹ đạo ground truth): ATE 13,2 cm (RMSE), RPE 3,5 cm và 0,55° (trung vị), sai số tỉ lệ 0,00%
(không độc lập); bề mặt lệch bản đồ chuẩn 14,6 cm (trung vị), precision 32,9% và recall 2,3% ở 10 cm với 8.056 điểm.
Recall thấp chủ yếu vì bản 3DGS mức preview thưa; cần chấm lại trên lượt train đủ bước.


`aisle-cw-200-demo-local` — hai job chỉ có video `job-ac2bfd924cc6` và `job-1bb733ae40ad` (cùng video Aisle_CW frame
100–299, 50 frame đăng ký, Brush mức preview trên máy local; video này chứa frame held-out của benchmark split nên là
số liệu demo, không phải số liệu benchmark):

| Chỉ số | job-ac2bfd924cc6 | job-1bb733ae40ad |
| --- | --- | --- |
| ATE (RMSE / trung vị / lớn nhất) | 6,8 / 4,4 / 20,5 cm | 6,8 / 4,4 / 20,4 cm |
| RPE dịch chuyển / góc quay (trung vị) | 3,6 cm / 0,56° | 3,6 cm / 0,56° |
| Sai số đề xuất tỉ lệ tự động (MoGe-2) | −0,24% | −0,11% |
| Bề mặt lệch bản đồ chuẩn (trung vị) | 15,7 cm | 17,3 cm |
| Precision / recall ở 10 cm | 26,0% / 0,8% | 21,9% / 1,5% |

Đối chiếu độc lập: ATE 6,8 cm và tỉ lệ thật 1,2062 m/đơn vị SfM của `job-ac2bfd924cc6` trùng số đã ghi ở REC-09
(`scripts/torwic/align_sfm_to_world.py`). Sai số tỉ lệ của scene đã xác nhận ở hai job này là 0,00% nhưng **không độc
lập** (job-ac2 lấy số đo từ LiDAR; job-1bb khai `user_measured` nhưng số đo cho ra đúng tỉ lệ của quỹ đạo tới 6 chữ số —
INFERENCE: số đo lấy từ luồng điểm mẫu). Sai số đề xuất MoGe-2 mới là số độc lập; mới có một video nên chưa đủ để
đặt ngưỡng.

`aisle-cw-273-laptop-local` — job chỉ có video `job-402de84c8354` (Aisle_CW, 273 ảnh camera trái lấy cách 4 từ 1.092
ảnh, video 4 fps; COLMAP 4.2.1 + Brush 0.3.0 đủ 30.000 bước trên laptop RTX 3050 4 GB). Video chứa cả frame held-out của
benchmark split nên đây là số liệu demo, không phải benchmark. Frame `i` của video là ảnh `4i` của traversal: evaluator
đọc `traj_gt.txt` đã lấy cách 4 dòng (thư mục tham chiếu `Aisle_CW_stride4`, `--start 0`), không sửa code.

| Chỉ số | job-402de84c8354 |
| --- | --- |
| Frame đăng ký / chiều dài quỹ đạo | 273 / 79,9 m |
| ATE (RMSE / trung vị / lớn nhất) | 24,4 / 21,2 / 61,4 cm |
| RPE dịch chuyển / góc quay (trung vị) | 1,9 cm / 0,43° |
| Tỉ lệ thật (đồng dạng SfM → ground truth) | 2,9986 m/đơn vị SfM |
| Sai số đề xuất tỉ lệ tự động (MoGe-2, 60 ảnh) | +9,56% (đề xuất tự báo độ không chắc chắn 3,6%) |
| Bề mặt lệch bản đồ chuẩn (trung vị) | 15,9 cm |
| Precision / recall ở 10 cm | 30,1% / 7,0% |
| PSNR / SSIM ảnh giữ lại của Brush (bước 30.000) | 26,97 dB / 0,901 |

Sai số đề xuất MoGe-2 ở đoạn dài (+9,56%) lớn hơn nhiều so với hai job 50 frame ở trên (−0,24% và −0,11%) và nằm ngoài
độ không chắc chắn đề xuất tự báo: con số đó chỉ phản ánh nhiễu giữa các ảnh, không gồm sai lệch có hệ thống của mô hình.
Đề xuất vẫn cần người dùng đối chiếu bằng một số đo thật. Recall bề mặt cao hơn các lượt preview vì Brush train đủ bước.

