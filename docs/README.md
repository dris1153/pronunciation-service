<!-- doc-id: docs-readme | rev: c5036ac3 -->
# Documentation

| Page | What it covers |
| --- | --- |
| [api.md](api.md) | Every endpoint, auth, errors, request/response examples |
| [architecture.md](architecture.md) | System diagram, v2 pipeline, request sequence, startup, code layout |
| [scoring-v2.md](scoring-v2.md) | How the phoneme-native pipeline scores speech, results, limits |
| [scoring-constants.md](scoring-constants.md) | Why each scoring constant has its value |
| [evaluation.md](evaluation.md) | Quality vs expert scores, latency, memory, tests, data plan for more first languages |
| [training.md](training.md) | Training and exporting the v2 models, publishing artifacts |
| [configuration.md](configuration.md) | All environment variables |
| [deployment.md](deployment.md) | Docker, Railway, Coolify/nixpacks, Hugging Face artifacts, sizing |
| [internal-integration.md](internal-integration.md) | Calling the service from a backend: per-user rate limits, wrappers |
| [structure.md](structure.md) | Directory layout and per-file notes |

Also: the single-page docs in [`index.html`](../index.html) (still describe the 1.x service) and a project journal in [`journals/`](journals/).

Translations (Tiếng Việt, 中文, 日本語, Español) live in [`../languages/`](../languages/README.md); [STATUS.md](../languages/STATUS.md) shows which ones are up to date with these English pages.
