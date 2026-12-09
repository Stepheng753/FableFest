"""Concatenate project videos into one film with the bundled ffmpeg (no system install needed)."""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg

from . import storage


def _size(ffmpeg: str, path: Path) -> tuple[int, int]:
    out = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr
    m = re.search(r"Video:.*?,\s(\d{2,5})x(\d{2,5})", out)
    if not m:
        raise ValueError(f"{path.name} is not a readable video")
    return int(m.group(1)) // 2 * 2, int(m.group(2)) // 2 * 2


def _has_audio(ffmpeg: str, path: Path) -> bool:
    return "Audio:" in subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True).stderr


def stitch(pid: str, paths: list[str], name: str = "film", music: str | None = None) -> dict:
    """Join clips in order. With `music` (an audio asset path) it is mixed under the clips' own audio
    (or becomes the soundtrack if the clips are silent)."""
    if len(paths) < 2 and not (paths and music):
        raise ValueError("Pick at least two videos to stitch (or one video plus music)")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    files = []
    for rel in paths:
        p = storage.asset_path(pid, rel)
        if not p.is_file():
            raise ValueError(f"Not found: {rel}")
        files.append(p)
    mfile = None
    if music:
        mfile = storage.asset_path(pid, music)
        if not mfile.is_file():
            raise ValueError(f"Music not found: {music}")
    w, h = _size(ffmpeg, files[0])
    audio = all(_has_audio(ffmpeg, f) for f in files)
    fc, labels = [], ""
    for i, _ in enumerate(files):
        fc.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,format=yuv420p[v{i}]")
        labels += f"[v{i}]" + (f"[{i}:a]" if audio else "")
    fc.append(f"{labels}concat=n={len(files)}:v=1:a={1 if audio else 0}[v]" + ("[a]" if audio else ""))
    mi = len(files)  # index of the music input
    if mfile and audio:
        fc.append(f"[{mi}:a]volume=0.3[m];[a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]")
        amap = "[aout]"
    elif mfile:
        fc.append(f"[{mi}:a]anull[aout]")
        amap = "[aout]"
    else:
        amap = "[a]" if audio else None
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as t:
        out = Path(t.name)
    try:
        cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error"]
        for f in files + ([mfile] if mfile else []):
            cmd += ["-i", str(f)]
        cmd += ["-filter_complex", ";".join(fc), "-map", "[v]"] + (["-map", amap] if amap else []) + \
               (["-c:a", "aac", "-b:a", "160k"] if amap else []) + (["-shortest"] if mfile and not audio else []) + \
               ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", str(out)]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if r.returncode != 0:
            raise ValueError("ffmpeg failed: " + r.stderr.strip()[-300:])
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "film"
        return storage.save_asset(pid, f"Films/{safe}.mp4", out.read_bytes())
    finally:
        out.unlink(missing_ok=True)
