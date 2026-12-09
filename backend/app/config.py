"""Config loading. Keys come only from config/*.json or env vars; never logged or sent to the frontend."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
DATA_DIR = Path(os.environ.get("FABLEFEST_DATA", ROOT / "backend" / "data"))
WORKFLOWS_DIR = ROOT / "backend" / "workflows"


def load_json(name: str) -> dict:
    p = CONFIG_DIR / name
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def app_config() -> dict:
    cfg = {"default_provider": "mock", "cors_origins": ["http://localhost:5173", "http://127.0.0.1:5173"]}
    cfg.update(load_json("app.json"))
    return cfg


def comfy_config() -> dict:
    cfg = load_json("comfyui.json")
    if os.environ.get("COMFY_API_KEY"):
        cfg["api_key"] = os.environ["COMFY_API_KEY"]
    cfg.setdefault("base_url", "https://cloud.comfy.org")
    cfg.setdefault("auth_header", "X-API-Key")
    cfg.setdefault(
        "paths",
        {
            "submit": "/api/prompt",
            "status": "/api/job/{id}/status",
            "history": "/api/history_v2/{id}",
            "upload": "/api/upload/image",
            "view": "/api/view",
        },
    )
    return cfg


def llm_config() -> dict:
    cfg = load_json("llm.json")
    if os.environ.get("LLM_API_KEY"):
        cfg["api_key"] = os.environ["LLM_API_KEY"]
    return cfg


def is_placeholder(key: str | None) -> bool:
    return not key or key.startswith("YOUR_")
