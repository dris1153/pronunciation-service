<!-- doc-id: docs-deployment | rev: dfd8b253 -->
# Deployment

One container serves the API. The v2 files (`model.int8.onnx`, `vocab.json`, `scorer.json`) come from a Hugging Face repo (`dris1153/pronunciation-v2`, public) and are baked into the image at build time (no persistent volumes needed).

```mermaid
flowchart LR
    train["training/ (GPU box)"] -->|"export_onnx --int8<br/>train_scorer"| files["model.int8.onnx<br/>vocab.json<br/>scorer.json"]
    files -->|"scripts/upload_v2_model.py<br/>(HF_TOKEN, write)"| hf[("HF repo<br/>dris1153/pronunciation-v2")]
    hf -->|"download_model.py<br/>V2_MODEL_REPO"| build["docker build /<br/>nixpacks build"]
    build --> img["image: /app/data/models/hubert-phone-ctc"]
    img --> run["python main.py<br/>(1 uvicorn worker)"]
```

## One-time: publish the v2 files

Needs a Hugging Face account and a token with **write** access.

```powershell
$env:HF_TOKEN = "hf_xxx"          # write token, never commit it
python scripts/upload_v2_model.py --repo dris1153/pronunciation-v2
```

The script creates the repo as private if it does not exist (it never changes the visibility of an existing repo) and uploads the three files from `data/models/hubert-phone-ctc/`. The published repo is public, so builds need no token; for a private repo, create a separate **read** token for builds.

## Docker

```bash
# the model repo is public, no token needed; the build fails without V2_MODEL_REPO
docker build --build-arg V2_MODEL_REPO=dris1153/pronunciation-v2 -t pronunciation-validator .

# private model repo: the token travels as a BuildKit secret, so it never lands in an image layer
docker build \
  --build-arg V2_MODEL_REPO=<org>/<private-repo> \
  --secret id=HF_TOKEN,env=HF_TOKEN \
  -t pronunciation-validator .

docker run -p 8000:8000 -e API_KEY=<32+ char key> -e DEBUG=false pronunciation-validator
```

What the image does: `python:3.11-slim` + ffmpeg/libsndfile, `requirements.txt` (`onnxruntime`, no PyTorch), runs `download_model.py` (the v2 files from `V2_MODEL_REPO`), switches to a non-root user, starts `python main.py`. `.dockerignore` excludes `data/` and `.venv-train/`, so local datasets never enter the build context.

> **Status:** the Dockerfile build has been run on Coolify (Docker build pack): it downloads the v2 files and v2 loads at startup. The nixpacks path has not been run. If you build with a token, check `docker history` once to confirm it is not in a layer.

## Railway

`railway.toml` uses the Dockerfile builder, health check `GET /health` (120 s timeout) and restart on failure (3 retries). `PORT` is injected by Railway and read by pydantic-settings. Set `API_KEY`, `DEBUG=false` and the rest in the dashboard.

Set `V2_MODEL_REPO` as a build variable. Only a private repo also needs `HF_TOKEN` exposed to the build. Railway mounts build secrets by **service variable name**, which is why the Dockerfile secret id is `HF_TOKEN`. If no secret is mounted, the `HF_TOKEN` build arg is used instead.

## Coolify / nixpacks

`nixpacks.toml` installs `requirements.txt`, then runs `python download_model.py`. Set `V2_MODEL_REPO` as a **build variable** (required); add `HF_TOKEN` only for a private repo (nixpacks can persist build variables into its generated image, so use a read-only token and rotate it if the image is ever shared). The app starts as `appuser` via `su`.

## Sizing and runtime rules

| Topic | Guidance |
| --- | --- |
| Workers | **One** uvicorn worker. Every worker loads its own copy of the model |
| RAM | Measured RSS (INT8, dev box): ~430-540 MB after load, 600-660 MB after short requests (ONNX arena). RSS grows with clip length: on the production host (2 vCPU, 2026-12-06) the same pipeline reached ~1.17 GB after repeated 30 s clips, the longest accepted. Budget about 1.5 GB if clients may send clips near 30 s, about 1 GB for short read-aloud clips. Before 2.0.0 the process also held v1: 1030-1120 MB after load |
| CPU | 4 vCPU: `MAX_CONCURRENT_INFERENCES=2`. 2 vCPU: leave auto. A cgroup v2 CPU quota (Docker `--cpus`, Coolify/Railway limits) caps the core count, rounded up, so 1.5 CPUs still gives 2 threads: prefer whole-CPU limits or none. The startup log line `Concurrent inference slots: N \| threads per slot: M` shows the result |
| Startup | The server scores one second of noise before it reports healthy (`v2 warm-up inference: N ms`), so the first request does not pay the first-run cost (4.4 s on the production host before), and decodes a tiny OGG through the sandboxed ffmpeg. A warning `MP3, OGG and WebM uploads will fail` means that decode failed |
| Health | `GET /health` is public and answers `503` while the v2 model is not loaded, so a failed deploy keeps the previous container. The cause is in the startup log |
| Failure isolation | A missing or corrupt v2 model never prevents startup: `/health` and `/api/v2/evaluate` answer `503`, `text-analysis` and `model-info` keep working |
| Before sizing a host | Run `python debugs/benchmark.py --int8 --cpus 4` on the real host. Speed numbers in [evaluation.md](evaluation.md) are from a dev box |

Environment variables: [configuration.md](configuration.md).
