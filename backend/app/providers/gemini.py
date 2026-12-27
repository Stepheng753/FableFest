"""Gemini provider: Nano Banana 3 (images), Gemini Omni (video + native audio), Lyria (music).

Uses the Gemini Interactions API (POST /v1beta/interactions) for images and video, and
models/{id}:generateContent for music. Reads the key from config/credentials/llm.json;
the key is only ever sent to Google as the x-goog-api-key header and is never logged.
"""
from __future__ import annotations

import base64

import httpx

from .. import costs
from ..config import is_placeholder, llm_config
from .base import CreditError, JobStatus, OutputFile, Provider, ProviderError

BASE = "https://generativelanguage.googleapis.com/v1beta"
CREDIT_WORDS = ("quota", "billing", "credit", "insufficient", "exhausted", "resource_exhausted", "payment", "free tier", "rate limit")


def _mime(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


class GeminiProvider(Provider):
    name = "gemini"
    label = "Gemini (Omni video · Nano Banana 3 images · Lyria music)"
    expensive = True  # real spend on your Google key: renders wait for approval

    def __init__(self):
        self.cfg = llm_config()
        self.key = self.cfg.get("api_key")
        self.base = (self.cfg.get("base_url") or BASE).rstrip("/")
        self.image_model = self.cfg.get("image_model") or "gemini-nano-banana-3"
        self.video_model = self.cfg.get("video_model") or "gemini-omni-1.2-flash"
        self.music_model = self.cfg.get("music_model") or "lyria-3-clip-preview"
        self.resolution = self.cfg.get("video_resolution") or "720p"

    # -------------------------------------------------------------- plumbing
    def available(self):
        if is_placeholder(self.key):
            return False, "No Gemini API key in config/credentials/llm.json"
        return True, ""

    def _post(self, path: str, body: dict, timeout: float = 600) -> dict:
        try:
            r = httpx.post(self.base + path, headers={"x-goog-api-key": self.key, "Content-Type": "application/json"}, json=body, timeout=timeout)
        except httpx.HTTPError as e:
            raise ProviderError(f"Could not reach the Gemini API ({type(e).__name__})") from None
        if r.status_code >= 400:
            try:
                err = r.json().get("error", {})
                msg = err.get("message") or r.text[:200]
            except ValueError:
                msg = r.text[:200]
            low = (msg or "").lower()
            if r.status_code == 429 or any(w in low for w in CREDIT_WORDS):
                raise CreditError(f"Gemini quota/billing problem: {msg[:200]}")
            if r.status_code in (401, 403):
                raise ProviderError(f"Gemini rejected the request ({r.status_code}): {msg[:200]}")
            raise ProviderError(f"Gemini error {r.status_code}: {msg[:300]}")
        return r.json()

    def _interact(self, model: str, parts: list[dict], response_format: dict | None = None) -> list[dict]:
        body: dict = {"model": model, "input": parts if len(parts) > 1 or parts[0]["type"] != "text" else parts[0]["text"]}
        if response_format:
            body["response_format"] = response_format
        j = self._post("/interactions", body)
        self.last_usage = j.get("usage") or {}
        if j.get("status") not in (None, "completed"):
            raise ProviderError(f"Gemini job ended with status '{j.get('status')}'")
        blocks = []
        for step in j.get("steps", []):
            if step.get("type") == "model_output":
                blocks += step.get("content", [])
        return blocks

    def _download(self, uri: str) -> bytes:
        try:
            r = httpx.get(uri, headers={"x-goog-api-key": self.key}, timeout=300, follow_redirects=True)
        except httpx.HTTPError as e:
            raise ProviderError(f"Could not download the generated file ({type(e).__name__})") from None
        if r.status_code >= 400:
            raise ProviderError(f"Download failed ({r.status_code})")
        return r.content

    def _media(self, blocks: list[dict], kind: str) -> bytes:
        for b in reversed(blocks):
            if b.get("type") == kind:
                if b.get("data"):
                    return base64.b64decode(b["data"])
                if b.get("uri"):
                    return self._download(b["uri"])
        texts = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        raise ProviderError(f"Gemini returned no {kind}." + (f" Model said: {texts[:200]}" if texts else " The prompt may have been blocked by safety filters."))

    def _guard(self, est: float | None) -> None:
        try:
            costs.check_budget(est or 0.0)
        except costs.BudgetExceeded as e:
            raise ProviderError(str(e)) from None

    def _tokens(self) -> dict:
        u = getattr(self, "last_usage", {}) or {}
        return {"tokens_in": u.get("total_input_tokens"), "tokens_out": u.get("total_output_tokens")}

    # -------------------------------------------------------------- generators
    def generate_image(self, prompt: str, refs: list[bytes] | None = None, aspect: str = "16:9", size: str = "1K") -> tuple[bytes, str]:
        parts = [{"type": "image", "data": base64.b64encode(r).decode(), "mime_type": _mime(r)} for r in (refs or [])[:14]]
        parts.append({"type": "text", "text": prompt})
        est = costs.estimate_image(size)
        self._guard(est)
        data = self._media(self._interact(self.image_model, parts, {"type": "image", "aspect_ratio": aspect, "image_size": size}), "image")
        costs.record("image", "gemini", self.image_model, 1, "image", est, size=size, refs=len(refs or []), **self._tokens())
        return data, _mime(data)

    def generate_video(self, prompt: str, first: bytes | None = None, last: bytes | None = None, seconds: float = 5, aspect: str = "16:9", refs: list[bytes] | None = None) -> bytes:
        parts = []
        for img in (first, last):
            if img:
                parts.append({"type": "image", "data": base64.b64encode(img).decode(), "mime_type": _mime(img)})
        for r in (refs or [])[:4]:
            parts.append({"type": "image", "data": base64.b64encode(r).decode(), "mime_type": _mime(r)})
        parts.append({"type": "text", "text": prompt})
        secs = int(round(min(max(seconds, 3), 10 if (first and last) else 15)))
        fmt = {"type": "video", "aspect_ratio": aspect, "resolution": self.resolution, "duration": f"{secs}s"}
        est = costs.estimate_video(self.resolution, secs)
        self._guard(est)
        data = self._media(self._interact(self.video_model, parts, fmt), "video")
        costs.record("video", "gemini", self.video_model, secs, "second", est, resolution=self.resolution, **self._tokens())
        return data

    def generate_music(self, prompt: str) -> tuple[bytes, str]:
        est = costs.estimate_music(self.music_model)
        self._guard(est)
        j = self._post(f"/models/{self.music_model}:generateContent", {"contents": [{"parts": [{"text": prompt}]}]}, timeout=300)
        for cand in j.get("candidates", []):
            for p in cand.get("content", {}).get("parts", []):
                d = p.get("inlineData")
                if d and d.get("data"):
                    costs.record("music", "gemini", self.music_model, 1, "song", est)
                    return base64.b64decode(d["data"]), d.get("mimeType", "audio/mpeg")
        raise ProviderError("Lyria returned no audio. The prompt may have been blocked.")

    # -------------------------------------------------------------- Provider interface (shot-level provider)
    def submit(self, api: dict, ctx: dict) -> str:
        raise ProviderError("The Gemini provider renders agent-built shot graphs (Image to Video nodes). Use Comfy Cloud for imported ComfyUI workflows.")

    def status(self, job_id: str) -> JobStatus:
        return JobStatus("failed", 0, "n/a")

    def outputs(self, job_id: str) -> list[OutputFile]:
        return []
