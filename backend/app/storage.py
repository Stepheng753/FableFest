"""Simple filesystem storage: projects, assets, workflow graph, memory, runs."""
from __future__ import annotations

import json
import mimetypes
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path

from .config import DATA_DIR, app_config

_lock = threading.RLock()
DEFAULT_FOLDERS = ["Audio", "Characters", "Episodes", "Films", "Scenes"]


def _pdir(pid: str) -> Path:
    if not pid.replace("-", "").isalnum():
        raise ValueError("bad project id")
    return DATA_DIR / "projects" / pid


def _read(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1))
    tmp.replace(p)


def safe_rel(rel: str) -> str:
    parts = [x for x in rel.replace("\\", "/").split("/") if x not in ("", ".", "..")]
    return "/".join(parts)


# ---- projects
def list_projects() -> list[dict]:
    out = []
    base = DATA_DIR / "projects"
    if base.exists():
        for d in sorted(base.iterdir()):
            m = _read(d / "project.json", None)
            if m:
                out.append({**m, **asset_stats(m["id"])})
    return sorted(out, key=lambda x: x.get("updated", 0), reverse=True)


def create_project(name: str = "Untitled project") -> dict:
    pid = uuid.uuid4().hex[:12]
    d = _pdir(pid)
    (d / "assets").mkdir(parents=True)
    for f in DEFAULT_FOLDERS:
        (d / "assets" / f).mkdir()
    meta = {"id": pid, "name": name, "created": time.time(), "updated": time.time(), "provider": app_config().get("default_provider", "gemini"), "inputs": {}}
    _write(d / "project.json", meta)
    (d / "memory.md").write_text("# Project memory\n\nNotes the agent should remember about this project.\n")
    _write(d / "graph.json", {"nodes": [], "links": [], "subgraphs": {}})
    return meta


def get_project(pid: str) -> dict | None:
    m = _read(_pdir(pid) / "project.json", None)
    return {**m, **asset_stats(pid)} if m else None


def update_project(pid: str, **fields) -> dict | None:
    with _lock:
        m = _read(_pdir(pid) / "project.json", None)
        if not m:
            return None
        m.update(fields)
        m["updated"] = time.time()
        _write(_pdir(pid) / "project.json", m)
        return get_project(pid)


def delete_project(pid: str) -> None:
    shutil.rmtree(_pdir(pid), ignore_errors=True)


# ---- graph / workflow / memory
def get_graph(pid: str) -> dict:
    return _read(_pdir(pid) / "graph.json", {"nodes": [], "links": [], "subgraphs": {}})


def save_graph(pid: str, graph: dict) -> None:
    with _lock:
        _write(_pdir(pid) / "graph.json", graph)
        update_project(pid)


def get_api(pid: str) -> dict | None:
    return _read(_pdir(pid) / "api.json", None)


def save_api(pid: str, api: dict | None) -> None:
    p = _pdir(pid) / "api.json"
    if api is None:
        p.unlink(missing_ok=True)
    else:
        _write(p, api)


def get_workflow_meta(pid: str) -> dict:
    return _read(_pdir(pid) / "workflow_meta.json", {})


def save_workflow_meta(pid: str, meta: dict) -> None:
    _write(_pdir(pid) / "workflow_meta.json", meta)


def get_memory(pid: str) -> str:
    p = _pdir(pid) / "memory.md"
    return p.read_text() if p.exists() else ""


def save_memory(pid: str, text: str) -> None:
    (_pdir(pid) / "memory.md").write_text(text)


def get_chat(pid: str) -> list:
    return _read(_pdir(pid) / "chat.json", [])


def save_chat(pid: str, msgs: list) -> None:
    _write(_pdir(pid) / "chat.json", msgs[-60:])


# ---- assets
def assets_root(pid: str) -> Path:
    return _pdir(pid) / "assets"


def _kind(name: str) -> str:
    mt = (mimetypes.guess_type(name)[0] or "").split("/")[0]
    if mt in ("image", "video", "audio"):
        return mt
    return "file"


def list_assets(pid: str) -> dict:
    root = assets_root(pid)
    folders, files = [], []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            folders.append(rel)
        else:
            st = p.stat()
            files.append({"path": rel, "name": p.name, "folder": p.parent.relative_to(root).as_posix().replace(".", ""),
                          "size": st.st_size, "kind": _kind(p.name), "modified": st.st_mtime})
    return {"folders": folders, "files": files}


def asset_stats(pid: str) -> dict:
    a = list_assets(pid)
    return {"file_count": len(a["files"]), "folder_count": len(a["folders"]), "total_size": sum(f["size"] for f in a["files"])}


def asset_path(pid: str, rel: str) -> Path:
    p = (assets_root(pid) / safe_rel(rel)).resolve()
    if not str(p).startswith(str(assets_root(pid).resolve())):
        raise ValueError("bad path")
    return p


def save_asset(pid: str, rel: str, data: bytes) -> dict:
    rel = safe_rel(rel)
    p = asset_path(pid, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        stem, suf, i = p.stem, p.suffix, 1
        while p.exists():
            p = p.with_name(f"{stem}_{i}{suf}")
            i += 1
    p.write_bytes(data)
    update_project(pid)
    return {"path": p.relative_to(assets_root(pid)).as_posix(), "name": p.name, "size": len(data), "kind": _kind(p.name)}


def make_folder(pid: str, rel: str) -> None:
    asset_path(pid, rel).mkdir(parents=True, exist_ok=True)


def delete_asset(pid: str, rel: str) -> None:
    p = asset_path(pid, rel)
    if p.is_dir():
        shutil.rmtree(p)
    else:
        p.unlink(missing_ok=True)


def import_zip(pid: str, data: bytes) -> int:
    import io

    n = 0
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir() or info.file_size > 500 * 1024 * 1024:
                continue
            rel = safe_rel(info.filename)
            if not rel or rel.startswith("__MACOSX"):
                continue
            save_asset(pid, rel, z.read(info))
            n += 1
    return n


# ---- runs
def save_run(pid: str, run: dict) -> None:
    with _lock:
        _write(_pdir(pid) / "runs" / f"{run['id']}.json", run)


def get_run(pid: str, rid: str) -> dict | None:
    return _read(_pdir(pid) / "runs" / f"{safe_rel(rid)}.json", None)


def list_runs(pid: str) -> list[dict]:
    d = _pdir(pid) / "runs"
    runs = [_read(p, {}) for p in d.glob("*.json")] if d.exists() else []
    return sorted([r for r in runs if r], key=lambda r: r.get("created", 0), reverse=True)


# ---- generation metadata: the prompt behind each generated asset (assets_meta.json next to the project)
def asset_meta(pid: str) -> dict:
    f = _pdir(pid) / "assets_meta.json"
    try:
        return json.loads(f.read_text())
    except (OSError, ValueError):
        return {}


def set_asset_meta(pid: str, rel: str, **meta) -> None:
    m = asset_meta(pid)
    m[rel] = {**m.get(rel, {}), **meta, "t": time.time()}
    (_pdir(pid) / "assets_meta.json").write_text(json.dumps(m, indent=1))


def node_previews(pid: str) -> dict:
    """{node id: newest rendered clip path} for shot nodes (clips that still exist)."""
    best: dict = {}
    for rel, m in asset_meta(pid).items():
        nid = m.get("node")
        if nid is None or not asset_path(pid, rel).exists():
            continue
        if nid not in best or m["t"] > best[nid][0]:
            best[nid] = (m["t"], rel)
    return {k: v[1] for k, v in best.items()}


def clear_node_previews(pid: str) -> None:
    m = asset_meta(pid)
    for v in m.values():
        v.pop("node", None)
    (_pdir(pid) / "assets_meta.json").write_text(json.dumps(m, indent=1))


# ---- history: saved versions of the workflow and what it produced (prompts, pictures, clips, film), so a new run never overwrites the old one
def _hist_dir(pid: str) -> Path:
    d = _pdir(pid) / "history"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_history(pid: str) -> list[dict]:
    snaps = [_read(p, {}) for p in _hist_dir(pid).glob("*.json")]
    snaps = [x for x in snaps if x]
    return sorted(snaps, key=lambda x: x.get("created", 0), reverse=True)


def save_snapshot(pid: str, label: str, run_id: str = "", film: str = "", force: bool = False) -> dict | None:
    """Store the current graph + the clip shown on each shot. Skipped if nothing changed since the newest snapshot (unless forced) or the canvas is empty."""
    import hashlib

    g, prev = get_graph(pid), node_previews(pid)
    if not g.get("nodes"):
        return None
    h = hashlib.sha1(json.dumps([g, prev], sort_keys=True).encode()).hexdigest()[:12]
    latest = list_history(pid)
    if latest and latest[0].get("hash") == h and not force:
        return None
    if not film:   # no film given: use the newest stitched film that still exists
        films = sorted(((v.get("t", 0), k) for k, v in asset_meta(pid).items() if v.get("kind") == "film" and asset_path(pid, k).exists()), reverse=True)
        film = films[0][1] if films else ""
    snap = {"id": uuid.uuid4().hex[:10], "created": time.time(), "label": label, "run": run_id, "hash": h, "graph": g, "previews": prev, "film": film,
            "counts": {"shots": sum(n["type"] == "Wan22ImageToVideo" for n in g["nodes"]), "clips": len(prev)}}
    with _lock:
        _write(_hist_dir(pid) / f"{snap['id']}.json", snap)
    return snap


def get_snapshot(pid: str, sid: str) -> dict | None:
    return _read(_hist_dir(pid) / f"{safe_rel(sid)}.json", None)


def delete_snapshot(pid: str, sid: str) -> None:
    (_hist_dir(pid) / f"{safe_rel(sid)}.json").unlink(missing_ok=True)


def restore_snapshot(pid: str, sid: str) -> bool:
    """Put a saved version back on the canvas, with its clips on the shot nodes. The current state is saved first so nothing is lost."""
    snap = get_snapshot(pid, sid)
    if not snap:
        return False
    save_snapshot(pid, "Before restoring " + snap["label"])
    save_graph(pid, snap["graph"])
    clear_node_previews(pid)
    for nid, rel in (snap.get("previews") or {}).items():
        if asset_path(pid, rel).exists():
            set_asset_meta(pid, rel, node=nid)
    return True
