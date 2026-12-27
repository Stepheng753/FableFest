"""Chat agent: LLM tool-calling (Gemini or Anthropic via REST) that edits the graph and project.
Falls back to a deterministic scripted agent when no LLM key is configured."""
from __future__ import annotations

import json
import re

import httpx

from . import costs, runner, scriptlib, stitch, storage
from .config import is_placeholder, llm_config
from .providers.base import ProviderError

CATALOG = {
    "LoadImage": {"title": "Load Image", "inputs": [("prompt", "STRING")], "outputs": [("IMAGE", "IMAGE"), ("MASK", "MASK")],
                  "widgets": [("image", "STRING", "")], "size": [300, 260]},
    "Wan22ImageToVideo": {"title": "Image to Video", "inputs": [("start_image", "IMAGE"), ("end_image", "IMAGE"), ("prompt", "STRING")], "outputs": [("VIDEO", "VIDEO")],
                          "widgets": [("prompt", "STRING", ""), ("width", "INT", 640), ("height", "INT", 640), ("duration", "FLOAT", 5.0),
                                      ("noise_seed", "INT", 0), ("enable_turbo_mode", "BOOLEAN", True)], "size": [340, 420]},
    "SaveVideo": {"title": "Save Video", "inputs": [("video", "VIDEO")], "outputs": [], "widgets": [("filename_prefix", "STRING", "video/Shot")], "size": [300, 110]},
    "LoadAudio": {"title": "Load Music", "inputs": [], "outputs": [("AUDIO", "AUDIO")], "widgets": [("audio", "STRING", "")], "size": [300, 150]},
    "StitchFilm": {"title": "Stitch Film", "inputs": [("video_1", "VIDEO"), ("video_2", "VIDEO"), ("video_3", "VIDEO"), ("video_4", "VIDEO"), ("music", "AUDIO")],
                   "outputs": [], "widgets": [("name", "STRING", "film")], "size": [300, 230]},
    "AIWriter": {"title": "AI Writer", "inputs": [("context", "STRING")], "outputs": [("text", "STRING")],
                 "widgets": [("mode", "STRING", "shot"), ("instruction", "STRING", ""), ("result", "STRING", "")], "size": [380, 420]},
    "ScriptNote": {"title": "Script", "inputs": [("text", "STRING")], "outputs": [], "widgets": [], "size": [380, 300]},
    "MarkdownNote": {"title": "Note", "inputs": [], "outputs": [], "widgets": [], "size": [320, 200]},
}


def catalog_list() -> list[dict]:
    return [{"type": t, "title": c["title"], "inputs": [{"name": n, "type": ty} for n, ty in c["inputs"]],
             "outputs": [{"name": n, "type": ty} for n, ty in c["outputs"]]} for t, c in CATALOG.items() if t != "SaveVideo"]   # SaveVideo only matters for ComfyUI workflows; every clip is saved to Films/ anyway


def new_node(graph: dict, ntype: str, title: str | None = None, pos=None, widgets: dict | None = None, note: str | None = None, n_video: int | None = None) -> dict:
    c = CATALOG.get(ntype)
    if not c:
        raise ValueError(f"Unknown node type '{ntype}'. Available: {', '.join(CATALOG)}")
    nid = str(max([int(n["id"]) for n in graph["nodes"] if n["id"].isdigit()] + [0]) + 1)
    ws = [{"name": n, "type": t, "value": (widgets or {}).get(n, d)} for n, t, d in c["widgets"]]
    ins = c["inputs"]
    if ntype == "StitchFilm" and n_video:
        ins = [(f"video_{i + 1}", "VIDEO") for i in range(n_video)] + [("music", "AUDIO")]
    node = {"id": nid, "type": ntype, "title": title or c["title"], "pos": list(pos or [len(graph["nodes"]) * 40, len(graph["nodes"]) * 30]),
            "size": [c["size"][0], c["size"][1] + (28 * max(0, len(ins) - len(c["inputs"])))], "mode": 0, "inputs": [{"name": n, "label": None, "type": t, "linked": False, "widget": False} for n, t in ins],
            "outputs": [{"name": n, "type": t} for n, t in c["outputs"]], "widgets": ws, "subgraph": None,
            "note": note if ntype in ("ScriptNote", "MarkdownNote") else None, "promoted": []}
    graph["nodes"].append(node)
    return node


def connect(graph: dict, frm: str, fslot: int, to: str, tslot: int) -> dict:
    a = next((n for n in graph["nodes"] if n["id"] == str(frm)), None)
    b = next((n for n in graph["nodes"] if n["id"] == str(to)), None)
    if not a or not b:
        raise ValueError("Unknown node id")
    if fslot >= len(a["outputs"]) or tslot >= len(b["inputs"]):
        raise ValueError("Slot out of range")
    graph["links"] = [l for l in graph["links"] if not (l["to"] == b["id"] and l["toSlot"] == tslot)]
    lid = max([l["id"] for l in graph["links"]] + [0]) + 1
    link = {"id": lid, "from": a["id"], "fromSlot": fslot, "to": b["id"], "toSlot": tslot, "type": a["outputs"][fslot]["type"]}
    graph["links"].append(link)
    b["inputs"][tslot]["linked"] = True
    return link


# --------------------------------------------------------------- tool implementations
class Tools:
    def __init__(self, pid: str):
        self.pid = pid
        self.graph = storage.get_graph(pid)
        self.actions: list[dict] = []
        self.dirty = False

    def finish(self):
        if self.dirty:
            storage.save_graph(self.pid, self.graph)
            self._ensure_fields()

    def _ensure_fields(self):
        meta = storage.get_workflow_meta(self.pid)
        if meta.get("source") in (None, "agent"):
            fields = []
            for n in self.graph["nodes"]:
                if n["type"] == "Wan22ImageToVideo":
                    for w in n["widgets"]:
                        if w["name"] in ("prompt", "duration", "width", "height"):
                            fields.append({"key": f"{n['id']}_{w['name']}", "label": f"{n['title']} #{n['id']}: {w['name']}", "type": {"STRING": "text", "FLOAT": "float", "INT": "int"}[w["type"]], "path": None, "default": w["value"], "node": n["id"]})
            storage.save_workflow_meta(self.pid, {**meta, "source": "agent", "name": meta.get("name", "Agent workflow"), "fields": fields, "warnings": []})

    def call(self, name: str, args: dict) -> dict:
        fn = getattr(self, f"t_{name}", None)
        if not fn:
            return {"error": f"unknown tool {name}"}
        try:
            res = fn(**args)
        except (ValueError, TypeError, KeyError, ProviderError) as e:
            res = {"error": str(e)}
        self.actions.append({"tool": name, "args": args, "result": res})
        return res

    def t_create_node(self, type: str, title: str = "", x: float = None, y: float = None, widgets: dict | None = None):
        pos = [x, y] if x is not None and y is not None else None
        n = new_node(self.graph, type, title or None, pos, widgets)
        self.dirty = True
        return {"node_id": n["id"], "type": n["type"]}

    def t_connect_nodes(self, from_node: str, to_node: str, from_slot: int = 0, to_slot: int = 0):
        link = connect(self.graph, str(from_node), int(from_slot), str(to_node), int(to_slot))
        self.dirty = True
        return {"link_id": link["id"]}

    def t_set_param(self, node_id: str, name: str, value):
        n = next((n for n in self.graph["nodes"] if n["id"] == str(node_id)), None)
        if not n:
            raise ValueError("Unknown node id")
        w = next((w for w in n["widgets"] if w["name"] == name), None)
        if not w:
            raise ValueError(f"Node has no param '{name}'. Params: {[w['name'] for w in n['widgets']]}")
        w["value"] = value
        self.dirty = True
        return {"ok": True}

    def t_list_assets(self, folder: str = ""):
        a = storage.list_assets(self.pid)
        files = [f for f in a["files"] if not folder or f["path"].startswith(folder.strip("/") + "/")]
        return {"files": [{"path": f["path"], "kind": f["kind"], "size": f["size"]} for f in files[:80]], "folders": a["folders"]}

    def t_generate_script(self, premise: str, shots: int = 5, text: str = ""):
        shots = max(1, min(int(shots), 12))
        body = text or default_script(premise, shots)
        fn = re.sub(r"[^a-z0-9]+", "_", premise.lower())[:30].strip("_") or "script"
        rel = storage.save_asset(self.pid, f"Episodes/{fn}.md", body.encode())["path"]
        n = new_node(self.graph, "ScriptNote", f"Script: {premise[:28]}", [-460, 0], None, body)
        n["source"] = rel  # the Episodes file this note mirrors (kept in sync when the file is edited)
        self.dirty = True
        return {"saved_to": rel, "node_id": n["id"]}

    def t_sync_shots_from_script(self):
        """Re-write every shot's prompt from the Script node's '### Shot N' sections (the script is the source of truth)."""
        node = next((n for n in self.graph["nodes"] if n["type"] == "ScriptNote"), None)
        if not node:
            raise ValueError("There is no script on the canvas. Write one first with generate_script.")
        k = scriptlib.apply_to_graph(self.graph)
        self.dirty = True
        if not k:
            raise ValueError("The script has no '### Shot N' sections to take prompts from.")
        return {"shots_updated": k}

    def _gemini(self):
        from .providers.gemini import GeminiProvider
        g = GeminiProvider()
        ok, why = g.available()
        if not ok:
            raise ProviderError(why)
        return g

    def t_generate_image(self, prompt: str, name: str = "image", folder: str = "Scenes", reference_images: list | None = None, aspect: str = "16:9", size: str = "1K"):
        """Generate an image with Nano Banana 3 and save it to the asset manager. Pass reference_images (asset paths) to keep a character consistent."""
        refs = []
        for rel in (reference_images or [])[:6]:
            p = storage.asset_path(self.pid, str(rel))
            if not p.is_file():
                raise ValueError(f"Reference image not found: {rel}")
            refs.append(p.read_bytes())
        data, mime = self._gemini().generate_image(prompt, refs, aspect, size)
        ext = "jpg" if mime == "image/jpeg" else "png"
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "image"
        saved = storage.save_asset(self.pid, f"{folder.strip('/') or 'Scenes'}/{safe}.{ext}", data)
        storage.set_asset_meta(self.pid, saved["path"], prompt=prompt, kind="image", model=llm_config().get("image_model", ""), references=list(reference_images or []), aspect=aspect, size=size)
        return {"saved_to": saved["path"]}

    def t_generate_music(self, prompt: str, name: str = "music"):
        """Generate a music clip with Lyria and save it to Audio/."""
        data, mime = self._gemini().generate_music(prompt)
        ext = "wav" if "wav" in mime else "mp3"
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "music"
        saved = storage.save_asset(self.pid, f"Audio/{safe}.{ext}", data)
        storage.set_asset_meta(self.pid, saved["path"], prompt=prompt, kind="music", model=llm_config().get("music_model", ""))
        return {"saved_to": saved["path"]}

    def t_build_shots(self, premise: str, shots: int, prompts: list | None = None, script: str = "", end_frames: bool = False, music: str = "", replace: bool = False, writers: bool = False):
        """Preferred way to make a multi-shot film. Lays out Image -> Shot -> Image -> Shot ..., a Music node and a Stitch Film node."""
        shots = max(1, min(int(shots), 12))
        res = build_microdrama(self, premise, shots, prompts, script, end_frames, music, replace, writers)
        linked = sum(1 for n in self.graph["nodes"] if n["type"] == "LoadImage" and n["widgets"][0]["value"])
        return {"shots": shots, "video_node_ids": res["video_nodes"], "shots_with_images_linked": linked, "music_linked": res["music"] or "none yet", "replaced_nodes": res["removed"]}

    def t_stitch_videos(self, paths: list | None = None, name: str = "film", music: str = ""):
        """Join videos (in order) into one film in Films/. Default: all videos in Films/ sorted by name."""
        if not paths:
            paths = sorted(f["path"] for f in storage.list_assets(self.pid)["files"] if f["kind"] == "video" and f["path"].startswith("Films/") and not f["name"].startswith("film"))
        res = stitch.stitch(self.pid, [str(p) for p in paths], name, music or None)
        return {"saved_to": res["path"], "clips": len(paths)}

    def t_run_workflow(self, provider: str = "", music: str = ""):
        self.finish()
        run = runner.start_run(self.pid, provider or None, None, False, None, music or None)
        return {"run_id": run["id"], "state": run["state"], "provider": run["provider"], "message": run["message"]}


def default_script(premise: str, shots: int) -> str:
    beats = ["Hook: a striking image sets the premise", "Inciting moment: something goes wrong", "Escalation: stakes rise",
             "Reversal: a secret is revealed", "Cliffhanger: a final look to camera", "Aftermath", "Complication", "Confrontation",
             "Turn", "Resolution", "Epilogue", "Sting"]
    lines = [f"# {premise}", "", f"A {shots}-shot microdrama.", ""]
    for i in range(shots):
        lines += [f"## Shot {i + 1}", f"{beats[i % len(beats)]}. Camera: {['slow push-in', 'handheld follow', 'static wide', 'close-up', 'low angle'][i % 5]}.", ""]
    return "\n".join(lines)


SHOT_NODE_TYPES = ("LoadImage", "Wan22ImageToVideo", "SaveVideo", "StitchFilm", "LoadAudio")


def _free_origin(graph: dict) -> tuple[int, int]:
    """Top-left of empty space below everything already on the canvas."""
    if not graph["nodes"]:
        return 0, 0
    return min(n["pos"][0] for n in graph["nodes"]), max(n["pos"][1] + n["size"][1] for n in graph["nodes"]) + 120


def _remove_shot_chains(graph: dict) -> int:
    gone = {n["id"] for n in graph["nodes"] if n["type"] in SHOT_NODE_TYPES}
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] not in gone]
    graph["links"] = [l for l in graph["links"] if l["from"] not in gone and l["to"] not in gone]
    return len(gone)


def build_microdrama(t: Tools, premise: str, shots: int, prompts: list | None = None, script: str = "", end_frames: bool = False, music: str = "", replace: bool = False, writers: bool = False) -> dict:
    """Sequential layout, left to right:  Image 1 -> Shot 1 -> Image 2 -> Shot 2 -> ...  (with end_frames, the image after a shot is
    that shot's END frame AND the next shot's START frame: one shared node). All shots feed one Stitch Film node, with an optional Music node."""
    brief = f"{premise}\n\n{shots} shots." + (f" Follow this outline:\n{script.strip()}" if script.strip() else "")
    if writers:   # the AI Writer writes the real script when Run is pressed; until then the Script node only holds empty Shot sections
        script = scriptlib.placeholder_script(premise[:60], shots)
    removed = _remove_shot_chains(t.graph) if replace else 0
    if replace:
        storage.clear_node_previews(t.pid)
    ox, oy = _free_origin(t.graph)
    files = storage.list_assets(t.pid)["files"]
    all_images = sorted(f["path"] for f in files if f["kind"] == "image")
    images = [x for x in all_images if x.startswith("Scenes/")] or ([] if writers else all_images)  # shots link to Scenes/ first; with AI Writers the pictures start empty (never the character sheets)
    # one script per project: reuse an existing Script node instead of writing another
    existing = next((n for n in t.graph["nodes"] if n["type"] == "ScriptNote"), None)
    if existing and script.strip():  # new script text replaces the old one (file + node)
        existing["note"] = script
        if existing.get("source"):
            storage.asset_path(t.pid, existing["source"]).write_text(script)
    if not existing:
        body = script.strip() or (scriptlib.script_from_prompts(premise, prompts) if prompts else "")  # no script given: build it from the prompts
        t.t_generate_script(premise, shots, body)
    audio = music or next((f["path"] for f in sorted(files, key=lambda f: f["path"]) if f["kind"] == "audio"), "")
    script_node = next((n for n in t.graph["nodes"] if n["type"] == "ScriptNote"), None)
    ROW_ = 420
    script_node["size"] = [440, 460]            # full cards, chronological columns: Script | Pictures | Shots | Stitch + Music
    iy = oy
    script_node["pos"] = [ox, iy + max(0, shots * ROW_ // 2 - 230)]
    meta = storage.asset_meta(t.pid)
    COL, ROW = 440, 420
    if writers:
        ROW = 540                              # AI Writer cards are tall: give every row room so nothing overlaps
    sh = COL if writers else 0                # with AI Writers there is one more column: Script | Writers | Pictures | Shots | Stitch
    #                                          images in the left column, shots in the next: every wire runs left -> right
    img_nodes, shot_nodes = [], []

    def image_node(k: int):
        path = images[k] if k < len(images) else ""
        n = new_node(t.graph, "LoadImage", f"Image {k + 1}", [ox + sh + COL, iy + k * ROW], {"image": path})
        n["widgets"].append({"name": "prompt", "type": "STRING", "value": (meta.get(path) or {}).get("prompt", "")})
        img_nodes.append(n)
        return n

    for i in range(shots):
        start = img_nodes[i] if (end_frames and i < len(img_nodes)) else image_node(i)
        prompt = str(prompts[i]) if prompts and i < len(prompts) else f"{premise} - shot {i + 1}: {['slow push-in', 'handheld follow', 'static wide', 'close-up', 'low angle'][i % 5]}"
        sy_ = iy + i * ROW + (ROW // 2 - 40 if end_frames else 0)  # with end frames a shot sits between its two images
        vi = new_node(t.graph, "Wan22ImageToVideo", f"Shot {i + 1}", [ox + sh + COL * 2, sy_], {"prompt": prompt, "duration": 5.0 if end_frames else 4.0})
        connect(t.graph, start["id"], 0, vi["id"], 0)
        if end_frames:
            end = image_node(i + 1)  # shared: end of this shot, start of the next
            connect(t.graph, end["id"], 0, vi["id"], 1)
        shot_nodes.append(vi)

    rows = len(img_nodes)
    sy = iy + max(0, rows - 1) * ROW // 2
    st = new_node(t.graph, "StitchFilm", "Stitch Film", [ox + sh + COL * 3, sy], {"name": re.sub(r"[^A-Za-z0-9]+", "_", storage.get_project(t.pid)["name"]).strip("_")[:24] or "film"}, None, shots)
    for k, vi in enumerate(shot_nodes):
        connect(t.graph, vi["id"], 0, st["id"], k)
    mu = new_node(t.graph, "LoadAudio", "Music", [ox + sh + COL * 3, sy + 300], {"audio": audio})
    mu["widgets"].append({"name": "prompt", "type": "STRING", "value": (meta.get(audio) or {}).get("prompt", "")})
    scriptlib.apply_to_graph(t.graph)   # Script 'Shot N' ports -> each shot's prompt port
    scriptlib.ensure_ports(t.graph)
    if writers:   # AI Writer (script) -> Script, then Script 'Shot k' -> AI Writer (image prompt) -> picture k's prompt port
        sw = new_node(t.graph, "AIWriter", "AI Writer: script", [script_node["pos"][0] - COL, script_node["pos"][1]],
                      {"mode": "script", "instruction": brief, "result": "", "frames": "chain" if end_frames else "single"})
        connect(t.graph, sw["id"], 0, script_node["id"], 0)
        last = max(0, len(script_node["outputs"]) - 1)
        for k, im in enumerate(img_nodes):
            sk = min(k, last)   # the script section this picture is drawn from
            if end_frames and k == len(img_nodes) - 1 and k > 0:
                instr = "Write the image prompt for the closing frame of this shot: where the story ends up."
            elif end_frames and k > 0:
                instr = "Write the image prompt for the transition frame: the moment this shot begins, which is also where the previous shot ends."
            else:
                instr = "Write the image prompt for the opening frame of this shot."
            w = new_node(t.graph, "AIWriter", f"AI Writer: image {k + 1}", [ox + COL, iy + k * ROW], {"mode": "image", "instruction": instr})
            connect(t.graph, script_node["id"], sk, w["id"], 0)
            connect(t.graph, w["id"], 0, im["id"], 0)
    connect(t.graph, mu["id"], 0, st["id"], len(st["inputs"]) - 1)
    t.dirty = True
    ids = [n["id"] for n in shot_nodes]
    t.actions.append({"tool": "build_microdrama", "args": {"premise": premise, "shots": shots}, "result": {"video_nodes": ids}})
    return {"video_nodes": ids, "stitch_node": st["id"], "music": audio, "removed": removed}


# --------------------------------------------------------------- LLM
TOOL_SPECS = [
    {"name": "create_node", "description": f"Add a node to the canvas. Types: {', '.join(CATALOG)}.", "parameters": {"type": "object", "properties": {"type": {"type": "string"}, "title": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}, "widgets": {"type": "object", "description": "initial widget values, e.g. {prompt: '...'}"}}, "required": ["type"]}},
    {"name": "connect_nodes", "description": "Wire an output slot of one node to an input slot of another.", "parameters": {"type": "object", "properties": {"from_node": {"type": "string"}, "to_node": {"type": "string"}, "from_slot": {"type": "integer"}, "to_slot": {"type": "integer"}}, "required": ["from_node", "to_node"]}},
    {"name": "set_param", "description": "Set a widget value on a node.", "parameters": {"type": "object", "properties": {"node_id": {"type": "string"}, "name": {"type": "string"}, "value": {"type": "string", "description": "value as text; numbers/booleans are parsed"}}, "required": ["node_id", "name", "value"]}},
    {"name": "list_assets", "description": "List files in the project asset manager (optionally in one folder).", "parameters": {"type": "object", "properties": {"folder": {"type": "string"}}}},
    {"name": "generate_script", "description": "Write a shot script to the Episodes folder and add a Script node. Pass the full markdown in text.", "parameters": {"type": "object", "properties": {"premise": {"type": "string"}, "shots": {"type": "integer"}, "text": {"type": "string"}}, "required": ["premise"]}},
    {"name": "sync_shots_from_script", "description": "Refresh every shot prompt from the Script node's '### Shot N' sections. Use after the script changed.", "parameters": {"type": "object", "properties": {}}},
    {"name": "build_shots", "description": "PREFERRED for 'make an N-shot video/microdrama': writes the script and adds exactly N complete shot chains (Load Image -> Image to Video -> Save Video), auto-linking existing image assets in order. Provide one vivid visual prompt per shot in prompts, and the full markdown script in script.", "parameters": {"type": "object", "properties": {"premise": {"type": "string"}, "shots": {"type": "integer"}, "prompts": {"type": "array", "items": {"type": "string"}}, "script": {"type": "string"}, "end_frames": {"type": "boolean", "description": "true = shot i starts on image i and ends on image i+1 (needs N+1 images, e.g. 3 images -> 2 videos); the shared image is ONE node"}, "music": {"type": "string", "description": "audio asset path for the Music node (default: first file in Audio/)"}, "replace": {"type": "boolean", "description": "true = remove existing shot/image/stitch/music nodes first and rebuild (keeps scripts)"}, "writers": {"type": "boolean", "description": "true = also add an AI Writer node in front of every picture (Script 'Shot k' -> AI Writer -> picture prompt) so image prompts are written by the AI node; use when the user asks for the AI node"}}, "required": ["premise", "shots"]}},
    {"name": "generate_image", "description": "Generate an image with Nano Banana 3 and save it in the asset manager (real cost). For character consistency pass the character's earlier image(s) in reference_images. Describe the subject, style, lighting and framing in prompt.", "parameters": {"type": "object", "properties": {"prompt": {"type": "string"}, "name": {"type": "string"}, "folder": {"type": "string", "description": "Characters, Scenes, ..."}, "reference_images": {"type": "array", "items": {"type": "string"}}, "aspect": {"type": "string", "description": "16:9, 9:16, 1:1, 4:3..."}, "size": {"type": "string", "description": "1K, 2K or 4K"}}, "required": ["prompt", "name"]}},
    {"name": "generate_music", "description": "Generate a music clip with Lyria, saved to Audio/ (real cost). Describe mood, instruments, tempo, arc.", "parameters": {"type": "object", "properties": {"prompt": {"type": "string"}, "name": {"type": "string"}}, "required": ["prompt"]}},
    {"name": "stitch_videos", "description": "Join videos into one film saved in Films/. paths = ordered asset paths; omit to use all clips in Films/ by name. music = optional audio asset path mixed under the clips.", "parameters": {"type": "object", "properties": {"paths": {"type": "array", "items": {"type": "string"}}, "name": {"type": "string"}, "music": {"type": "string"}}}},
    {"name": "run_workflow", "description": "Run the graph. Expensive providers need user approval first.", "parameters": {"type": "object", "properties": {"provider": {"type": "string"}, "music": {"type": "string", "description": "audio asset path to mix under the stitched film"}}}},
]


def _coerce(v):
    if isinstance(v, str):
        if v.lower() in ("true", "false"):
            return v.lower() == "true"
        try:
            return int(v)
        except ValueError:
            try:
                return float(v)
            except ValueError:
                return v
    return v


def system_prompt(pid: str, bound: str, graph: dict) -> str:
    nodes = [f"{n['id']}:{n['type']}({n['title']})" for n in graph["nodes"]][:40]
    a = storage.list_assets(pid)
    imgs = [f["path"] for f in a["files"] if f["kind"] == "image"][:40]
    return ("You are the agent inside an AI video studio that mixes an asset manager, a ComfyUI-style node canvas and chat. "
            "You can generate content AND build/edit the node graph with tools. Prefer using tools over describing steps. "
            "SCRIPT FORMAT: the script drives the shots. Write it with a short header (Style, Characters, Setting) then EXACTLY one '### Shot N' section per video shot, each with Visual, Action, Dialogue (spoken lines in quotes) and Audio lines. Shot prompts are built from those sections. After the user edits the script, call sync_shots_from_script. "
            "For 'make an N-shot video/microdrama' ALWAYS call build_shots once (exactly N shots) instead of creating nodes one by one; use create_node/connect_nodes only for small edits. "
            "To make a single shot by hand: LoadImage -> Wan22ImageToVideo(start_image[, end_image]); all shots feed one StitchFilm node (video_1..N) and a LoadAudio Music node feeds its music port. A LoadImage 'image' value MUST be one of the existing image asset paths listed below "
            "(never invent a path; leave it empty if none fits). With the Gemini provider a shot's start image is optional. "
            "PROMPT CRAFT for video: write each shot prompt as a vivid scene description, name the characters consistently, put spoken lines in quotes with who says them and how (e.g. the girl bear yells: \"...\"), "
            "and describe sound/music ('no background music' if the soundtrack is added separately). Keep each shot to one continuous shot. "
            "IMAGE PROMPT CRAFT: keep character descriptions IDENTICAL across images and pass earlier character images as reference_images for consistency. "
            "Image/video/music tools cost real money: only call them when the user asked for that content, and never regenerate what already exists. "
            "Real rendering needs every shot to have a start image (except Gemini). After shots are rendered, stitch_videos joins them into one film. Keep replies short.\n"
            f"Image assets: {imgs}\n"
            f"Project memory:\n{storage.get_memory(pid)[:1500]}\n"
            f"Context the user attached (files/folders to focus on): {bound or 'whole project'}\n"
            f"Files: {len(a['files'])}. Nodes now: {nodes}")


def _gemini(cfg: dict, system: str, history: list, tools: Tools) -> str:
    model = cfg.get("model") or "gemini-2.5-flash"
    url = (cfg.get("base_url") or "https://generativelanguage.googleapis.com/v1beta") + f"/models/{model}:generateContent"
    contents = [{"role": "user" if m["role"] == "user" else "model", "parts": [{"text": m["content"]}]} for m in history]
    decls = [{"name": s["name"], "description": s["description"], "parameters": s["parameters"]} for s in TOOL_SPECS]
    for _ in range(8):
        r = httpx.post(url, headers={"x-goog-api-key": cfg["api_key"]}, timeout=90,
                       json={"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "tools": [{"functionDeclarations": decls}]})
        if r.status_code >= 400:
            raise RuntimeError(f"LLM error {r.status_code}")
        um = r.json().get("usageMetadata") or {}
        tin, tout = um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0)
        costs.record("llm", "gemini", model, tin + tout, "token", costs.estimate_llm(model, tin, tout), tokens_in=tin, tokens_out=tout)
        cand = (r.json().get("candidates") or [{}])[0].get("content", {})
        parts = cand.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return "".join(p.get("text", "") for p in parts).strip() or "Done."
        contents.append({"role": "model", "parts": parts})
        resp = []
        for c in calls:
            args = dict(c.get("args", {}))
            if c["name"] == "set_param":
                args["value"] = _coerce(args.get("value"))
            resp.append({"functionResponse": {"name": c["name"], "response": {"result": tools.call(c["name"], args)}}})
        contents.append({"role": "user", "parts": resp})
    return "Done."


def _anthropic(cfg: dict, system: str, history: list, tools: Tools) -> str:
    url = (cfg.get("base_url") or "https://api.anthropic.com") + "/v1/messages"
    msgs = [{"role": m["role"], "content": m["content"]} for m in history]
    specs = [{"name": s["name"], "description": s["description"], "input_schema": s["parameters"]} for s in TOOL_SPECS]
    for _ in range(8):
        r = httpx.post(url, timeout=90, headers={"x-api-key": cfg["api_key"], "anthropic-version": "2023-06-01"},
                       json={"model": cfg.get("model", "claude-sonnet-5-5"), "max_tokens": 1500, "system": system, "messages": msgs, "tools": specs})
        if r.status_code >= 400:
            raise RuntimeError(f"LLM error {r.status_code}")
        u = r.json().get("usage") or {}
        costs.record("llm", "anthropic", cfg.get("model", "claude-sonnet-5-5"), u.get("input_tokens", 0) + u.get("output_tokens", 0), "token", None, tokens_in=u.get("input_tokens"), tokens_out=u.get("output_tokens"))
        blocks = r.json().get("content", [])
        uses = [b for b in blocks if b["type"] == "tool_use"]
        if not uses:
            return "".join(b.get("text", "") for b in blocks).strip() or "Done."
        msgs.append({"role": "assistant", "content": blocks})
        results = []
        for u in uses:
            a = dict(u["input"])
            if u["name"] == "set_param":
                a["value"] = _coerce(a.get("value"))
            results.append({"type": "tool_result", "tool_use_id": u["id"], "content": json.dumps(tools.call(u["name"], a))})
        msgs.append({"role": "user", "content": results})
    return "Done."


# --------------------------------------------------------------- scripted fallback
def _scripted(text: str, tools: Tools) -> str:
    low = text.lower()
    m = re.search(r"(\d+)\s*-?\s*shot", low)
    if m or "microdrama" in low or "make a video" in low:
        n = int(m.group(1)) if m else 3
        n = max(1, min(n, 8))
        premise = re.sub(r"(?i)make (a|an)?\s*\d*\s*-?\s*shots?\s*(microdrama|video)?\s*(about|of|called)?", "", text).strip(" .") or "Untitled microdrama"
        build_microdrama(tools, premise[:60], n)
        return (f"I wrote a {n}-shot script to Episodes/ and added {n} shot chains (Load Image -> Image to Video (Wan2.2) -> Save Video) to the canvas. "
                "Shots with a matching image in your assets are already linked; drag images onto the rest, tweak prompts, then press Run.")
    if "stitch" in low or "combine" in low or "final film" in low:
        r = tools.call("stitch_videos", {})
        return f"Stitched {r.get('clips')} clips into {r.get('saved_to')}." if "saved_to" in r else f"Could not stitch: {r.get('error')}"
    if "run" in low:
        r = tools.call("run_workflow", {})
        return f"Run requested: {r.get('state', r.get('error'))}. {r.get('message', '')}"
    if "script" in low or "story" in low:
        premise = text[:50]
        r = tools.call("generate_script", {"premise": premise, "shots": 5})
        return f"Script written to {r.get('saved_to')} and added to the canvas as a Script node."
    if "what" in low and ("in here" in low or "files" in low):
        a = tools.call("list_assets", {})
        return f"The project has {len(a['files'])} files in {len(a['folders'])} folders."
    if "image" in low:
        return "Image generation needs an image provider (not wired in this POC). Upload images in the asset manager, or add a Load Image node."
    return ("(Offline agent: add a Gemini key to config/credentials/llm.json for open-ended chat.) Try: 'make a 5-shot microdrama about a haunted noodle shop', 'write a script', or 'run'.")


def _summarize(actions: list[dict]) -> str:
    """Fallback reply when the model made tool calls but returned no text."""
    ok = [a for a in actions if "error" not in (a.get("result") or {})]
    bad = [a for a in actions if "error" in (a.get("result") or {})]
    nodes = [a for a in ok if a["tool"] == "create_node"]
    parts = []
    scripts = [a for a in ok if a["tool"] == "generate_script"]
    if scripts:
        parts.append(f"wrote a script to {scripts[-1]['result']['saved_to']}")
    if nodes:
        shots = sum(1 for a in nodes if a["args"].get("type") == "Wan22ImageToVideo")
        parts.append(f"added {len(nodes)} nodes" + (f" ({shots} shot{'s' if shots != 1 else ''})" if shots else ""))
    wires = sum(1 for a in ok if a["tool"] == "connect_nodes")
    if wires:
        parts.append(f"made {wires} connections")
    for a in ok:
        if a["tool"] == "stitch_videos":
            parts.append(f"stitched {a['result']['clips']} clips into {a['result']['saved_to']}")
        if a["tool"] == "run_workflow":
            parts.append(f"started a run ({a['result'].get('state')})")
    text = ("I " + ", ".join(parts) + ".") if parts else "Done."
    if bad:
        text += f" {len(bad)} step(s) failed: {bad[0]['result']['error']}"
    return text


def chat(pid: str, message: str, bound: str = "", model: str = "") -> dict:
    hist = storage.get_chat(pid)
    hist.append({"role": "user", "content": message})
    tools = Tools(pid)
    cfg = llm_config()
    notice = ""
    if is_placeholder(cfg.get("api_key")):
        reply = _scripted(message, tools)
    else:
        try:
            system = system_prompt(pid, bound, tools.graph)
            fn = _anthropic if cfg.get("provider") == "anthropic" else _gemini
            with costs.project_ctx(pid):
                reply = fn(cfg, system, hist[-16:], tools)
        except Exception as e:  # noqa: BLE001
            notice = f"LLM call failed ({type(e).__name__}); used the offline agent."
            tools = Tools(pid)
            reply = _scripted(message, tools)
    tools.finish()
    if reply.strip() in ("", "Done.") and tools.actions:
        reply = _summarize(tools.actions)
    hist.append({"role": "assistant", "content": reply})
    storage.save_chat(pid, hist)
    return {"reply": reply, "actions": tools.actions, "graph_changed": tools.dirty, "notice": notice}
