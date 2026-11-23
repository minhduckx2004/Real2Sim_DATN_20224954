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
