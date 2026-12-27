<div align="center">

<img src="frontend/public/favicon.png" alt="FableFest" width="96" />

# FableFest
**AI Video Studio: chat-driven creation, an asset manager and a node canvas**

[![React](https://img.shields.io/badge/React-18-61DAFB?style=for-the-badge&logo=react&logoColor=black)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-8-646CFF?style=for-the-badge&logo=vite&logoColor=white)](https://vite.dev/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docs.docker.com/compose/)

*Write a story, get a short film: script, pictures, shots, music and the final cut, at `fablefest.stepheng753.com`.*

---

</div>

## Table of Contents

- [Core Identity & Architecture](#core-identity--architecture)
- [Technology Stack](#technology-stack)
- [Repository Structure](#repository-structure)
- [Studio](#studio)
- [Providers & Costs](#providers--costs)
- [API](#api)
- [Testing](#testing)
- [Documentation](#documentation)
- [Configuration & Secrets](#configuration--secrets)
- [Local Development](#local-development)
- [CI/CD](#cicd)

---

## Core Identity & Architecture

FableFest is a three-pane studio (assets, ComfyUI-style canvas, chat agent) over a FastAPI backend that calls the AI providers. Projects are plain files on disk. Anyone may view projects; changing anything or calling an AI needs one shared password.

```
[Browser] ──HTTPS──> [Traefik]  fablefest.stepheng753.com
                        │
          /api/*        │        everything else
     ┌──────────────────┴──────────────────┐
     ▼                                     ▼
[fablefest-api :8000]              [fablefest-web :80]
 FastAPI / uvicorn                  nginx + built React app
     │
     ├── config/            (read-only; credentials/ holds every secret)
     ├── backend/data/      (projects, assets, runs, history)
     └── Gemini API         (chat, images, video, music)
```

## Technology Stack

| Layer | Tools |
| :--- | :--- |
| Frontend | React 18, TypeScript, Vite, React Flow, Zustand |
| Backend | Python 3.12, FastAPI, uvicorn, httpx, Pillow, imageio-ffmpeg |
| Tests | Vitest + Testing Library, pytest |
| Runtime | Docker Compose, nginx, Traefik |
| Delivery | GitHub Actions, Tailscale, SSH |

## Repository Structure

| Path | Contents |
| :--- | :--- |
| [`frontend/`](./frontend/) | React app and its tests |
| [`backend/`](./backend/) | FastAPI app, workflow templates, tests; `data/` is gitignored |
| [`config/`](./config/) | Settings, credentials (gitignored) and examples |
| [`infra/`](./infra/) | Compose file, Dockerfiles, nginx config |
| [`scripts/`](./scripts/) | `system.sh` |
| [`docs/`](./docs/) | Walkthrough, deployment, UI reference |
| [`.github/workflows/`](./.github/workflows/) | Test and deploy workflow |

## Studio

- **Own workflow**: start from an empty canvas, add nodes or ask the agent ("make a 5-shot microdrama about ...").
- **Make a film**: put story notes in Project memory, upload or generate one image per shot, ask the agent to build the shots, tick **Stitch film** and Run. Clips and the film land in `Films/`.
- **Script-driven**: shot prompts are wired to the script; edit the script and the shots follow.
- **Stitch**: ctrl/cmd-click videos in the asset panel in order, then "Stitch N videos".
- **History**: every run is kept, and versions of the canvas can be saved and restored.

A guided first film is in [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md). Importing ComfyUI JSON is implemented in the backend but hidden in the UI (`frontend/src/features.ts`).

## Providers & Costs

- **Gemini** is the only provider offered in the UI. Renders are estimated first and wait for **Approve and render**.
- **Comfy Cloud** and a local ComfyUI are implemented but hidden (`PUBLIC` in `backend/app/providers/__init__.py`). **Mock** is for tests only.
- New providers: implement `Provider` (`providers/base.py`) and register it in `providers/__init__.py`.
- Spend is tracked per project; `budget_usd` in `config/pricing.json` caps it.

## API

Every route is under `/api`. Interactive docs are at `/api/docs` and the schema at `/api/openapi.json`; both need the password (unlock in the app first). `/api/health` is public. Visitors without the password may also read providers, the catalog and project contents, but not chat or costs.

## Testing

```bash
./scripts/system.sh --test    # Vitest, frontend build, pytest
```

Backend tests use a temporary config and data directory and never call a real AI service.

## Documentation

- [Walkthrough](docs/WALKTHROUGH.md): a 10-second film, step by step
- [Deployment](docs/DEPLOYMENT.md): server setup and upgrading an older checkout
- [UI reference](docs/UI_REFERENCE.md): design patterns and colours
- Folder notes: [backend](backend/README.md), [frontend](frontend/README.md), [config](config/README.md), [infra](infra/README.md), [scripts](scripts/README.md)

## Configuration & Secrets

| File | Tracked | Purpose |
| :--- | :--- | :--- |
| `config/app.json` | yes | default provider, ports for `--dev`, CORS |
| `config/pricing.json` | yes | price overrides and budget |
| `config/credentials/access.json` | no | shared password (required) |
| `config/credentials/llm.json` | no | Gemini key and models (required) |
| `config/credentials/comfyui.json` | no | Comfy Cloud key (optional) |
| `config/credentials/session.json` | no | cookie-signing key, created by `system.sh` (required) |

Secrets come only from these files; environment variables do not override them. There are no `.env` files. The API refuses to start if a required file or `backend/data/projects/` is missing.

## Local Development

Needs Python 3.12, Node 22.12 or newer and, for `--start`, Docker.

```bash
cp config/examples/access.example.json config/credentials/access.json   # set a password
cp config/examples/llm.example.json config/credentials/llm.json         # add your Gemini key
mkdir -p backend/data/projects                                          # first install only
./scripts/system.sh --dev       # uvicorn :8000 (reload) + Vite :5173, Ctrl-C stops
```

`--start`, `--stop`, `--restart` and `--status` act on the Docker containers; the compose file expects an external Docker network named `proxy` (Traefik).

## CI/CD

A push to `main` (or a manual dispatch) runs [the workflow](.github/workflows/deploy.yml): tests and build, then over Tailscale + SSH it pulls on the server and runs `./scripts/system.sh --start`. See [Deployment](docs/DEPLOYMENT.md).
