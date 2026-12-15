# Tutorial chạy Real2Sim Studio và kiểm tra EX-SCENE

Tài liệu này dành cho checkout `D:\VinAI\P-087` trên Windows và môi trường Linux/GPU.
File `C:\Users\minhd\Downloads\MathHub-Python-Desktop\MathHub-Python-Desktop\app.py`
không thuộc repo Real2Sim Studio và không cần để chạy project này.

## 1. Yêu cầu

### Cách Docker Compose

- Docker Desktop đang chạy Linux containers.
- Source repo tại `D:\VinAI\P-087`.
- File dữ liệu `r2s-studio-data.zip` đặt ở thư mục gốc repo nếu muốn restore demo data.
- File cấu hình `.env.studio`.

### Cách native Linux/GPU

- Python 3.12.
- Node.js/npm.
- Docker CLI cho COLMAP.
- NVIDIA GPU, driver và Vulkan nếu chạy reconstruction thật.
- Runtime trong `data/rec04_runtime` và `data/scene_runtime` nếu chạy worker GPU đầy đủ.

## 2. Chạy bằng Docker Compose trên Windows

Mở PowerShell tại thư mục repo:

```powershell
cd D:\VinAI\P-087
Copy-Item .env.studio.example .env.studio
```

Nếu máy không có NVIDIA GPU, mở `.env.studio` và chỉ dùng compose CPU:

```text
COMPOSE_FILE=docker-compose.yml
```

Chạy stack:

```powershell
docker compose --env-file .env.studio up --build -d --wait
```

Mở:

- Web Studio: http://localhost:3010
- API Swagger: http://localhost:8010/docs

Kiểm tra trạng thái:

```powershell
docker compose --env-file .env.studio ps
docker compose --env-file .env.studio logs api --tail 100
docker compose --env-file .env.studio logs web --tail 100
```

Dừng stack:

```powershell
docker compose --env-file .env.studio down
```

## 3. Chạy native trên Linux/GPU

```bash
cd /path/to/P-087
make setup
source .venv/bin/activate
cd frontend && npm ci && cd ..
make -f Makefile.studio env
make -f Makefile.studio up
```

Lệnh `up` tự chọn port trống từ `8010` cho API và `3010` cho web.
Khi chạy thành công, terminal sẽ in URL cụ thể.

Dừng stack:

```bash
make -f Makefile.studio down
```

Xem port hiện tại:

```bash
make -f Makefile.studio status
```

### Native trên Windows (laptop GPU NVIDIA, không Docker)

Đã chạy thật trên laptop RTX 3050 4 GB, 16 GB RAM: video Aisle_CW 273 frame → COLMAP → Brush 30.000 bước → preview SOG,
tổng khoảng 67 phút. Runtime scene (SAM2, gsplat, MoGe-2, usd-core) chạy được; Isaac Sim không chạy trên card 4 GB.

Công cụ REC, giải nén vào một thư mục runtime `<runtime>` ngoài repo:

| Công cụ | Bản đã chạy | Nguồn |
| --- | --- | --- |
| COLMAP | 4.2.1, có CUDA | release `colmap-x64-windows-cuda.zip` của `colmap/colmap` |
| FFmpeg | 8.1 | `ffmpeg-n8.1-latest-win64-gpl-8.1.zip` của `BtbN/FFmpeg-Builds` |
| Brush | 0.3.0 | release Windows của Brush (`brush_app.exe`) |
| splat-transform | 3.6.6 | `npm install @playcanvas/splat-transform@3.6.6` trong `<runtime>/node` |

File env: chép `scripts/gpu/studio.env.example` rồi đổi đường dẫn sang Windows. Giá trị JSON bọc nháy đơn:

```bash
DATABASE_URL=sqlite:///<runtime>/state/runtime.db
ARTIFACT_ROOT=<runtime>/state/artifacts
PRODUCT_WORKER_ROOT=<runtime>/state/workers
PRODUCT_RUNTIME_MANIFEST=<runtime>/state/runtime_manifest.json
AUTH_REQUIRED=false
REC03_COLMAP_COMMAND='["<runtime>/colmap/bin/colmap.exe"]'
REC04_BRUSH_COMMAND='["<runtime>/brush/brush_app.exe"]'
REC04_SPLAT_MODULE_PATH=<runtime>/node/node_modules/@playcanvas/splat-transform/dist/index.mjs
REC05_VOXEL_CLI=<runtime>/node/node_modules/@playcanvas/splat-transform/bin/cli.mjs
```

Chạy từ Git Bash ở thư mục repo, sau khi `source` file env (`set -a; source <file>; set +a`):

```bash
export PYTHONUTF8=1                     # không có thì output FFmpeg giải mã theo cp1252 và lỗi
export PATH="<ffmpeg>/bin:$PATH"
python -m scripts.gpu.make_runtime_manifest --out "$PRODUCT_RUNTIME_MANIFEST"
python -m uvicorn src.main:app --host 127.0.0.1 --port 8000
python -m src.services.orchestration.jobs.worker_cli
cd frontend && REAL2SIM_API_URL=http://127.0.0.1:8000 npx next dev --port 3000
```

Runtime scene (pipeline v2, MoGe-2, LPIPS): gsplat chỉ có wheel Windows dựng sẵn cho Python 3.10 và torch 2.4, nên
venv này khác bản ghim của `scripts/gpu/setup_scene_runtime.sh` (Linux, cần `nvcc`):

```bash
uv venv --python 3.10 <runtime>/scene_runtime
PY=<runtime>/scene_runtime/Scripts/python.exe
uv pip install --python $PY --index-url https://download.pytorch.org/whl/cu124 torch==2.4.1 torchvision==0.19.1
uv pip install --python $PY "https://github.com/nerfstudio-project/gsplat/releases/download/v1.5.1/gsplat-1.5.1%2Bpt24cu124-cp310-cp310-win_amd64.whl"
SAM2_BUILD_CUDA=0 uv pip install --python $PY --no-deps \
  "sam-2 @ git+https://github.com/facebookresearch/sam2@2b90b9f5ceec907a1c18123530e92e794ad901a4" \
  "moge @ git+https://github.com/microsoft/MoGe.git@b942f00bdc2a2a23ebb474fbe034d487e6dcceec" \
  "utils3d @ git+https://github.com/EasternJournalist/utils3d.git@3fab839f0be9931dac7c8488eb0e1600c236e183"
uv pip install --python $PY setuptools hydra-core iopath tqdm pillow coacd==1.0.14 scikit-image \
  opencv-python-headless trimesh==5.1.0 usd-core==26.8 lpips==0.1.4 rich scipy huggingface_hub click
```

Trọng số và checksum giống `scripts/gpu/setup_scene_runtime.sh`. Đặt `PRODUCT_SCENE_RUNTIME_PYTHON`,
`PRODUCT_SAM2_CHECKPOINT`, `PRODUCT_LAMA_CHECKPOINT`, `REC06_MOGE_PYTHON`, `REC06_MOGE_MODEL`,
`REC04_BRUSH_LPIPS_PYTHON` trỏ vào venv và trọng số này. Kiểm runtime bằng
`R2S_SCENE_RUNTIME_PYTHON=$PY pytest tests/test_simulation/test_hybrid_usd.py`.

Giới hạn đã gặp:

- Worker giữ job ở trạng thái chờ khi RAM trống thấp hơn ước lượng của job (laptop mở VS Code, trình duyệt, Docker
  Desktop thường chỉ còn 1–2 GB trống). Đóng bớt ứng dụng trước khi xếp job.
- COLMAP chạy SIFT trên CPU theo cấu hình hiện tại (`use_gpu: false`). SIFT GPU nhanh hơn khoảng 8 phút nhưng làm
  Aisle_CW tách thành 4 model (số đo ở `docs/execution/RUNTIME_POLICY.md`).
- Artifact REC-06 nằm dưới `jobs/<job>/rec06/<sha256>/<sha256>/`, nên đường dẫn thư mục state cần ngắn (khoảng 80 ký tự
  trở xuống) nếu Windows chưa bật long paths; giới hạn mặc định là 260 ký tự.
- Windows không có `/proc` và `fcntl`: lease attempt dùng `msvcrt.locking`, bảng tiến trình và RAM từng tiến trình đọc
  qua Toolhelp32 và `K32GetProcessMemoryInfo`, còn "có tiến trình đứng trong thư mục" kiểm bằng cách mở thư mục xin
  quyền DELETE (`processing/procfs.py`). Junction được coi như symlink khi dọn scratch.
- Chạy test trên Windows: đặt thư mục `bin` của FFmpeg vào đầu `PATH`. Test tạo symlink cần Developer Mode (lỗi
  `WinError 1314` nếu chưa bật); 5 test REC-06 cần long paths; `tests/test_packaging/test_compose_config.py` chỉ chạy
  trên Linux.

## 4. Cài môi trường test local

Trên Windows PowerShell:

```powershell
cd D:\VinAI\P-087
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -U pip
.\.venv\Scripts\python -m pip install -r requirements.lock.txt -r requirements-dev.lock.txt
```

Trên Linux:

```bash
cd /path/to/P-087
python3.12 -m venv .venv
.venv/bin/python -m pip install -U pip
.venv/bin/python -m pip install -r requirements.lock.txt -r requirements-dev.lock.txt
```

## 5. Kiểm tra backend và EX-SCENE

Chạy toàn bộ test EX-SCENE:

```powershell
python -m pytest --noconftest tests/test_scene/ -q
```

Chạy contract SceneIR và EX-SCENE:

```powershell
python -m pytest --noconftest tests/test_contracts/test_scene.py tests/test_scene/ -q
```

Chạy kiểm tra EX-SIM tiêu thụ SceneIR fixture:

```powershell
python -m pytest --noconftest tests/test_simulation/test_preflight.py tests/test_simulation/test_usd.py -q
```

Chạy lint/format Python:

```powershell
python -m ruff check src/ tests/
python -m ruff format --check src/ tests/
```

## 6. Smoke test EX-SCENE worker

EX-SCENE worker cần một `ReconstructionBundle` đã publish trong artifact store.
Test suite có helper staging fixture, nên cách nhanh nhất để kiểm tra worker là:

```powershell
python -m pytest --noconftest tests/test_scene/test_scene_rush_pipeline.py -q
```

Test này kiểm tra các phần chính:

- đọc `ReconstructionBundle`;
- tách mask deterministic fixture;
- association;
- tạo và confirm candidate;
- decomposition;
- build và publish `SceneIR`;
- edit object;
- EX-SIM enrich, preflight và build CandidatePackage từ SceneIR sinh bởi EX-SCENE.

Nếu muốn gọi CLI thủ công, cần truyền đúng `artifact_uri` và checksum của bundle đã nằm trong artifact root:

```powershell
python -m src.services.scene.worker `
  --artifact-root D:\path\to\artifact-root `
  --bundle-uri artifact://jobs/job-fixture-001/reconstruction/manifest.json `
  --bundle-checksum sha256:<64-hex> `
  --job-id job-fixture-001
```

CLI trả JSON gồm `status`, `scene_ir_ref`, `error` và `diagnostics`.

## 7. Luồng sử dụng Web Studio

1. Mở http://localhost:3010.
2. Vào `/new` hoặc màn hình tạo scene.
3. Chọn video mẫu hoặc upload video.
4. Xác nhận privacy self-attested nếu được hỏi.
5. Tạo scene và theo dõi job progress.
6. Mở scene sau khi job hoàn tất.
7. Kiểm tra stage artifacts, viewer và scene operations.
8. Chạy review/validation nếu runtime tương ứng đã được cấu hình.

## 8. Lỗi thường gặp

### Port 3010 hoặc 8010 bị chiếm

Docker:

```powershell
docker compose --env-file .env.studio down
```

Native Linux:

```bash
make -f Makefile.studio down
make -f Makefile.studio up API_PORT=8020 WEB_PORT=3020
```

### Thiếu `r2s-studio-data.zip`

Docker vẫn build được, nhưng restore demo data sẽ fail nếu compose đang mount archive bắt buộc.
Đặt file `r2s-studio-data.zip` ở root repo hoặc chỉnh `STUDIO_DATA_ARCHIVE` trong `.env.studio`.

### Thiếu runtime GPU

Native `make -f Makefile.studio up` sẽ báo thiếu các đường dẫn trong `data/rec04_runtime`.
Đọc `scripts/gpu/README.md` và setup runtime trước khi chạy reconstruction thật.

### Ruff không chạy

Cài dev dependencies:

```powershell
python -m pip install -r requirements-dev.lock.txt
```

## 9. Trạng thái EX-SCENE

EX-SCENE hiện có đường fixture-first từ `ReconstructionBundle` đến `SceneIR`:

- SCENE-01: bundle consumer.
- SCENE-02: deterministic extraction metadata.
- SCENE-03: baseline association.
- SCENE-04/05: candidate model và HITL operations.
- SCENE-06/07: decomposition và SceneObject.
- SCENE-08/08A: edit, delete, restore, duplicate, primitive/asset add.
- SCENE-09: build/publish `SceneIR`.
- SCENE-10: worker/CLI boundary.

Giới hạn còn lại:

- Đây là proof deterministic/fixture cho EX-SCENE, không phải bằng chứng SAM2 GPU thật.
- Real reconstruction acceptance phụ thuộc artifact do EX-REC sinh.
- Isaac Sim runtime thật vẫn cần môi trường ngoài repo và bằng chứng validation riêng.
