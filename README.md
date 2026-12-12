# FableFest: AI video studio (Plot Party + ComfyUI hybrid)

Chat-driven creation, an asset manager, and a ComfyUI-style node canvas in one three-pane studio.

## Quick start
```bash
cp config/credential_examples/app.example.json config/app.json          # already present locally
cp config/credential_examples/comfyui.example.json config/comfyui.json   # add your Comfy Cloud key (optional)
cp config/credential_examples/llm.example.json config/llm.json           # add your Gemini key (optional)
./scripts/system.sh --start        # backend :8000, frontend :5173; PIDs/logs in tmp/run/
./scripts/system.sh --stop         # also: --restart, --help
```
Open http://127.0.0.1:5173. With no keys, everything still works: the `mock` provider renders placeholder videos and the agent falls back to a scripted offline mode.

## Using it
- **Create your own workflow**: empty canvas; use *Add node* or ask the agent ("make a 5-shot microdrama about ...").
- **Import a ComfyUI workflow**: drop the UI-format JSON (draws the canvas, subgraphs included) and/or the API-format JSON (runs it). Unsupported nodes, partner nodes and required models show as notices.
- **Example**: "try the Wan 2.2 image-to-video example" loads `backend/workflows/wan22_i2v/` (both fixtures + `params.json`).
- **Make a film end to end**: put your story notes in *Project memory*, upload one image per shot, then ask the agent "make a 5-shot microdrama about …". It writes the script, adds exactly N shot chains (Load Image → Image to Video (Wan2.2) → Save Video), and links your images in name order. Fix any unlinked shots by dragging an image onto the Load Image node, tweak prompts, pick a provider, tick **Stitch film**, and Run. On Comfy Cloud each shot becomes a real Wan 2.2 job (built from `params.json`, turbo on by default), all submitted together after you approve; the clips and the stitched film land in `Films/`.
- Drag an image from the asset panel onto a **Load Image** node. **Inputs** opens the exposed-input form (prompt, size, duration, seed, turbo...). **Run** executes with the selected provider; outputs land in `Films/`.
- **Stitch a film**: ctrl/cmd-click videos in the asset panel in the order you want (or Select all for name order), then "Stitch N videos". The joined film is saved to `Films/`. The agent can do it too ("stitch the clips").
- Expensive providers (Comfy Cloud) pause at **awaiting approval** before submitting.

## Config (`config/`, real files are gitignored)
| File | Purpose |
|---|---|
| `app.json` | ports, default provider, CORS |
| `comfyui.json` | `base_url`, `api_key`, `auth_header` (default `X-API-Key`), configurable endpoint `paths`, optional `comfy_org_api_key` for partner nodes, optional `local_base_url` |
| `llm.json` | agent LLM: `provider` (`gemini` or `anthropic`), `api_key`, `model` |
| `credential_examples/deploy.example.json` | reference values for the server deploy |
Keys can also come from env vars `COMFY_API_KEY` / `LLM_API_KEY`. Keys are only read by the backend, never sent to the browser, never logged.

## Providers (`backend/app/providers/`)
`mock` (default), `comfy_cloud` (`POST /api/prompt` with `{"prompt": <api workflow>}`, status polling, output download, image upload first), `comfy_local` (local ComfyUI). On a billing/credit error the run shows a banner and automatically falls back to `mock`. To add Atlas Cloud or another model API, implement `Provider` (`base.py`) and register it in `providers/__init__.py`.

## API outline
`GET /api/providers|catalog|health` · `POST/GET/PATCH/DELETE /api/projects` · `…/{id}/assets|folders|import-zip|files/{path}` · `…/{id}/memory` · `…/{id}/workflow` (GET/PUT) · `…/{id}/import` (UI/API JSON) · `…/{id}/load-template` · `…/{id}/runs` (+ `/{rid}`, `/approve`, `/cancel`) · `…/{id}/stitch` · `…/{id}/chat` (agent tools: build_shots, create_node, connect_nodes, set_param, list_assets, generate_script, stitch_videos, run_workflow).

## Tests
```bash
cd backend && .venv/bin/python -m pytest -q tests
```

## Deploy (fablefest.stepheng753.com)
`infra/deploy.yml` (copied to `.github/workflows/deploy.yml` by `scripts/sync-infra.sh`) runs tests, joins Tailscale, SSHes in, pulls, builds, restarts `fablefest.service`, and health-checks. Same secrets as FlashServer: `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_SECRET`, `SERVER_IP`, `SSH_PRIVATE_KEY`.
One-time server steps: clone the repo to `/home/flash-server/Development/FableFest`, run `infra/server/setup.sh`, copy `config/*.json` there (use `config/credential_examples/` as templates; not in git), add the DNS record, and allow passwordless sudo for the two systemctl commands. TLS is assumed to be handled by your existing proxy/tunnel.

See `docs/ui-reference.md` for the design reference and [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) for a guided first film.
