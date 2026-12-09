"""Mock provider: simulates progress and renders a placeholder mp4 (Ken Burns over the start image)."""
from __future__ import annotations

import io
import threading
import time
import uuid

from .base import JobStatus, OutputFile, Provider

_JOBS: dict[str, dict] = {}


def _render(image_bytes: bytes | None, label: str, seconds: float, fps: int, w: int, h: int) -> bytes:
    import imageio.v2 as imageio
    import numpy as np
    import tempfile, os
    from PIL import Image, ImageDraw

    w, h = max(64, w // 2 * 2), max(64, h // 2 * 2)
    if image_bytes:
        try:
            base = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        except Exception:
            base = None
    else:
        base = None
    if base is None:
        base = Image.new("RGB", (w, h))
        px = np.zeros((h, w, 3), dtype=np.uint8)
        px[..., 0] = np.linspace(20, 90, w, dtype=np.uint8)[None, :]
        px[..., 1] = np.linspace(20, 60, h, dtype=np.uint8)[:, None]
        px[..., 2] = 140
        base = Image.fromarray(px)
    scale = max(w / base.width, h / base.height) * 1.25
    big = base.resize((int(base.width * scale), int(base.height * scale)))
    frames = max(int(seconds * fps), 8)
    fd, path = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        with imageio.get_writer(path, fps=fps, codec="libx264", macro_block_size=2, quality=6) as wr:
            for i in range(frames):
                t = i / (frames - 1)
                z = 1.0 - 0.2 * t
                cw, ch = int(big.width * z), int(big.height * z)
                x0 = int((big.width - cw) * (0.3 + 0.4 * t))
                y0 = int((big.height - ch) / 2)
                fr = big.crop((x0, y0, x0 + cw, y0 + ch)).resize((w, h))
                d = ImageDraw.Draw(fr)
                d.rectangle((0, h - 28, w, h), fill=(0, 0, 0))
                d.text((8, h - 21), f"MOCK RENDER  {label[:60]}", fill=(255, 160, 80))
                wr.append_data(np.asarray(fr))
        return open(path, "rb").read()
    finally:
        os.unlink(path)


class MockProvider(Provider):
    name = "mock"
    label = "Mock (placeholder video)"
    expensive = False

    def available(self):
        return True, ""

    def upload(self, filename, data):
        self._last_upload = (filename, data)
        return filename

    def submit(self, api: dict, ctx: dict) -> str:
        jid = "mock-" + uuid.uuid4().hex[:10]
        shots = ctx.get("shots") or [{"label": "shot", "seconds": 3, "fps": 12, "w": 480, "h": 480, "image": ctx.get("start_image_bytes")}]
        job = {"state": "queued", "progress": 0.0, "message": "Queued", "outputs": [], "shots": shots, "delay": ctx.get("delay", 0.6)}
        _JOBS[jid] = job
        threading.Thread(target=self._work, args=(jid,), daemon=True).start()
        return jid

    def _work(self, jid: str):
        job = _JOBS[jid]
        shots = job["shots"]
        total_steps = 6 * len(shots)
        step = 0
        try:
            time.sleep(job["delay"])
            for si, s in enumerate(shots):
                job["state"] = "running"
                for phase in ("Loading models", "Encoding prompt", "Sampling (high noise)", "Sampling (low noise)", "Decoding VAE"):
                    job["message"] = f"Shot {si + 1}/{len(shots)}: {phase}"
                    time.sleep(job["delay"])
                    step += 1
                    job["progress"] = step / total_steps
                data = _render(s.get("image"), s.get("label", "shot"), min(s.get("seconds", 3), 4), min(s.get("fps", 12), 16), min(s.get("w", 480), 640), min(s.get("h", 480), 640))
                step += 1
                job["progress"] = step / total_steps
                job["outputs"].append(OutputFile(filename=f"mock_shot_{si + 1:02d}.mp4", data=data, kind="video", meta={"label": s.get("label", "")}))
            job.update(state="succeeded", progress=1.0, message="Done (mock)")
        except Exception as e:  # never crash the thread silently
            job.update(state="failed", message=f"Mock render failed: {e}")

    def status(self, job_id):
        j = _JOBS.get(job_id)
        if not j:
            return JobStatus("failed", 0, "Unknown mock job")
        return JobStatus(j["state"], j["progress"], j["message"])

    def outputs(self, job_id):
        return list(_JOBS.get(job_id, {}).get("outputs", []))
