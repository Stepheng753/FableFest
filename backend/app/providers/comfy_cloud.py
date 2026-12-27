"""Comfy Cloud / ComfyUI HTTP provider. Same API shape for cloud and a local server.

Endpoint paths and the auth header come from config/credentials/comfyui.json; nothing about alternative
APIs (e.g. /api/v2/jobs) is assumed. API keys are never logged or returned to the frontend.
"""
from __future__ import annotations

import httpx

from ..config import comfy_config, is_placeholder
from ..workflows import partner_nodes
from .base import CreditError, JobStatus, OutputFile, Provider, ProviderError

CREDIT_WORDS = ("credit", "insufficient", "balance", "billing", "payment", "subscription", "quota", "top up", "top-up", "out of")


def _looks_like_credit_problem(status: int, text: str) -> bool:
    t = (text or "").lower()
    if status == 402:
        return True
    return status in (400, 403, 429) and any(w in t for w in CREDIT_WORDS)


class ComfyHTTPProvider(Provider):
    name = "comfy_cloud"
    label = "Comfy Cloud"
    expensive = True

    def __init__(self):
        self.cfg = comfy_config()

    # -- helpers
    def _headers(self) -> dict:
        key = self.cfg.get("api_key")
        return {self.cfg.get("auth_header", "X-API-Key"): key} if key else {}

    def _url(self, which: str, **fmt) -> str:
        return self.cfg["base_url"].rstrip("/") + self.cfg["paths"][which].format(**fmt)

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            with httpx.Client(timeout=kw.pop("timeout", 60), follow_redirects=True) as c:
                r = c.request(method, url, headers={**self._headers(), **kw.pop("headers", {})}, **kw)
        except httpx.HTTPError as e:
            raise ProviderError(f"Could not reach {self.cfg['base_url']}: {type(e).__name__}") from None
        if r.status_code >= 400:
            if _looks_like_credit_problem(r.status_code, r.text):
                raise CreditError("Comfy Cloud reports no credits / billing problem. Falling back to the mock provider.")
            if r.status_code in (401, 403):
                raise ProviderError("Comfy Cloud rejected the API key (check config/credentials/comfyui.json).")
            raise ProviderError(f"Comfy Cloud error {r.status_code}: {r.text[:200]}")
        return r

    # -- interface
    def available(self):
        if is_placeholder(self.cfg.get("api_key")):
            return False, "No API key in config/credentials/comfyui.json"
        return True, ""

    def upload(self, filename: str, data: bytes) -> str:
        r = self._req("POST", self._url("upload"), files={"image": (filename, data)}, data={"type": "input", "overwrite": "true"})
        try:
            return r.json().get("name", filename)
        except ValueError:
            return filename

    def submit(self, api: dict, ctx: dict) -> str:
        body: dict = {"prompt": api}
        org_key = self.cfg.get("comfy_org_api_key") or self.cfg.get("api_key")
        if partner_nodes(api) and org_key:
            body["extra_data"] = {"api_key_comfy_org": org_key}
        r = self._req("POST", self._url("submit"), json=body)
        j = r.json()
        if j.get("node_errors"):
            raise ProviderError(f"Workflow rejected: {str(j['node_errors'])[:300]}")
        pid = j.get("prompt_id") or j.get("id")
        if not pid:
            raise ProviderError("Provider did not return a prompt_id")
        return pid

    def status(self, job_id: str) -> JobStatus:
        r = self._req("GET", self._url("status", id=job_id))
        s = (r.json().get("status") or "").lower()
        if s in ("completed", "success", "succeeded"):
            return JobStatus("succeeded", 1.0, "Done")
        if s in ("failed", "error", "cancelled"):
            return JobStatus("failed", 0.0, f"Job {s}")
        if s in ("pending", "queued"):
            return JobStatus("queued", 0.05, "Queued")
        return JobStatus("running", 0.5, "Running")

    def outputs(self, job_id: str) -> list[OutputFile]:
        hist = self._req("GET", self._url("history", id=job_id)).json()
        entry = hist.get(job_id, hist)
        outs = entry.get("outputs", {}) if isinstance(entry, dict) else {}
        files = []
        for node_out in outs.values():
            for key in ("images", "videos", "gifs", "audio"):
                for f in node_out.get(key, []) or []:
                    if f.get("type", "output") == "temp":
                        continue
                    data = self._req("GET", self._url("view"), params={"filename": f["filename"], "subfolder": f.get("subfolder", ""), "type": f.get("type", "output")}, timeout=300).content
                    kind = "video" if f["filename"].lower().endswith((".mp4", ".webm", ".mov", ".gif")) else "audio" if key == "audio" else "image"
                    files.append(OutputFile(f["filename"], data, kind, {"subfolder": f.get("subfolder", "")}))
        return files


class ComfyLocalProvider(ComfyHTTPProvider):
    """Local ComfyUI server (no auth). Uses /history instead of cloud job-status."""
    name = "comfy_local"
    label = "Local ComfyUI"
    expensive = False

    def __init__(self):
        super().__init__()
        self.cfg = {**self.cfg, "base_url": self.cfg.get("local_base_url", "http://127.0.0.1:8188"),
                    "paths": {"submit": "/prompt", "status": "/history/{id}", "history": "/history/{id}", "upload": "/upload/image", "view": "/view"}}

    def _headers(self):
        return {}

    def available(self):
        try:
            httpx.get(self.cfg["base_url"] + "/system_stats", timeout=2)
            return True, ""
        except httpx.HTTPError:
            return False, f"No ComfyUI at {self.cfg['base_url']}"

    def status(self, job_id):
        h = self._req("GET", self._url("status", id=job_id)).json()
        if job_id in h:
            ok = (h[job_id].get("status") or {}).get("status_str", "success")
            return JobStatus("succeeded" if ok == "success" else "failed", 1.0, "Done" if ok == "success" else "Failed")
        return JobStatus("running", 0.5, "Running")
