"""ComfyUI workflow handling.

UI format  (nodes, links, definitions.subgraphs) -> normalized graph for the canvas.
API format (id -> {class_type, inputs})           -> what providers execute.
API node IDs may contain colons ("129:93"); they are plain string keys.
"""
from __future__ import annotations

import copy
import json
import random
from pathlib import Path

from .config import WORKFLOWS_DIR

# Node classes the app knows how to draw/run (comfy-core subset + our native nodes).
KNOWN_NODES = {
    "LoadImage", "SaveVideo", "SaveImage", "PreviewImage", "MarkdownNote", "Note", "PrimitiveNode",
    "PrimitiveInt", "PrimitiveFloat", "PrimitiveBoolean", "PrimitiveString", "CLIPTextEncode", "CLIPLoader",
    "VAELoader", "VAEDecode", "UNETLoader", "LoraLoaderModelOnly", "KSampler", "KSamplerAdvanced",
    "ModelSamplingSD3", "WanImageToVideo", "CreateVideo", "ComfySwitchNode", "ComfyMathExpression",
    "EmptyLatentImage", "CheckpointLoaderSimple", "LoadVideo", "Wan22ImageToVideo", "ScriptNote",
}
MODEL_FIELDS = {"unet_name", "lora_name", "clip_name", "vae_name", "ckpt_name", "control_net_name"}
PARTNER_PREFIXES = ("Kling", "Veo", "Runway", "Luma", "Pika", "OpenAI", "Gemini", "Minimax", "Pixverse", "Sora", "Recraft", "Ideogram", "Flux2Pro", "Bfl", "Moonvalley", "Vidu", "Seedance", "Bytedance")
IN_ID, OUT_ID = "__in__", "__out__"


def detect_format(data) -> str:
    if isinstance(data, dict):
        if isinstance(data.get("nodes"), list) and "links" in data:
            return "ui"
        if data and all(isinstance(v, dict) and "class_type" in v for v in data.values()):
            return "api"
        if isinstance(data.get("prompt"), dict) and data["prompt"]:
            return "api"
    raise ValueError("Not a ComfyUI workflow: expected UI format (nodes/links) or API format (id -> class_type/inputs).")


def unwrap_api(data: dict) -> dict:
    return data["prompt"] if isinstance(data.get("prompt"), dict) and "class_type" not in data else data


# ---------------------------------------------------------------- UI -> graph
def _port_type(t) -> str:
    return str(t) if t not in (None, "*") else "*"


def _widgets_from_node(n: dict, api_inputs: dict | None) -> list[dict]:
    named = n.get("widgets_values_named")
    ws: list[dict] = []
    in_types = {i.get("name"): i.get("type") for i in n.get("inputs", [])}
    if isinstance(named, dict):
        for k, v in named.items():
            if k == "control_after_generate":
                continue
            ws.append({"name": k, "value": v, "type": in_types.get(k)})
    elif api_inputs is not None:
        for k, v in api_inputs.items():
            if not (isinstance(v, list) and len(v) == 2 and isinstance(v[1], int)):
                ws.append({"name": k, "value": v, "type": in_types.get(k)})
    else:
        vals = n.get("widgets_values")
        if isinstance(vals, list):
            for i, v in enumerate(vals):
                ws.append({"name": f"value_{i}", "value": v, "type": None})
        elif isinstance(vals, dict):
            ws.extend({"name": k, "value": v, "type": None} for k, v in vals.items())
    for w in ws:
        if w["type"] in (None, "*"):
            v = w["value"]
            w["type"] = "BOOLEAN" if isinstance(v, bool) else "INT" if isinstance(v, int) else "FLOAT" if isinstance(v, float) else "STRING"
    return ws


def _norm_node(n: dict, api: dict | None, prefix: str, subgraph_ids: set) -> dict:
    nid = str(n["id"])
    api_inputs = (api or {}).get(prefix + nid, {}).get("inputs") if api else None
    ntype = n.get("type", "Unknown")
    note = None
    if ntype in ("MarkdownNote", "Note"):
        vals = n.get("widgets_values") or []
        note = vals[0] if vals and isinstance(vals[0], str) else None
    ins = []
    for i in n.get("inputs", []):
        ins.append({"name": i.get("name"), "label": i.get("label"), "type": _port_type(i.get("type")),
                    "linked": i.get("link") is not None, "widget": bool(i.get("widget"))})
    outs = [{"name": o.get("name"), "type": _port_type(o.get("type"))} for o in n.get("outputs", [])]
    widgets = [] if note is not None else _widgets_from_node(n, api_inputs)
    ports_in = ins  # keep original slot order: link slots index into this list (UI hides widget-only ports)
    return {
        "id": nid, "type": ntype, "title": n.get("title") or ntype,
        "pos": [round(n.get("pos", [0, 0])[0]), round(n.get("pos", [0, 0])[1])],
        "size": [round(n.get("size", [300, 120])[0]), round(n.get("size", [300, 120])[1])],
        "mode": n.get("mode", 0), "inputs": ports_in, "outputs": outs, "widgets": widgets,
        "subgraph": ntype if ntype in subgraph_ids else None, "note": note,
        "promoted": [i["name"] for i in ins if i["widget"]] if ntype in subgraph_ids else [],
    }


def _links_top(raw: list) -> list[dict]:
    out = []
    for l in raw:
        if isinstance(l, list) and len(l) >= 6:
            out.append({"id": l[0], "from": str(l[1]), "fromSlot": l[2], "to": str(l[3]), "toSlot": l[4], "type": l[5]})
        elif isinstance(l, dict):
            out.append({"id": l["id"], "from": str(l["origin_id"]), "fromSlot": l["origin_slot"],
                        "to": str(l["target_id"]), "toSlot": l["target_slot"], "type": l.get("type")})
    return out


def _fix_pseudo(links: list[dict]) -> list[dict]:
    for l in links:
        if l["from"] == "-10":
            l["from"] = IN_ID
        if l["to"] == "-20":
            l["to"] = OUT_ID
    return links


def ui_to_graph(ui: dict, api: dict | None = None) -> dict:
    sgs = {sg["id"]: sg for sg in (ui.get("definitions", {}) or {}).get("subgraphs", [])}
    sg_ids = set(sgs)
    nodes = [_norm_node(n, api, "", sg_ids) for n in ui.get("nodes", [])]
    for n in nodes:
        if n["subgraph"] and n["title"] == n["type"]:
            n["title"] = sgs[n["subgraph"]].get("name", "Subgraph")
    subgraphs = {}
    for sid, sg in sgs.items():
        # which outer instance id(s) use this subgraph, to look up API ids like "129:93"
        outer = next((str(n["id"]) for n in ui["nodes"] if n.get("type") == sid), None)
        pre = f"{outer}:" if outer else ""
        inner = [_norm_node(n, api, pre, sg_ids) for n in sg.get("nodes", [])]
        sin = {"id": IN_ID, "type": "SubgraphInput", "title": "Inputs", "pos": [sg["inputNode"]["bounding"][0], sg["inputNode"]["bounding"][1]],
               "size": [190, 60 + 28 * len(sg.get("inputs", []))], "mode": 0, "inputs": [],
               "outputs": [{"name": i.get("label") or i["name"], "type": i["type"]} for i in sg.get("inputs", [])], "widgets": [], "subgraph": None, "note": None, "promoted": []}
        sout = {"id": OUT_ID, "type": "SubgraphOutput", "title": "Outputs", "pos": [sg["outputNode"]["bounding"][0], sg["outputNode"]["bounding"][1]],
                "size": [150, 60 + 28 * len(sg.get("outputs", []))], "mode": 0,
                "inputs": [{"name": o["name"], "label": None, "type": o["type"], "linked": True, "widget": False} for o in sg.get("outputs", [])],
                "outputs": [], "widgets": [], "subgraph": None, "note": None, "promoted": []}
        subgraphs[sid] = {"id": sid, "name": sg.get("name", "Subgraph"), "nodes": [sin, sout] + inner,
                          "links": _fix_pseudo(_links_top(sg.get("links", []))),
                          "inputs": [{"name": i["name"], "label": i.get("label"), "type": i["type"]} for i in sg.get("inputs", [])],
                          "outputs": [{"name": o["name"], "type": o["type"]} for o in sg.get("outputs", [])]}
    return {"nodes": nodes, "links": _links_top(ui.get("links", [])), "subgraphs": subgraphs}


# ---------------------------------------------------------------- API -> graph (auto layout)
def api_to_graph(api: dict) -> dict:
    """Used when only API format is given: lay nodes out in columns by depth."""
    depth: dict[str, int] = {}

    def d(nid: str, seen=()) -> int:
        if nid in depth:
            return depth[nid]
        if nid in seen:
            return 0
        deps = [d(str(v[0]), seen + (nid,)) for v in api[nid]["inputs"].values() if _is_link(v) and str(v[0]) in api]
        depth[nid] = (max(deps) + 1) if deps else 0
        return depth[nid]

    for nid in api:
        d(nid)
    cols: dict[int, int] = {}
    nodes, links, lid = [], [], 1
    out_slots: dict[str, int] = {}
    for nid, n in api.items():
        for v in n["inputs"].values():
            if _is_link(v):
                out_slots[str(v[0])] = max(out_slots.get(str(v[0]), 0), v[1] + 1)
    for nid, n in api.items():
        col = depth[nid]
        row = cols.get(col, 0)
        cols[col] = row + 1
        ins = [{"name": k, "label": None, "type": "*", "linked": True, "widget": False} for k, v in n["inputs"].items() if _is_link(v)]
        ws = [{"name": k, "value": v, "type": _infer(v)} for k, v in n["inputs"].items() if not _is_link(v)]
        h = 70 + 30 * (len(ins) + len(ws))
        nodes.append({"id": nid, "type": n["class_type"], "title": (n.get("_meta") or {}).get("title") or n["class_type"],
                      "pos": [col * 380, row * 320], "size": [320, max(h, 110)], "mode": 0, "inputs": ins,
                      "outputs": [{"name": f"out{i}", "type": "*"} for i in range(out_slots.get(nid, 0))], "widgets": ws,
                      "subgraph": None, "note": None, "promoted": []})
    for nid, n in api.items():
        names = [k for k, v in n["inputs"].items() if _is_link(v)]
        for slot, k in enumerate(names):
            v = n["inputs"][k]
            if str(v[0]) in api:
                links.append({"id": lid, "from": str(v[0]), "fromSlot": v[1], "to": nid, "toSlot": slot, "type": "*"})
                lid += 1
    return {"nodes": nodes, "links": links, "subgraphs": {}}


def _is_link(v) -> bool:
    return isinstance(v, list) and len(v) == 2 and isinstance(v[1], int) and isinstance(v[0], (str, int))


def _infer(v) -> str:
    return "BOOLEAN" if isinstance(v, bool) else "INT" if isinstance(v, int) else "FLOAT" if isinstance(v, float) else "STRING"


# ---------------------------------------------------------------- exposed inputs
def _kind_for(t: str, name: str) -> str:
    t = (t or "").upper()
    if name in ("seed", "noise_seed"):
        return "seed"
    return {"STRING": "text", "INT": "int", "FLOAT": "float", "BOOLEAN": "bool", "COMBO": "combo", "IMAGE": "image"}.get(t, "text")


def exposed_inputs(ui: dict | None, api: dict | None) -> list[dict]:
    """Form fields for a workflow: [{key,label,type,path,default,upload?}]."""
    fields: list[dict] = []
    if ui:
        sgs = {sg["id"]: sg for sg in ui.get("definitions", {}).get("subgraphs", [])}
        links = {l["id"]: l for l in _links_top(ui.get("links", []))}
        for node in ui.get("nodes", []):
            sg = sgs.get(node.get("type"))
            if not sg:
                continue
            outer = str(node["id"])
            inner_by_id = {n["id"]: n for n in sg.get("nodes", [])}
            named = node.get("widgets_values_named") or {}
            for idx, spec in enumerate(sg.get("inputs", [])):
                sink = next((l for l in _links_top(sg.get("links", [])) if l["from"] == "-10" and l["fromSlot"] == idx), None)
                path, default = None, None
                if spec["type"] == "IMAGE":  # fed from an outer LoadImage
                    ext = next((l for l in links.values() if l["to"] == outer and node["inputs"][l["toSlot"]]["name"] == spec["name"]), None) if node.get("inputs") else None
                    if ext and api and ext["from"] in api and api[ext["from"]]["class_type"] == "LoadImage":
                        path, default = f"{ext['from']}.inputs.image", api[ext["from"]]["inputs"].get("image")
                elif sink:
                    tn = inner_by_id.get(int(sink["to"])) if sink["to"].lstrip("-").isdigit() else None
                    if tn:
                        tname = tn["inputs"][sink["toSlot"]]["name"]
                        path = f"{outer}:{tn['id']}.inputs.{tname}"
                        default = (api or {}).get(f"{outer}:{tn['id']}", {}).get("inputs", {}).get(tname, (tn.get("widgets_values_named") or {}).get(tname))
                if default is None:
                    default = named.get(spec["name"])
                label = spec.get("label") or spec["name"]
                fields.append({"key": _slug(label), "label": label.replace("_", " ").capitalize() if label == spec["name"] else label.replace("_", " ").capitalize(),
                               "type": _kind_for(spec["type"], spec["name"]), "path": path, "default": default,
                               "upload": spec["type"] == "IMAGE", "node": outer, "subgraph": sg.get("name"),
                               "widget": {"node": outer, "name": spec["name"]}})
    elif api:
        for nid, n in api.items():
            ct, inp = n["class_type"], n["inputs"]
            title = (n.get("_meta") or {}).get("title") or ct
            pick = []
            if ct == "LoadImage":
                pick = [("image", "image")]
            elif ct in ("CLIPTextEncode", "PrimitiveString"):
                pick = [("text" if ct == "CLIPTextEncode" else "value", "text")]
            elif ct.startswith("KSampler"):
                pick = [(k, "seed" if "seed" in k else _infer(inp[k]).lower()) for k in ("seed", "noise_seed", "steps", "cfg") if k in inp]
            elif ct.startswith("Empty") and "width" in inp:
                pick = [("width", "int"), ("height", "int")]
            elif ct == "SaveVideo":
                pick = []
            for fld, kind in pick:
                v = inp.get(fld)
                if _is_link(v):
                    continue
                fields.append({"key": _slug(f"{nid}_{fld}"), "label": f"{title}: {fld}", "type": {"float": "float", "int": "int"}.get(kind, kind),
                               "path": f"{nid}.inputs.{fld}", "default": v, "upload": ct == "LoadImage", "node": nid, "subgraph": None})
    seen = set()
    for f in fields:
        while f["key"] in seen:
            f["key"] += "_"
        seen.add(f["key"])
    return fields


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in s.lower()).strip("_")


# ---------------------------------------------------------------- params.json + apply
def load_template(slug: str = "wan22_i2v") -> dict:
    d = WORKFLOWS_DIR / slug
    params = json.loads((d / "params.json").read_text())
    api = json.loads((d / params["api_file"]).read_text())
    ui = json.loads((d / params["ui_file"]).read_text())
    return {"slug": slug, "params": params, "api": api, "ui": ui}


def params_to_fields(params: dict) -> list[dict]:
    return [{"key": k, "label": v.get("label", k), "type": v["type"], "path": v["path"], "default": v.get("default"),
             "upload": bool(v.get("upload")), "hidden": bool(v.get("keep_default")), "randomize": bool(v.get("randomize"))}
            for k, v in params["params"].items()]


def set_path(api: dict, path: str, value) -> bool:
    nid, _, field = path.partition(".inputs.")
    if nid in api and field:
        api[nid]["inputs"][field] = value
        return True
    return False


def apply_inputs(api: dict, fields: list[dict], values: dict) -> dict:
    """Return a copy of the API workflow with form values applied. Seeds randomize per run unless given."""
    out = copy.deepcopy(api)
    for f in fields:
        if not f.get("path"):
            continue
        v = values.get(f["key"], None)
        if f["type"] == "seed" and (v in (None, "", -1) or f.get("randomize")):
            v = random.randint(0, 2**50)
        if v is None:
            continue
        v = _coerce(v, f["type"])
        set_path(out, f["path"], v)
    return out


def _coerce(v, kind: str):
    try:
        if kind in ("int", "seed"):
            return int(float(v))
        if kind == "float":
            return float(v)
        if kind == "bool":
            return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
    except (TypeError, ValueError):
        return v
    return v


def sync_graph_widgets(api: dict, graph: dict) -> dict:
    """Push canvas widget edits into the API workflow for matching node ids."""
    out = copy.deepcopy(api)

    def walk(nodes, prefix):
        for n in nodes:
            key = prefix + n["id"]
            if key in out:
                for w in n.get("widgets", []):
                    cur = out[key]["inputs"].get(w["name"], object())
                    if not _is_link(cur) and w["name"] in out[key]["inputs"]:
                        out[key]["inputs"][w["name"]] = w["value"]
            if n.get("subgraph") and n["subgraph"] in graph.get("subgraphs", {}):
                walk(graph["subgraphs"][n["subgraph"]]["nodes"], f"{n['id']}:")

    walk(graph.get("nodes", []), "")
    return out


# ---------------------------------------------------------------- warnings
def collect_warnings(ui: dict | None, api: dict | None, available_models: dict | None = None) -> list[dict]:
    warns: list[dict] = []
    classes: dict[str, set] = {}
    if api:
        for nid, n in api.items():
            classes.setdefault(n["class_type"], set()).add(nid)
    if ui:
        sg_ids = {sg["id"] for sg in ui.get("definitions", {}).get("subgraphs", [])}
        stack = list(ui.get("nodes", [])) + [n for sg in ui.get("definitions", {}).get("subgraphs", []) for n in sg.get("nodes", [])]
        for n in stack:
            if n.get("type") not in sg_ids:
                classes.setdefault(n.get("type", "?"), set()).add(str(n.get("id")))
    for c in sorted(classes):
        if c.startswith(PARTNER_PREFIXES):
            warns.append({"level": "info", "code": "partner_node", "message": f"{c} is a partner (paid API) node; Comfy Cloud needs extra_data.api_key_comfy_org to run it."})
        elif c not in KNOWN_NODES:
            warns.append({"level": "warn", "code": "unsupported_node", "message": f"Node type '{c}' is not built in. It is drawn generically and only runs on a provider that has it."})
    models: dict[str, set] = {}
    for n in (api or {}).values():
        for k, v in n["inputs"].items():
            if k in MODEL_FIELDS and isinstance(v, str):
                models.setdefault(k, set()).add(v)
    for k, vs in sorted(models.items()):
        for v in sorted(vs):
            avail = (available_models or {}).get(k)
            if avail is not None and v not in avail:
                warns.append({"level": "warn", "code": "missing_model", "message": f"Model '{v}' ({k}) was not found on the selected provider."})
            elif avail is None:
                warns.append({"level": "info", "code": "model_required", "message": f"Requires model '{v}' ({k}); availability is verified on the provider at run time."})
    if ui and not api:
        warns.append({"level": "warn", "code": "no_api_format", "message": "UI-format workflow only: it can be displayed and edited, but running needs the API-format export too (Export (API) in ComfyUI). Mock runs still work."})
    return warns


def partner_nodes(api: dict | None) -> bool:
    return bool(api) and any(n["class_type"].startswith(PARTNER_PREFIXES) for n in api.values())


def output_prefixes(api: dict | None) -> list[str]:
    return [n["inputs"].get("filename_prefix", "") for n in (api or {}).values() if n["class_type"].startswith("Save") and isinstance(n["inputs"].get("filename_prefix"), str)]


def link_widgets(fields: list[dict], generic: list[dict]) -> list[dict]:
    """Copy canvas-widget references from generic exposed fields onto params.json fields (matched by API path)."""
    by_path = {g["path"]: g for g in generic if g.get("path") and g.get("widget")}
    for f in fields:
        g = by_path.get(f.get("path"))
        if g:
            f["widget"] = g["widget"]
    return fields
