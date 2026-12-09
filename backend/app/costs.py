"""Per-project API cost tracking, one line per API layer (llm / image / video / music / comfy).

Costs are ESTIMATES from published list prices (checked Dec 2026). Override any rate in
config/pricing.json, e.g. {"video_per_second": {"720p": 0.07}, "budget_usd": 5}.
A "budget_usd" makes paid calls refuse to start once the project's estimated spend reaches it.
"""
from __future__ import annotations

import contextvars
import datetime as dt
import json
import threading
import time
from contextlib import contextmanager

from . import storage
from .config import load_json

LAYERS = ["llm", "image", "video", "music", "comfy"]
LAYER_LABELS = {"llm": "Chat agent (LLM)", "image": "Images", "video": "Video", "music": "Music", "comfy": "Comfy Cloud"}

DEFAULTS = {
    # Gemini text: USD per 1M tokens; rates change on 2027-01-01
    "llm_per_m_tokens": {
        "gemini-3.8-flash": [{"until": "2026-12-31", "in": 0.75, "out": 3.75}, {"until": None, "in": 1.50, "out": 7.50}],
        "default": [{"until": None, "in": 1.50, "out": 7.50}],
    },
    "free_tier_llm": False,  # set true in pricing.json if your key is on the free tier (LLM is then free of charge)
    # Nano Banana 3: USD per image by size
    "image_per_image": {"1K": 0.0336, "2K": 0.0504, "4K": 0.113, "8K": 0.3402},
    # Gemini Omni 1.2 Flash: USD per second of generated video by resolution (4k is not published here -> unpriced)
    "video_per_second": {"360p": 0.023, "720p": 0.07, "1080p": 0.104, "4k": None},
    # Lyria: USD per generated song
    "music_per_song": {"lyria-3-clip-preview": 0.04, "lyria-3-pro-preview": 0.08, "lyria-3.5": 0.08, "default": 0.08},
    # Comfy Cloud bills in its own credits; set a per-job USD guess here if you want it in the total
    "comfy_per_job": None,
    "budget_usd": None,
}

_lock = threading.Lock()
_project: contextvars.ContextVar[str | None] = contextvars.ContextVar("cost_project", default=None)


class BudgetExceeded(Exception):
    pass


@contextmanager
def project_ctx(pid: str):
    tok = _project.set(pid)
    try:
        yield
    finally:
        _project.reset(tok)


def current_project() -> str | None:
    return _project.get()


def rates() -> dict:
    r = json.loads(json.dumps(DEFAULTS))
    for k, v in load_json("pricing.json").items():
        if isinstance(v, dict) and isinstance(r.get(k), dict):
            r[k].update(v)
        else:
            r[k] = v
    return r


def _path(pid: str):
    return storage._pdir(pid) / "costs.jsonl"


def _llm_rate(model: str, today: str) -> dict:
    tiers = rates()["llm_per_m_tokens"].get(model) or rates()["llm_per_m_tokens"]["default"]
    for t in tiers:
        if t["until"] is None or today <= t["until"]:
            return t
    return tiers[-1]


# ---------------------------------------------------------------- estimators
def estimate_llm(model: str, tokens_in: int, tokens_out: int) -> float | None:
    if rates().get("free_tier_llm"):
        return 0.0
    t = _llm_rate(model, dt.date.today().isoformat())
    return (tokens_in * t["in"] + tokens_out * t["out"]) / 1e6


def estimate_image(size: str, n: int = 1) -> float | None:
    p = rates()["image_per_image"].get(size)
    return None if p is None else p * n


def estimate_video(resolution: str, seconds: float) -> float | None:
    p = rates()["video_per_second"].get(resolution)
    return None if p is None else p * seconds


def estimate_music(model: str) -> float | None:
    m = rates()["music_per_song"]
    return m.get(model, m.get("default"))


# ---------------------------------------------------------------- ledger
def record(layer: str, provider: str, model: str, units: float, unit: str, cost: float | None, pid: str | None = None, **meta) -> None:
    pid = pid or current_project()
    if not pid:
        return
    ev = {"t": round(time.time(), 1), "layer": layer, "provider": provider, "model": model, "units": units, "unit": unit,
          "cost_usd": None if cost is None else round(cost, 6), "estimated": True, **meta}
    with _lock:
        p = _path(pid)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(json.dumps(ev) + "\n")


def events(pid: str) -> list[dict]:
    p = _path(pid)
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def summary(pid: str) -> dict:
    evs = events(pid)
    layers = {l: {"label": LAYER_LABELS[l], "calls": 0, "cost_usd": 0.0, "units": {}, "unpriced": 0} for l in LAYERS}
    for e in evs:
        L = layers.setdefault(e["layer"], {"label": e["layer"], "calls": 0, "cost_usd": 0.0, "units": {}, "unpriced": 0})
        L["calls"] += 1
        L["units"][e["unit"]] = round(L["units"].get(e["unit"], 0) + e["units"], 3)
        if e["cost_usd"] is None:
            L["unpriced"] += 1
        else:
            L["cost_usd"] = round(L["cost_usd"] + e["cost_usd"], 6)
    total = round(sum(L["cost_usd"] for L in layers.values()), 6)
    budget = rates().get("budget_usd")
    return {"total_usd": total, "budget_usd": budget, "layers": layers, "events": evs[-40:][::-1],
            "note": "Estimates from published list prices; Comfy Cloud bills in its own credits. Override rates in config/pricing.json."}


def check_budget(extra: float = 0.0) -> None:
    """Raise BudgetExceeded before a paid call if the project's estimated spend (plus this call) would pass the budget."""
    pid, budget = current_project(), rates().get("budget_usd")
    if pid and budget is not None and summary(pid)["total_usd"] + extra > float(budget):
        raise BudgetExceeded(f"Budget of ${float(budget):.2f} reached for this project (spent ${summary(pid)['total_usd']:.2f}). Raise budget_usd in config/pricing.json to continue.")
