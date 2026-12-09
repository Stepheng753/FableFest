"""Workflow runner: approval checkpoint, provider execution, credit fallback, outputs -> assets."""
from __future__ import annotations

import concurrent.futures as cf
import contextvars
import copy
import re
import threading
import time
import uuid

from . import costs, scriptlib
from . import stitch as stitcher
from . import storage, workflows
from .config import app_config
from .providers import CreditError, ProviderError, allowed, get_provider
from .providers.base import Provider

NATIVE_VIDEO_NODES = ("Wan22ImageToVideo",)


def _log(run: dict, msg: str) -> None:
    run.setdefault("log", []).append({"t": round(time.time(), 1), "msg": msg})


_cancelled: set[str] = set()   # run ids the user stopped; the worker checks this between steps


class RunCancelled(Exception):
    pass


def _check(run: dict) -> None:
    if run["id"] in _cancelled:
        raise RunCancelled()


def _save(pid: str, run: dict) -> None:
    if run["id"] in _cancelled:   # a stopped run stays stopped even if a worker thread saves late
        run.update(state="cancelled", message="Stopped")
    storage.save_run(pid, run)


def collect_inputs(pid: str):
    """Return (fields, values) for the project's workflow."""
    meta = storage.get_workflow_meta(pid)
    return meta.get("fields", []), storage.get_project(pid).get("inputs", {})


def start_run(pid: str, provider_name: str | None, values: dict | None, approved: bool = False, stitch: bool | None = None, music: str | None = None, only: list | None = None, regen: dict | None = None) -> dict:
    proj = storage.get_project(pid)
    provider_name = provider_name or proj.get("provider") or app_config().get("default_provider") or "gemini"
    if not allowed(provider_name):
        raise ProviderError(f"Provider '{provider_name}' is not available. Choose Gemini or Comfy Cloud.")
    provider = get_provider(provider_name)
    ok, why = provider.available()
    run = {"id": uuid.uuid4().hex[:10], "created": time.time(), "provider": provider_name, "requested_provider": provider_name,
           "state": "created", "progress": 0.0, "message": "", "warnings": [], "outputs": [], "log": [], "stitch": stitch, "music": music or "", "only": [str(x) for x in only] if only else None,
           "regen": {"text": bool((regen or {}).get("text")), "pictures": bool((regen or {}).get("pictures"))}}
    if not ok:
        raise ProviderError(f"{provider.label} is not set up: {why}")
    if values:
        storage.update_project(pid, inputs={**proj.get("inputs", {}), **values})
    if provider.expensive and not approved:
        shots = _native_nodes(pid, storage.get_graph(pid))
        if run["only"]:
            shots = [sh for sh in shots if sh["node"] in run["only"]]
            if not shots:
                raise ProviderError("That shot node was not found.")
        n = len(shots) or 1
        g0 = storage.get_graph(pid)
        npic = 0 if run["only"] else sum(1 for x in g0["nodes"] if x["type"] == "LoadImage" and provider.name == "gemini" and (run["regen"]["pictures"] or not any(w["name"] == "image" and w["value"] for w in x["widgets"]))
                                         and any(l["to"] == x["id"] and next(a for a in g0["nodes"] if a["id"] == l["from"])["type"] == "AIWriter" for l in g0["links"]))
        msg = f"{provider.label} renders cost credits: {n} shot render(s)" + (f" and {npic} picture(s) that have no image yet" if npic else "") + " will be submitted. Approve to continue."
        if provider.name == "gemini" and shots:
            res = provider.resolution
            secs = [min(max(sh["duration"], 3), 10 if sh["end_asset"] else 15) for sh in shots]
            est = [costs.estimate_video(res, round(x)) for x in secs]
            tot = None if any(e is None for e in est) else sum(est)
            msg = (f"Gemini Omni will render {n} shot(s), about {round(sum(secs))}s of {res} video with audio"
                   + (f", estimated cost about ${tot:.2f}" if tot is not None else ", price for this resolution not listed")
                   + ". This spends real money on your Google key. Approve to continue.")
        run.update(state="awaiting_approval", message=msg)
        _save(pid, run)
        return run
    _launch(pid, run)
    return run


def approve_run(pid: str, rid: str) -> dict | None:
    run = storage.get_run(pid, rid)
    if run and run["state"] == "awaiting_approval":
        _launch(pid, run)
    return run


def cancel_run(pid: str, rid: str) -> dict | None:
    run = storage.get_run(pid, rid)
    if run and run["state"] in ("awaiting_approval", "created"):
        run.update(state="cancelled", message="Cancelled")
        _save(pid, run)
    elif run and run["state"] in ("queued", "running"):
        _cancelled.add(rid)   # steps already sent to the AI finish (and are billed); nothing new is started
        run.update(state="cancelled", message="Stopped. Steps already sent to the AI may still finish in the background.")
        run["nodes"] = {k: ("waiting" if v == "running" else v) for k, v in (run.get("nodes") or {}).items()}
        storage.save_run(pid, run)
    return run


def _launch(pid: str, run: dict) -> None:
    run.update(state="queued", message="Starting")
    _save(pid, run)
    threading.Thread(target=_execute, args=(pid, run), daemon=True).start()


# ------------------------------------------------------------------
def _find_start_image(pid: str, api: dict | None, fields: list[dict], values: dict):
    """Return (asset_rel_or_name, bytes|None)."""
    for f in fields:
        if f.get("upload"):
            v = values.get(f["key"]) or f.get("default")
            if isinstance(v, str) and v:
                try:
                    p = storage.asset_path(pid, v)
                    if p.exists():
                        return v, p.read_bytes()
                except ValueError:
                    pass
                return v, None
    return None, None


def _native_shots(pid: str, graph: dict) -> list[dict]:
    """Agent-built graphs: one shot per Wan22ImageToVideo node (graph order)."""
    shots = []
    for n in graph.get("nodes", []):
        if n["type"] in NATIVE_VIDEO_NODES:
            w = {x["name"]: x["value"] for x in n.get("widgets", [])}
            img = None
            for l in graph.get("links", []):
                if l["to"] == n["id"]:
                    src = next((m for m in graph["nodes"] if m["id"] == l["from"] and m["type"] == "LoadImage"), None)
                    if src:
                        fn = next((x["value"] for x in src["widgets"] if x["name"] == "image"), None)
                        try:
                            p = storage.asset_path(pid, fn) if fn else None
                            img = p.read_bytes() if p and p.exists() else None
                        except ValueError:
                            img = None
            shots.append({"label": str(w.get("prompt", n["title"]))[:80], "seconds": float(w.get("duration", 3) or 3), "fps": 12,
                          "w": int(w.get("width", 480) or 480), "h": int(w.get("height", 480) or 480), "image": img})
    return shots


def _execute(pid: str, run: dict) -> None:
    provider: Provider = get_provider(run["provider"])
    try:
        _run_with(pid, run, provider)
    except RunCancelled:
        _log(run, "Stopped by the user")
        _save(pid, run)
    except CreditError as e:  # no silent fallback: tell the user plainly
        run["credit_error"] = True
        _fail(pid, run, f"Out of credits / billing problem on {provider.label}: {e}")
    except ProviderError as e:
        _fail(pid, run, str(e))
    except Exception as e:  # noqa: BLE001 - never crash the worker
        _fail(pid, run, f"Unexpected error: {type(e).__name__}: {e}")


def _fail(pid: str, run: dict, msg: str) -> None:
    run.update(state="failed", message=msg)
    _log(run, msg)
    _save(pid, run)


def _shot_api(template: dict, shot: dict, remote_image: str, prefix: str) -> dict:
    """Build a real Wan 2.2 API workflow for one shot from the bundled template + params.json."""
    params = template["params"]["params"]
    api = copy.deepcopy(template["api"])
    vals = {"start_image": remote_image, "prompt": shot["prompt"], "width": shot["width"], "height": shot["height"],
            "duration_seconds": shot["duration"], "turbo": shot["turbo"], "seed": shot["seed"]}
    for key, v in vals.items():
        if key in params:
            workflows.set_path(api, params[key]["path"], v)
    api[next(k for k, n in api.items() if n["class_type"] == "SaveVideo")]["inputs"]["filename_prefix"] = prefix
    return api


def _native_nodes(pid: str, graph: dict) -> list[dict]:
    """One entry per Wan22ImageToVideo node, in canvas order, with its connected Load Image asset."""
    out = []
    for n in graph.get("nodes", []):
        if n["type"] not in NATIVE_VIDEO_NODES:
            continue
        w = {x["name"]: x["value"] for x in n.get("widgets", [])}
        asset, end_asset = None, None
        for l in graph.get("links", []):
            if l["to"] == n["id"]:
                src = next((m for m in graph["nodes"] if m["id"] == l["from"] and m["type"] == "LoadImage"), None)
                if src:
                    val = next((x["value"] for x in src["widgets"] if x["name"] == "image"), None)
                    if l["toSlot"] == 1:
                        end_asset = val
                    else:
                        asset = val
        seed = int(w.get("noise_seed") or 0) or __import__("random").randint(0, 2**50)
        out.append({"node": n["id"], "title": n["title"], "asset": asset or "", "end_asset": end_asset or "", "prompt": str(scriptlib.prompt_for(graph, n) or w.get("prompt", "")),
                    "width": int(w.get("width") or 640), "height": int(w.get("height") or 640), "duration": float(w.get("duration") or 5),
                    "turbo": bool(w.get("enable_turbo_mode", True)), "seed": seed})
    return out


def _run_native_real(pid: str, run: dict, provider: Provider, shots: list[dict]) -> None:
    """Agent-built graph on a real provider: one Wan 2.2 job per shot (submitted together), then optional stitch."""
    template = workflows.load_template("wan22_i2v")
    proj = storage.get_project(pid)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", proj["name"]).strip("_")[:24] or "film"
    for i, sh in enumerate(shots, 1):
        if not sh["asset"]:
            raise ProviderError(f"Shot {i} ({sh['title']}) has no start image. Drag an image from the asset panel onto its Load Image node.")
        try:
            sh["bytes"] = storage.asset_path(pid, sh["asset"]).read_bytes()
        except (OSError, ValueError):
            raise ProviderError(f"Shot {i}: image '{sh['asset']}' was not found in the asset manager.") from None
    run.update(state="running", message=f"Submitting {len(shots)} shot(s) to {provider.label}")
    _save(pid, run)
    jobs = []
    for i, sh in enumerate(shots, 1):
        _log(run, f"Shot {i}: uploading {sh['asset']}")
        remote = provider.upload(sh["asset"].split("/")[-1], sh["bytes"])
        api = _shot_api(template, sh, remote, f"video/{slug}_shot{i:02d}")
        jobs.append({"i": i, "id": provider.submit(api, {}), "done": False})
        _log(run, f"Shot {i}: submitted job {jobs[-1]['id']}")
    run["jobs"] = [j["id"] for j in jobs]
    deadline = time.time() + 30 * 60
    saved: list[str] = []
    while not all(j["done"] for j in jobs):
        prog = 0.0
        for j in jobs:
            if j["done"]:
                prog += 1
                continue
            st = provider.status(j["id"])
            if st.state == "failed":
                raise ProviderError(f"Shot {j['i']} failed: {st.message or 'job failed'}")
            if st.state == "succeeded":
                vids = [o for o in provider.outputs(j["id"]) if o.kind == "video"]
                if not vids:
                    raise ProviderError(f"Shot {j['i']} finished but returned no video")
                rel = storage.save_asset(pid, f"Films/{slug}_shot{j['i']:02d}.mp4", vids[0].data)
                storage.set_asset_meta(pid, rel["path"], kind="shot", node=shots[j["i"] - 1]["node"])
                j.update(done=True, path=rel["path"])
                saved.append(rel)
                prog += 1
                _log(run, f"Shot {j['i']} done")
            else:
                prog += st.progress
        done_n = sum(j["done"] for j in jobs)
        run.update(progress=prog / len(jobs), message=f"{done_n}/{len(jobs)} shots rendered")
        _save(pid, run)
        if time.time() > deadline:
            raise ProviderError("Timed out waiting for shots")
        if not all(j["done"] for j in jobs):
            time.sleep(4.0)
    ordered = [j["path"] for j in sorted(jobs, key=lambda j: j["i"])]
    _finish(pid, run, saved, ordered, slug)


def _read_asset(pid: str, rel: str, what: str) -> bytes | None:
    if not rel:
        return None
    try:
        return storage.asset_path(pid, rel).read_bytes()
    except (OSError, ValueError):
        raise ProviderError(f"{what}: image '{rel}' was not found in the asset manager.") from None


def _run_native_gemini(pid: str, run: dict, provider, all_shots: list[dict]) -> None:
    """Gemini Omni: one video per shot (first frame, optional last frame, text prompt with dialogue/sound), 2 at a time.
    run["only"] = node ids: render just those shots (the rest keep their existing clips), then re-stitch from every shot's newest clip."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", storage.get_project(pid)["name"]).strip("_")[:24] or "film"
    only = run.get("only")
    todo = [(i, sh) for i, sh in enumerate(all_shots, 1) if not only or sh["node"] in only]
    if not todo:
        raise ProviderError("That shot node was not found.")
    for i, sh in todo:
        if not sh["prompt"].strip() or scriptlib.PLACEHOLDER_MARK in sh["prompt"]:
            raise ProviderError(f"Shot {i} ({sh['title']}) has no prompt yet: the script has not been written.")
        sh["first"] = _read_asset(pid, sh["asset"], f"Shot {i} start")
        sh["last"] = _read_asset(pid, sh["end_asset"], f"Shot {i} end")
    run.update(state="running", message=f"Rendering {len(todo)} shot(s) with Gemini Omni")
    _mark(pid, run, [sh["node"] for _, sh in todo], "waiting")

    def work(i: int, sh: dict) -> tuple[int, bytes]:
        _check(run)
        _mark(pid, run, [sh["node"]], "running")   # only the shots really being rendered right now glow
        aspect = "9:16" if sh["height"] > sh["width"] else "16:9"
        return i, provider.generate_video(sh["prompt"], sh["first"], sh["last"], sh["duration"], aspect)

    done: dict[int, str] = {}
    saved: list = []
    with cf.ThreadPoolExecutor(max_workers=2) as ex:
        futs = [ex.submit(contextvars.copy_context().run, work, i, sh) for i, sh in todo]
        for f in cf.as_completed(futs):
            try:
                i, data = f.result()
            except Exception:
                for g in futs:
                    g.cancel()
                raise
            rel = storage.save_asset(pid, f"Films/{slug}_shot{i:02d}.mp4", data)  # a re-render gets a new file (…_shot01_1.mp4); the old clip is kept
            storage.set_asset_meta(pid, rel["path"], kind="shot", node=all_shots[i - 1]["node"])
            done[i] = rel["path"]
            saved.append(rel)
            run.update(progress=len(done) / len(todo), message=f"{len(done)}/{len(todo)} shots rendered")
            _log(run, f"Shot {i} done")
            _mark(pid, run, [all_shots[i - 1]["node"]], "done")
    if only:  # stitch the whole film from each shot's newest clip
        latest = storage.node_previews(pid)
        ordered = [latest[sh["node"]] for sh in all_shots if sh["node"] in latest]
        if len(ordered) < len(all_shots):
            run["warnings"].append("Not all shots have a clip yet, so the film was not re-stitched.")
            ordered = []
    else:
        ordered = [done[i] for i in sorted(done)]
    _finish(pid, run, saved, ordered, slug)


def _stitch_cfg(pid: str, slug: str, want, music):
    """Stitch settings from the canvas: the Stitch Film node (film name) and the Music node wired into it."""
    graph = storage.get_graph(pid)
    node = next((n for n in graph.get("nodes", []) if n["type"] == "StitchFilm"), None)
    film = f"{slug}_film"
    if node:  # the canvas is the source of truth
        want = True
        w = {x["name"]: x["value"] for x in node.get("widgets", [])}
        film = f"{str(w.get('name') or slug).strip() or slug}_film"
        music = None
        for l in graph.get("links", []):
            if l["to"] == node["id"] and node["inputs"][l["toSlot"]]["type"] == "AUDIO":
                src = next((m for m in graph["nodes"] if m["id"] == l["from"]), None)
                music = next((x["value"] for x in (src or {}).get("widgets", []) if x["name"] == "audio"), None) or None
    return node, film, want, music


def stitch_existing(pid: str) -> dict:
    """Join each shot's newest existing clip into the film (no rendering, no cost)."""
    shots = _native_nodes(pid, storage.get_graph(pid))
    if not shots:
        raise ValueError("There are no shots on the canvas.")
    latest = storage.node_previews(pid)
    missing = [sh["title"] for sh in shots if sh["node"] not in latest]
    if missing:
        raise ValueError(f"No rendered clip yet for: {', '.join(missing)}. Render those shots first.")
    slug = re.sub(r"[^A-Za-z0-9]+", "_", storage.get_project(pid)["name"]).strip("_")[:24] or "film"
    node, film, _, music = _stitch_cfg(pid, slug, True, None)
    out = stitcher.stitch(pid, [latest[sh["node"]] for sh in shots], film, music)
    if node:
        storage.set_asset_meta(pid, out["path"], kind="film", node=node["id"])
    return out


def _finish(pid: str, run: dict, saved: list, ordered: list[str], slug: str) -> None:
    _check(run)
    node, film, want, music = _stitch_cfg(pid, slug, run.get("stitch"), run.get("music") or None)
    if (want is None or want) and (len(ordered) >= 2 or (ordered and music)):
        run.update(message="Stitching clips into one film")
        _mark(pid, run, [node["id"]] if node else [], "running")
        try:
            out = stitcher.stitch(pid, ordered, film, music)
            saved.append(out)
            if node:  # the Stitch Film node plays its newest film
                storage.set_asset_meta(pid, out["path"], kind="film", node=node["id"])
        except ValueError as e:
            run["warnings"].append(f"Could not stitch the film: {e}")
        _mark(pid, run, [node["id"]] if node else [], "done")
    run.update(state="succeeded", progress=1.0, outputs=saved, message=f"Done: {len(saved)} file(s) added to the asset manager")
    _log(run, run["message"])
    _save(pid, run)
    film = next((o["path"] for o in saved if "_film" in o["path"]), "") or next((o["path"] for o in saved if o["path"].endswith(".mp4")), "")
    storage.save_snapshot(pid, f"Run {run['id'][:6]} result", run["id"], film)


_mark_lock = threading.Lock()


def _mark(pid: str, run: dict, ids, state: str) -> None:
    """Per-node run state shown on the canvas: waiting | running | done | failed."""
    with _mark_lock:
        d = run.setdefault("nodes", {})
        for i in ids:
            d[i] = state
        _save(pid, run)


def _parallel(items: list, fn, workers: int = 2) -> list:
    """Run fn(item) for every item, two at a time, keeping results in order; the first failure stops the rest."""
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(contextvars.copy_context().run, fn, it) for it in items]
        try:
            return [f.result() for f in futs]
        except Exception:
            for f in futs:
                f.cancel()
            raise


def _prepare(pid: str, run: dict, provider: Provider) -> None:
    """Before the shots render: the script writer fills the Script node, image-prompt writers write, and pictures with a wired prompt are generated."""
    from . import agent, writer
    g = storage.get_graph(pid)
    by = {n["id"]: n for n in g["nodes"]}
    val = lambda n, k: str(next((w["value"] for w in n["widgets"] if w["name"] == k), "") or "")   # noqa: E731
    setw = lambda n, k, v: [w.__setitem__("value", v) for w in n["widgets"] if w["name"] == k]   # noqa: E731
    outs = lambda n: [by[l["to"]] for l in g["links"] if l["from"] == n["id"]]   # noqa: E731
    writers = [n for n in g["nodes"] if n["type"] == "AIWriter"]
    rg = run.get("regen") or {}   # what the user asked to redo even if it already exists
    script_jobs = [(w, sc) for w in writers if val(w, "mode") == "script" for sc in outs(w) if sc["type"] == "ScriptNote" and (rg.get("text") or scriptlib.is_placeholder(sc.get("note")))]
    other = [w for w in writers if val(w, "mode") != "script" and (rg.get("text") or not val(w, "result").strip()) and val(w, "instruction").strip() and outs(w)]
    pics = [n for n in g["nodes"] if n["type"] == "LoadImage" and provider.name == "gemini" and (rg.get("pictures") or not val(n, "image")) and any(
        l["to"] == n["id"] and by[l["from"]]["type"] == "AIWriter" for l in g["links"])]
    shots = [n for n in g["nodes"] if n["type"] in NATIVE_VIDEO_NODES or n["type"] == "StitchFilm"]
    waiting = {n["id"] for w, sc in script_jobs for n in (w, sc)} | {w["id"] for w in other} | {p["id"] for p in pics} | {n["id"] for n in shots}
    run["nodes"] = {n["id"]: ("waiting" if n["id"] in waiting else "done") for n in g["nodes"]}
    run.update(state="running", message="Preparing the workflow")
    _save(pid, run)
    cur: list = []
    try:
        with costs.project_ctx(pid):
            for w, sc in script_jobs:
                _check(run)
                cur = [w["id"], sc["id"]]
                _mark(pid, run, cur, "running")
                _log(run, f"{w['title']}: writing the script")
                text = writer.write(pid, "script", val(w, "instruction"), g, w["id"])
                setw(w, "result", text)
                sc["note"] = text
                if sc.get("source"):
                    storage.asset_path(pid, sc["source"]).write_text(text)
                scriptlib.apply_to_graph(g)
                storage.save_graph(pid, g)
                _mark(pid, run, cur, "done")
            cur = []   # the steps below mark their own nodes
            def write_one(w):   # the image-prompt writers do not depend on each other, so they write two at a time
                _check(run)
                _mark(pid, run, [w["id"]], "running")
                _log(run, f"{w['title']}: writing")
                try:
                    text = writer.write(pid, val(w, "mode") or "shot", val(w, "instruction"), g, w["id"])
                except Exception:
                    _mark(pid, run, [w["id"]], "failed")
                    raise
                _mark(pid, run, [w["id"]], "done")
                return w, text
            for w, text in _parallel(other, write_one):
                setw(w, "result", text)
            if other:
                scriptlib.apply_to_graph(g)
                storage.save_graph(pid, g)
            chars = [f["path"] for f in storage.list_assets(pid)["files"] if f["path"].startswith("Characters/") and f["kind"] == "image"][:4]

            def draw_one(p):   # likewise the pictures: each only needs its own prompt
                _check(run)
                prompt = val(p, "prompt").strip()
                _mark(pid, run, [p["id"]], "running")
                try:
                    if not prompt:
                        raise ProviderError(f"{p['title']} has no prompt to generate from.")
                    _log(run, f"{p['title']}: generating the picture")
                    res = agent.Tools(pid).t_generate_image(prompt, p["title"] or "image", "Scenes", chars)
                except Exception:
                    _mark(pid, run, [p["id"]], "failed")
                    raise
                _mark(pid, run, [p["id"]], "done")
                return p, res["saved_to"]
            for p, path in _parallel(pics, draw_one):
                setw(p, "image", path)
            if pics:
                storage.save_graph(pid, g)
    except Exception:
        _mark(pid, run, cur, "failed")
        raise


def _run_with(pid: str, run: dict, provider: Provider) -> None:
    storage.save_snapshot(pid, f"Before run {run['id'][:6]}", run["id"])   # keep the previous result: a run changes prompts, pictures and clips on the canvas
    if not run.get("only"):
        _prepare(pid, run, provider)   # script, image prompts and pictures are made on the spot, before the shots are read
    _check(run)
    graph = storage.get_graph(pid)
    native = _native_nodes(pid, graph)
    if provider.name == "gemini":
        if not native:
            raise ProviderError("Nothing to render: add shots (Image to Video nodes), for example by asking the agent to build shots.")
        with costs.project_ctx(pid):
            return _run_native_gemini(pid, run, provider, native)
    if native and provider.name != "mock" and not storage.get_api(pid):
        return _run_native_real(pid, run, provider, native)
    meta = storage.get_workflow_meta(pid)
    fields = meta.get("fields", [])
    values = storage.get_project(pid).get("inputs", {})
    api = storage.get_api(pid)
    ctx: dict = {}
    if api is None and graph.get("nodes"):
        api = {}
    if api:
        api = workflows.apply_inputs(api, fields, values)
        api = workflows.sync_graph_widgets(api, graph)
    img_name, img_bytes = _find_start_image(pid, api, fields, values)
    shots = _native_shots(pid, graph)
    if shots:
        ctx["shots"] = shots
    elif img_bytes:
        ctx["start_image_bytes"] = img_bytes
    if not api and not shots and provider.name != "mock":
        raise ProviderError("Nothing to execute: this workflow has no API-format export.")
    if provider.name != "mock" and img_bytes and img_name:
        _log(run, "Uploading start image")
        remote = provider.upload(img_name.split("/")[-1], img_bytes)
        for f in fields:
            if f.get("upload") and f.get("path"):
                workflows.set_path(api, f["path"], remote)
    if api:
        w = next((values.get(f["key"], f.get("default")) for f in fields if f["key"] == "prompt"), None)
        if w and not shots:
            ctx["shots"] = [{"label": str(w)[:80], "seconds": float(values.get("duration_seconds", 4) or 4), "fps": 12,
                             "w": int(values.get("width", 480) or 480), "h": int(values.get("height", 480) or 480), "image": img_bytes}]
    run.update(state="running", message=f"Submitting to {provider.label}")
    _save(pid, run)
    jid = provider.submit(api or {}, ctx)
    run["job_id"] = jid
    _log(run, f"Submitted job {jid}")
    deadline = time.time() + 12 * 60
    while True:
        st = provider.status(jid)
        run.update(progress=st.progress, message=st.message, state="running")
        _save(pid, run)
        if st.state == "succeeded":
            break
        if st.state == "failed":
            raise ProviderError(st.message or "Job failed")
        if time.time() > deadline:
            raise ProviderError("Timed out waiting for the job")
        time.sleep(1.0 if provider.name == "mock" else 4.0)
    outs = provider.outputs(jid)
    saved = []
    for o in outs:
        folder = "Films" if o.kind == "video" else "Scenes"
        rel = storage.save_asset(pid, f"{folder}/{o.filename}", o.data)
        saved.append(rel)
    ordered = [r["path"] for r in saved if r["kind"] == "video"]
    slug = re.sub(r"[^A-Za-z0-9]+", "_", storage.get_project(pid)["name"]).strip("_")[:24] or "film"
    _finish(pid, run, saved, ordered if shots else [], slug)
