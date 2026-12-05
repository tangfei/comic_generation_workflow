# Comic Generation Workflow

[简体中文](README.md) · **English**

A local comic production workspace that turns novels into shared character assets, chapter storyboards, illustrated shots, and PDF or ZIP exports. It connects to an OpenAI-compatible text API and a separate ComfyUI server. The interface supports Simplified Chinese and English. Chinese and English novels are supported when the text model can process the source language. The interface language does not change the source or dialogue language.

## Quick start

Use Linux or NVIDIA Spark with Docker Compose and host networking. Bring up a compatible text endpoint and ComfyUI first, then install the models and custom nodes needed by the workflows you plan to use.

```bash
cp .env.example .env
mkdir -p data outputs
# Set model endpoints and a strong hexadecimal POSTGRES_PASSWORD in .env.
docker compose up -d --build --wait
```

Open <http://127.0.0.1:7870/>. Configure an initial administrator password in your local environment, or read the generated password from `data/admin-initial-password.txt` after the first startup. See [deployment and rollback](docs/deployment.md) for NVIDIA Sync and existing Spark installations.

## Development

Use Python 3.12, uv, Node.js 22, and PostgreSQL. Set `DATABASE_URL` for authenticated development with the persistent task queue. The application runs Alembic migrations at startup.

```bash
uv sync --frozen
uv run --frozen python -m comic_api
```

In a separate terminal, run the Vue development server. It proxies the API to port 7870.

```bash
cd frontend
npm ci
npm run dev
```

Run `uv run --frozen python -m unittest discover -s tests` for backend tests, and `npm test` and `npm run build` from `frontend/` for frontend verification.

| Directory | Purpose |
| --- | --- |
| `comic_api/` | HTTP API, authentication, and durable tasks |
| `comic_pipeline/` | Novel processing, character assets, storyboards, rendering, and export |
| `frontend/` | Vue and TypeScript workspace |
| `migrations/` | Alembic migrations |
| `comfyui_workflows/` | ComfyUI workflow templates |
| `model_catalog/` | Model manifests and source information |
| `docs/` | [Documentation index](docs/README.md) |

## License and attribution

The core code derives from Manhua Comic Studio and is distributed under [Apache-2.0](LICENSE). See [NOTICE](NOTICE) for attribution. The bundled style library is from [yang0 / handraw-style](https://github.com/yang0/handraw-style) and retains its upstream license. The optional pose gallery and the ComfyUI adapter have their own terms. See [third-party licenses](docs/dependencies.md).

Local runtime data, model weights, exports, and secrets are excluded from Git. Use [the model catalog](model_catalog/) to locate checkpoints and review each model's terms.
