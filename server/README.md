# Glossa RSL backend — deployment and capacity

FastAPI backend for the le.codes app. It serves three models:

- `ours` — keypoint ensemble, 16 frames, 998 classes;
- `bukva` — letters, 16 frames, 34 classes;
- `slovo` — official MViTv2 ONNX, 32 frames, 1001 classes.

## Quick start (CPU server)

```bash
docker compose up -d --build
curl http://127.0.0.1:8010/health
```

Response:

```json
{"ok":true,"device":"cpu","threads":2,"models":{"ours":true,"bukva":true,"slovo":true},"slovo_provider":"CPUExecutionProvider"}
```

## How much CPU?

Measured on an i7-14700KF (16 cores), model threads limited to 2, 16 JPEG frames:

| Model | 2 threads | 1 thread |
|---|---:|---:|
| `ours` (16 frames) | **1.32 s** | ~2 s |
| `bukva` (16 frames) | **0.43 s** | ~0.8 s |
| `slovo` (32 frames, ONNX only) | **2.53 s** | **4.38 s** |

A rented 1–2 vCPU server is usually slower per core than a desktop i7. Expect
roughly **1.5–2.5×** these numbers.

Warm end-to-end HTTP on the same machine (`/recognize-json`, 2 threads):
`ours` **0.68 s**, `bukva` **0.56 s**, `slovo` **2.95 s**.

| Server | `ours` | `bukva` | `slovo` |
|---|---:|---:|---:|
| 1 vCPU | 2–4 s | 1–2 s | 7–12 s |
| 2 vCPU | 1.5–3 s | 0.7–1.5 s | 4–7 s |
| 4 vCPU | 1.2–2 s | 0.5–1 s | 3–5 s |

Important: inference is synchronous. With one uvicorn worker, requests are
served **one at a time**; a second request waits. For a hackathon demo this is
fine. For several simultaneous users you need a queue or more workers/GPU.

### Recommendation

- **Minimum for the demo:** 2 vCPU, 4 GB RAM, CPU-only.
  It comfortably serves `ours` and `bukva`; `slovo` works but takes 4–7 s.
- **If you only show `ours`/`bukva`:** 2 vCPU is enough; set
  `GLOSSA_SLOVO=0` to save ~500 MB RAM and startup time.
- **If `slovo` must be fast:** 2 vCPU + a simple GPU (T4 16 GB, RTX 3060 12 GB,
  or even GTX 1650 4 GB for a demo), `onnxruntime-gpu`, and
  `GLOSSA_SLOVO_PROVIDER=cuda`. A GPU only speeds up Slovo; `ours`/`bukva`
  spend most of their time in MediaPipe on CPU.
- **1 vCPU:** works for a single-user demo, but Slovo is 7–12 s and any
  concurrent request doubles the wait. Not recommended for a live demo.

RAM: 4 GB minimum, 8 GB comfortable. Disk: ~4 GB for the image (PyTorch CPU
wheel is the largest part). CPU-only is enough for `ours`/`bukva`.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `GLOSSA_DEVICE` | `cpu` | `cpu` or `cuda` for PyTorch keypoint models |
| `GLOSSA_THREADS` | `2` | PyTorch threads; set to vCPU count (max 2–4) |
| `GLOSSA_SLOVO` | `1` | `0` disables Slovo: no 134 MB model, no slow requests |
| `GLOSSA_SLOVO_THREADS` | `2` | ONNX Runtime threads for Slovo |
| `GLOSSA_SLOVO_PROVIDER` | `cpu` | `cuda` to use `CUDAExecutionProvider` |

For 1 vCPU set `GLOSSA_THREADS=1`, `GLOSSA_SLOVO_THREADS=1`; for 2 vCPU keep 2.

## GPU

CPU requirements are in `server/requirements-cpu.txt`; GPU in
`server/requirements-gpu.txt` (`onnxruntime-gpu`, CUDA 12.8 torch).

On a GPU server:

```bash
GLOSSA_DEVICE=cuda GLOSSA_SLOVO_PROVIDER=cuda \
  uvicorn server.app:app --host 0.0.0.0 --port 8010 --workers 1
```

The Dockerfile uses the CPU requirements. For GPU, build a separate image with
`requirements-gpu.txt`, the NVIDIA container runtime and a CUDA base image.

## Public URL for le.codes

The web app calls `apiUrl/recognize-json` from the browser. A local
`127.0.0.1` is not reachable from the platform; expose the backend:

```bash
cloudflared tunnel --url http://127.0.0.1:8010
```

Use the resulting `https://…trycloudflare.com` as `apiUrl` in the app settings.

## Endpoints

- `GET /health` — model/thread/provider status;
- `POST /recognize-json` — `{model, images: [base64…], topk}`;
- `POST /recognize` — multipart `images`, `model`, `topk`.

CORS is open (`*`), so the le.codes web app can call it directly.

## Files required at runtime

```
slovo/                         Python package
server/                        FastAPI app
models/pose_landmarker_full.task
models/hand_landmarker.task
models/slovo_mvit32-2.onnx     134 MB, only if GLOSSA_SLOVO=1
models/slovo_constants.py
runs/ensemble6_tta/weights.json
runs/*/best.pt                 6 keypoint checkpoints
runs/bukva/best.pt
data/classes.json
data_bukva/classes.json
```

`docker-compose.yml` and `.dockerignore` at the repository root already include
these and exclude the datasets.
