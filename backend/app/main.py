from __future__ import annotations

import json
import mimetypes
import os
import re
from contextlib import asynccontextmanager

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from . import agent, auth, costs, runner, scriptlib, storage, stitch, workflows
from .config import app_config, startup_problems
from .providers import CreditError, ProviderError, provider_list

@asynccontextmanager
async def _lifespan(_: FastAPI):
    # FABLEFEST_STARTUP_CHECKS=off is for tests only
    if os.environ.get("FABLEFEST_STARTUP_CHECKS", "on").lower() != "off":
        problems = startup_problems()
        if problems:
            raise RuntimeError("FableFest will not start: " + "; ".join(problems))
    yield


app = FastAPI(title="FableFest API", lifespan=_lifespan, docs_url="/api/docs", redoc_url="/api/redoc",
              openapi_url="/api/openapi.json", swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect")
app.add_middleware(CORSMiddleware, allow_origins=app_config()["cors_origins"], allow_methods=["*"], allow_headers=["*"])


def _proj(pid: str) -> dict:
    p = storage.get_project(pid)
    if not p:
        raise HTTPException(404, "Project not found")
    return p


_OPEN_API = ("/api/health", "/api/auth/")

# What a visitor without the password may read: enough to look around the projects. Chat and spend stay private,
# and anything that is not a GET (edits, uploads, deletes, every AI call) needs the password.
_PUBLIC_GET = re.compile(r"^/api/(providers|catalog|projects(/[^/]+(/(assets|asset-meta|previews|memory|workflow|history|files/.+|runs(/[^/]+)?))?)?)$")


@app.middleware("http")
async def _lock(request: Request, call_next):
    """Viewing projects is open to everyone; changing anything or calling an AI needs the shared password's session cookie."""
    path = request.url.path
    if auth.enabled() and path.startswith("/api") and request.method != "OPTIONS" and not path.startswith(_OPEN_API) and not (request.method == "GET" and _PUBLIC_GET.match(path)):
        if not auth.valid(request.cookies.get(auth.COOKIE)):
            return JSONResponse({"detail": "locked", "configured": auth.password() is not None}, status_code=401)
    return await call_next(request)


@app.get("/api/auth/status")
def auth_status(request: Request):
    return {"authed": (not auth.enabled()) or auth.valid(request.cookies.get(auth.COOKIE)), "configured": (not auth.enabled()) or auth.password() is not None}


@app.post("/api/auth/login")
def auth_login(request: Request, body: dict = Body(...)):
    ip = request.client.host if request.client else "?"
    if ip in ("127.0.0.1", "::1") and request.headers.get("x-forwarded-for"):   # behind our own nginx: lock out the real visitor, not the proxy
        ip = request.headers["x-forwarded-for"].split(",")[0].strip()
    wait = auth.locked_out(ip)
    if wait:
        raise HTTPException(429, f"Too many wrong passwords. Try again in {wait} seconds.")
    if auth.password() is None:
        raise HTTPException(503, "No password is set yet. The owner needs to set one in config/credentials/access.json.")
    if not auth.attempt(ip, str(body.get("password") or "")):
        raise HTTPException(401, "That password is not right.")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(auth.COOKIE, auth.make_token(), max_age=auth.TTL, httponly=True, samesite="lax", secure=request.headers.get("x-forwarded-proto") == "https")
    return resp


@app.post("/api/auth/logout")
def auth_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE)
    return resp


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/providers")
def providers():
    return {"default": app_config().get("default_provider", "gemini"), "providers": provider_list()}


@app.get("/api/catalog")
def catalog():
    return agent.catalog_list()


# ------------------------------------------------------------ projects
@app.get("/api/projects")
def projects():
    return storage.list_projects()


@app.post("/api/projects")
def create_project(body: dict = Body(default={})):
    p = storage.create_project(body.get("name") or "Untitled project")
    if body.get("template"):
        _apply_template(p["id"], body["template"])
    return storage.get_project(p["id"])


@app.patch("/api/projects/{pid}")
def patch_project(pid: str, body: dict = Body(...)):
    _proj(pid)
    allowed = {k: v for k, v in body.items() if k in ("name", "provider", "inputs")}
    return storage.update_project(pid, **allowed)


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return _proj(pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    _proj(pid)
    storage.delete_project(pid)
    return {"ok": True}


# ------------------------------------------------------------ assets
@app.get("/api/projects/{pid}/assets")
def assets(pid: str):
    _proj(pid)
    return storage.list_assets(pid)


@app.post("/api/projects/{pid}/regenerate")
def regenerate(pid: str, body: dict = Body(default={})):
    """Re-make a generated image or music track from its (optionally edited) prompt, overwriting the file in place so nodes keep working."""
    _proj(pid)
    path = body.get("path", "")
    m = storage.asset_meta(pid).get(path) or {}
    prompt = (body.get("prompt") or m.get("prompt") or "").strip()
    if m.get("kind") not in ("image", "music") or not prompt:
        raise HTTPException(400, "Only images and music made by the agent can be regenerated, and they need a prompt.")
    t = agent.Tools(pid)
    try:
        with costs.project_ctx(pid):
            if m["kind"] == "image":
                refs = []
                for r in m.get("references") or []:
                    rp = storage.asset_path(pid, r)
                    if r != path and rp.is_file():
                        refs.append(rp.read_bytes())
                data, _ = t._gemini().generate_image(prompt, refs, m.get("aspect", "16:9"), m.get("size", "1K"))
            else:
                data, _ = t._gemini().generate_music(prompt)
    except CreditError as e:
        raise HTTPException(402, f"Out of credits / billing problem: {e}")
    except (ProviderError, ValueError) as e:
        raise HTTPException(400, str(e))
    storage.asset_path(pid, path).write_bytes(data)
    storage.set_asset_meta(pid, path, prompt=prompt)
    return {"path": path, "prompt": prompt}


@app.get("/api/projects/{pid}/asset-meta")
def asset_meta(pid: str):
    _proj(pid)
    return storage.asset_meta(pid)


@app.get("/api/projects/{pid}/previews")
def previews(pid: str):
    _proj(pid)
    return storage.node_previews(pid)


@app.post("/api/projects/{pid}/assets")
async def upload_assets(pid: str, folder: str = Form(""), files: list[UploadFile] = File(...)):
    _proj(pid)
    saved = []
    for f in files:
        data = await f.read()
        saved.append(storage.save_asset(pid, f"{folder}/{f.filename}" if folder else f.filename, data))
    return {"saved": saved}


@app.post("/api/projects/{pid}/folders")
def new_folder(pid: str, body: dict = Body(...)):
    _proj(pid)
    storage.make_folder(pid, body["path"])
    return {"ok": True}


@app.delete("/api/projects/{pid}/assets")
def del_asset(pid: str, path: str):
    _proj(pid)
    storage.delete_asset(pid, path)
    return {"ok": True}


@app.post("/api/projects/{pid}/import-zip")
async def import_zip(pid: str, file: UploadFile = File(...)):
    _proj(pid)
    try:
        n = storage.import_zip(pid, await file.read())
    except Exception as e:  # bad zip
        raise HTTPException(400, f"Could not read zip: {e}") from None
    return {"imported": n}


@app.put("/api/projects/{pid}/text")
def save_text(pid: str, body: dict = Body(default={})):
    """Edit a text/markdown asset in place; Script notes on the canvas that mirror it are updated too."""
    _proj(pid)
    path, text = body.get("path", ""), body.get("text")
    if not isinstance(text, str) or not path.lower().endswith((".md", ".markdown", ".txt")):
        raise HTTPException(400, "Only .md and .txt files can be edited here.")
    try:
        p = storage.asset_path(pid, path)
    except ValueError:
        raise HTTPException(400, "bad path") from None
    if not p.is_file():
        raise HTTPException(404, "not found")
    old = p.read_text(errors="replace")
    p.write_text(text)
    g = storage.get_graph(pid)
    changed = False
    for n in g.get("nodes", []):
        if n["type"] == "ScriptNote" and (n.get("source") == path or (n.get("source") is None and (n.get("note") or "").strip() == old.strip())):
            n["note"], n["source"], changed = text, path, True
    if changed:
        scriptlib.apply_to_graph(g)
    if changed:
        storage.save_graph(pid, g)
    return {"path": path, "graph_changed": changed, "size": len(text.encode())}


@app.get("/api/projects/{pid}/files/{path:path}")
def serve_file(pid: str, path: str):
    _proj(pid)
    try:
        p = storage.asset_path(pid, path)
    except ValueError:
        raise HTTPException(400, "bad path") from None
    if not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p, media_type=mimetypes.guess_type(p.name)[0] or "application/octet-stream")


# ------------------------------------------------------------ memory / chat
@app.get("/api/projects/{pid}/memory")
def get_memory(pid: str):
    _proj(pid)
    return {"text": storage.get_memory(pid)}


@app.put("/api/projects/{pid}/memory")
def put_memory(pid: str, body: dict = Body(...)):
    _proj(pid)
    storage.save_memory(pid, body.get("text", ""))
    return {"ok": True}


@app.get("/api/projects/{pid}/chat")
def get_chat(pid: str):
    _proj(pid)
    return storage.get_chat(pid)


@app.post("/api/projects/{pid}/chat")
def chat(pid: str, body: dict = Body(...)):
    _proj(pid)
    return agent.chat(pid, body.get("message", ""), body.get("bound_folder", ""), body.get("model", ""))


# ------------------------------------------------------------ workflow
@app.get("/api/projects/{pid}/workflow")
def get_workflow(pid: str):
    p = _proj(pid)
    meta = storage.get_workflow_meta(pid)
    g = storage.get_graph(pid)
    scriptlib.ensure_ports(g)
    return {"graph": g, "fields": meta.get("fields", []), "warnings": meta.get("warnings", []),
            "name": meta.get("name", "Workflow"), "source": meta.get("source"), "has_api": storage.get_api(pid) is not None, "inputs": p.get("inputs", {})}


@app.put("/api/projects/{pid}/workflow")
def put_workflow(pid: str, body: dict = Body(...)):
    _proj(pid)
    if "graph" in body:
        storage.save_graph(pid, body["graph"])
    if "inputs" in body:
        storage.update_project(pid, inputs=body["inputs"])
    return {"ok": True}


@app.post("/api/projects/{pid}/ai-write")
def ai_write(pid: str, body: dict = Body(...)):
    """Run an AI Writer node: returns its text. In script mode with apply=true the text replaces (or creates) the project's script and the shots follow."""
    from . import writer
    _proj(pid)
    g = body.get("graph") or storage.get_graph(pid)
    mode = body.get("mode", "shot")
    try:
        text = writer.write(pid, mode, body.get("instruction", ""), g, body.get("node_id"))
    except ProviderError as e:
        raise HTTPException(400, str(e)) from e
    changed = False
    if mode == "script" and body.get("script_only"):
        # write straight into the Script node this writer feeds (or the project's first one); the shots keep their wiring and pick up the new sections
        wid = body.get("node_id")
        scripts = [n for n in g.get("nodes", []) if n["type"] == "ScriptNote"]
        fed = next((n for l in g.get("links", []) if l["from"] == wid for n in scripts if n["id"] == l["to"]), None) or (scripts[0] if scripts else None)
        if not fed:
            raise HTTPException(400, "There is no Script node to write into. Use 'Write script and build the shots' instead.")
        fed["note"] = text
        if fed.get("source"):
            storage.asset_path(pid, fed["source"]).write_text(text)
        scriptlib.apply_to_graph(g)
        for n in g["nodes"]:
            if n["id"] == wid:
                for w in n["widgets"]:
                    if w["name"] == "result":
                        w["value"] = text
        storage.save_graph(pid, g)
        changed = True
    elif mode == "script" and body.get("apply"):
        # the generated script drives the graph: N '### Shot' sections -> N shots, each with an image-prompt writer and a picture node, all wired
        n_shots = max(1, len(scriptlib.shot_prompts(text)))
        title = (re.search(r"^#\s+(.+)$", text, re.M) or [None, "Script"])[1]
        t = agent.Tools(pid)
        t.graph = g
        have = sum(1 for n in g.get("nodes", []) if n["type"] == "Wan22ImageToVideo")
        agent.build_microdrama(t, title, n_shots, None, text, bool(body.get("chain")), "", replace=have > 0, writers=True)
        t.dirty = True
        t.finish()
        changed = True
    return {"text": text, "graph_changed": changed}


@app.post("/api/projects/{pid}/ai-image")
def ai_image(pid: str, body: dict = Body(...)):
    """Generate the picture for a Load Image node from its wired prompt (real image cost). Character sheets are passed as references."""
    from . import writer
    _proj(pid)
    g = body["graph"]
    node = next((n for n in g.get("nodes", []) if n["id"] == body.get("node_id") and n["type"] == "LoadImage"), None)
    if not node:
        raise HTTPException(404, "image node not found")
    try:
        pi = next((i for i, p in enumerate(node["inputs"]) if p["name"] == "prompt"), None)
        link = next((l for l in g["links"] if pi is not None and l["to"] == node["id"] and l["toSlot"] == pi), None)
        src = next((a for a in g["nodes"] if link and a["id"] == link["from"]), None)
        if src and src["type"] == "AIWriter":   # the writer has not written yet: do that first
            res = next(w for w in src["widgets"] if w["name"] == "result")
            if not str(res["value"]).strip():
                wm = {w["name"]: w["value"] for w in src["widgets"]}
                res["value"] = writer.write(pid, str(wm.get("mode") or "image"), str(wm.get("instruction") or ""), g, src["id"])
        scriptlib.apply_to_graph(g)
        prompt = next((str(w["value"]) for w in node["widgets"] if w["name"] == "prompt"), "").strip()
        if not prompt:
            raise ProviderError("This picture has no prompt yet. Wire a prompt into it, or type one in the AI Writer.")
        chars = [f["path"] for f in storage.list_assets(pid)["files"] if f["path"].startswith("Characters/") and f["kind"] == "image"][:4]
        t = agent.Tools(pid)
        with costs.project_ctx(pid):
            res = t.t_generate_image(prompt, node["title"] or "image", "Scenes", chars)
        for w in node["widgets"]:
            if w["name"] == "image":
                w["value"] = res["saved_to"]
        storage.save_graph(pid, g)
    except (ProviderError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return {"graph": g, "path": res["saved_to"]}


@app.post("/api/projects/{pid}/new-script")
def new_script(pid: str):
    """A fresh, editable script file in Episodes/ for a Script node added by hand."""
    _proj(pid)
    text = "# New script\n\n**Style:** \n\n### Shot 1\nVisual: \n"
    meta = storage.save_asset(pid, "Episodes/script.md", text.encode())
    return {"path": meta["path"], "text": text}


@app.post("/api/projects/{pid}/sync-script")
def sync_script(pid: str, body: dict = Body(...)):
    """Save the graph, then make the Script node the source of every wired shot prompt (text refreshed from its wire)."""
    _proj(pid)
    g = body["graph"]
    scriptlib.apply_to_graph(g)
    storage.save_graph(pid, g)
    return {"graph": g}


def _apply_template(pid: str, slug: str) -> dict:
    t = workflows.load_template(slug)
    graph = workflows.ui_to_graph(t["ui"], t["api"])
    fields = workflows.link_widgets(workflows.params_to_fields(t["params"]), workflows.exposed_inputs(t["ui"], t["api"]))
    storage.save_graph(pid, graph)
    storage.save_api(pid, t["api"])
    warns = workflows.collect_warnings(t["ui"], t["api"])
    storage.save_workflow_meta(pid, {"source": "template", "name": t["params"]["name"], "fields": fields, "warnings": warns})
    defaults = {f["key"]: f["default"] for f in fields if f.get("default") is not None}
    storage.update_project(pid, inputs=defaults, name=t["params"]["name"])
    return {"fields": fields, "warnings": warns}


@app.post("/api/projects/{pid}/import")
async def import_workflow(pid: str, files: list[UploadFile] = File(...)):
    """Accepts one or two ComfyUI JSON files (UI and/or API format) and opens them in the project."""
    _proj(pid)
    ui = api = None
    errors = []
    for f in files:
        try:
            data = json.loads((await f.read()).decode("utf-8"))
            kind = workflows.detect_format(data)
            if kind == "ui":
                ui = data
            else:
                api = workflows.unwrap_api(data)
        except (ValueError, UnicodeDecodeError) as e:
            errors.append(f"{f.filename}: {e}")
    if errors and not (ui or api):
        raise HTTPException(400, "; ".join(errors))
    graph = workflows.ui_to_graph(ui, api) if ui else workflows.api_to_graph(api)
    tpl = None
    try:
        t = workflows.load_template("wan22_i2v")
        if api and set(api) == set(t["api"]):
            tpl = t
    except Exception:  # template optional
        pass
    fields = workflows.link_widgets(workflows.params_to_fields(tpl["params"]), workflows.exposed_inputs(ui, api)) if tpl else workflows.exposed_inputs(ui, api)
    warns = workflows.collect_warnings(ui, api)
    warns += [{"level": "warn", "code": "bad_file", "message": e} for e in errors]
    storage.save_graph(pid, graph)
    storage.save_api(pid, api)
    name = (tpl or {}).get("params", {}).get("name") or (next(iter(graph["subgraphs"].values()))["name"] if graph["subgraphs"] else "Imported workflow")
    storage.save_workflow_meta(pid, {"source": "import", "name": name, "fields": fields, "warnings": warns})
    defaults = {f["key"]: f["default"] for f in fields if f.get("default") is not None}
    storage.update_project(pid, inputs=defaults, name=name)
    return {"fields": fields, "warnings": warns, "name": name, "has_api": api is not None, "format": "both" if ui and api else "ui" if ui else "api"}


@app.post("/api/projects/{pid}/load-template")
def load_template(pid: str, body: dict = Body(default={})):
    _proj(pid)
    return _apply_template(pid, body.get("slug", "wan22_i2v"))


# ------------------------------------------------------------ runs
@app.post("/api/projects/{pid}/runs")
def start_run(pid: str, body: dict = Body(default={})):
    _proj(pid)
    try:
        return runner.start_run(pid, body.get("provider"), body.get("inputs"), bool(body.get("approved")), body.get("stitch"), body.get("music"), body.get("only"), body.get("regen"))
    except ProviderError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{pid}/stitch-film")
def stitch_film(pid: str):
    """Free: re-join the clips already rendered (each shot's newest) using the Stitch Film and Music nodes."""
    _proj(pid)
    try:
        return runner.stitch_existing(pid)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/projects/{pid}/history")
def history(pid: str):
    _proj(pid)
    return [{k: v for k, v in x.items() if k not in ("graph", "previews")} for x in storage.list_history(pid)]


@app.post("/api/projects/{pid}/history")
def save_version(pid: str, body: dict = Body(default={})):
    _proj(pid)
    snap = storage.save_snapshot(pid, (body.get("label") or "Saved version").strip()[:80], force=True)
    if not snap:
        raise HTTPException(400, "There is nothing on the canvas to save yet.")
    return {k: v for k, v in snap.items() if k not in ("graph", "previews")}


@app.post("/api/projects/{pid}/history/{sid}/restore")
def restore_version(pid: str, sid: str):
    _proj(pid)
    if not storage.restore_snapshot(pid, sid):
        raise HTTPException(404, "Version not found")
    return {"ok": True}


@app.delete("/api/projects/{pid}/history/{sid}")
def delete_version(pid: str, sid: str):
    _proj(pid)
    storage.delete_snapshot(pid, sid)
    return {"ok": True}


@app.get("/api/projects/{pid}/runs")
def runs(pid: str):
    _proj(pid)
    return storage.list_runs(pid)


@app.get("/api/projects/{pid}/runs/{rid}")
def get_run(pid: str, rid: str):
    r = storage.get_run(pid, rid)
    if not r:
        raise HTTPException(404, "Run not found")
    return r


@app.post("/api/projects/{pid}/runs/{rid}/approve")
def approve(pid: str, rid: str):
    r = runner.approve_run(pid, rid)
    if not r:
        raise HTTPException(404, "Run not found")
    return r


@app.post("/api/projects/{pid}/runs/{rid}/cancel")
def cancel(pid: str, rid: str):
    r = runner.cancel_run(pid, rid)
    if not r:
        raise HTTPException(404, "Run not found")
    return r


# ------------------------------------------------------------ stitch
@app.post("/api/projects/{pid}/stitch")
def stitch_videos(pid: str, body: dict = Body(...)):
    _proj(pid)
    try:
        return stitch.stitch(pid, body.get("paths", []), body.get("name") or "film", body.get("music") or None)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


# ------------------------------------------------------------ costs
@app.get("/api/projects/{pid}/costs")
def project_costs(pid: str):
    _proj(pid)
    return costs.summary(pid)


@app.get("/api/costs")
def all_costs():
    """Lifetime estimated spend per API layer across every project."""
    total, layers = 0.0, {l: {"label": costs.LAYER_LABELS[l], "calls": 0, "cost_usd": 0.0} for l in costs.LAYERS}
    for p in storage.list_projects():
        sm = costs.summary(p["id"])
        total += sm["total_usd"]
        for k, v in sm["layers"].items():
            layers[k]["calls"] += v["calls"]
            layers[k]["cost_usd"] = round(layers[k]["cost_usd"] + v["cost_usd"], 6)
    return {"total_usd": round(total, 6), "layers": layers}
