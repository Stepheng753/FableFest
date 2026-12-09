from __future__ import annotations

from .base import CreditError, JobStatus, OutputFile, Provider, ProviderError
from .gemini import GeminiProvider
from .comfy_cloud import ComfyHTTPProvider, ComfyLocalProvider
from .mock import MockProvider

# Add new providers (e.g. an Atlas Cloud model API) here.
REGISTRY = {"gemini": GeminiProvider, "mock": MockProvider, "comfy_cloud": ComfyHTTPProvider, "comfy_local": ComfyLocalProvider}


import os

PUBLIC = ("gemini",)  # shown in the UI and accepted by the API. comfy_cloud and comfy_local are hidden for now (add "comfy_cloud" here to turn it back on); mock is test-only.


def allowed(name: str) -> bool:
    return name in PUBLIC or (name in REGISTRY and os.environ.get("FABLEFEST_ALLOW_MOCK") == "1")


def get_provider(name: str) -> Provider:
    if name not in REGISTRY:
        raise ProviderError(f"Unknown provider: {name}")
    return REGISTRY[name]()


def provider_list() -> list[dict]:
    out = []
    for name, cls in REGISTRY.items():
        if name not in PUBLIC:
            continue
        p = cls()
        ok, why = p.available()
        out.append({"name": name, "label": p.label, "available": ok, "reason": why, "expensive": p.expensive})
    return out
