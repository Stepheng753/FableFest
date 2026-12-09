"""Turn a markdown script into per-shot video prompts, so the script is the single source of truth for what each shot says and does."""
from __future__ import annotations

import re

SHOT_HEAD = re.compile(r"^#{2,4}\s*Shot\s*(\d+)\b.*$", re.I | re.M)
TAIL = "Single continuous shot. No background music."


def _plain(text: str) -> str:
    out = []
    for ln in text.splitlines():
        ln = re.sub(r"^\s*(?:[-*+]\s+|>\s*|\d+\.\s+)", "", ln.strip())
        ln = re.sub(r"[*_`]+", "", ln).strip()
        if ln and ln != "---":
            out.append(ln)
    return " ".join(out)


def parse(text: str) -> tuple[str, list[str]]:
    """(header, [shot section text, ...]) in document order."""
    heads = list(SHOT_HEAD.finditer(text))
    if not heads:
        return "", []
    header = text[: heads[0].start()]
    header = re.sub(r"^#\s+.*$", "", header, count=1, flags=re.M)  # drop the title line
    secs = [text[h.end(): (heads[i + 1].start() if i + 1 < len(heads) else len(text))] for i, h in enumerate(heads)]
    return _plain(header), [_plain(s) for s in secs]


def shot_prompts(text: str) -> list[str]:
    header, secs = parse(text)
    return [" ".join(x for x in (header, s, "" if "background music" in s.lower() else TAIL) if x) for s in secs if s]


def script_from_prompts(premise: str, prompts: list) -> str:
    return f"# {premise}\n\n" + "\n\n".join(f"### Shot {i + 1}\n{p}" for i, p in enumerate(prompts))


def _prompt_port(node: dict) -> int:
    for i, p in enumerate(node["inputs"]):
        if p["name"] == "prompt":
            return i
    node["inputs"].append({"name": "prompt", "label": None, "type": "STRING", "linked": False, "widget": False})
    return len(node["inputs"]) - 1


def prompt_for(graph: dict, shot: dict) -> str | None:
    """The prompt a Shot node receives through its 'prompt' port from a Script node ('Shot N' output), or None if not wired."""
    for i, p in enumerate(shot["inputs"]):
        if p["name"] != "prompt":
            continue
        for l in graph.get("links", []):
            if l["to"] == shot["id"] and l["toSlot"] == i:
                src = next((n for n in graph["nodes"] if n["id"] == l["from"] and n["type"] in ("ScriptNote", "AIWriter")), None)
                if src and src["type"] == "AIWriter":
                    return next((str(w["value"]) for w in src.get("widgets", []) if w["name"] == "result" and str(w["value"]).strip()), None)
                if src:
                    ps = shot_prompts(src.get("note") or "")
                    return ps[l["fromSlot"]] if l["fromSlot"] < len(ps) else None
    return None


def ensure_ports(graph: dict) -> None:
    """Script nodes take an optional 'text' input (an AI Writer that writes the script); older graphs get it added."""
    for n in graph.get("nodes", []):
        if n["type"] == "ScriptNote" and not any(p["name"] == "text" for p in n.get("inputs", [])):
            n["inputs"] = [{"name": "text", "label": None, "type": "STRING", "linked": False, "widget": False}] + list(n.get("inputs", []))


def apply_to_graph(graph: dict, text: str | None = None) -> int:
    """Make Script nodes the source of the shot prompts: each script gets one 'Shot N' output port per section. Shots with no prompt wire are
    auto-wired to the FIRST script in order; any wire from any script is kept, and the shot's prompt text is refreshed from its wire."""
    ensure_ports(graph)
    scripts = [n for n in graph.get("nodes", []) if n["type"] == "ScriptNote"]
    if not scripts:
        return 0
    if text is not None:
        scripts[0]["note"] = text
    plist = {}
    for sc in scripts:
        plist[sc["id"]] = shot_prompts(sc.get("note") or "")
        sc["outputs"] = [{"name": f"Shot {i + 1}", "type": "STRING"} for i in range(len(plist[sc["id"]]))]
        graph["links"] = [l for l in graph["links"] if not (l["from"] == sc["id"] and l["fromSlot"] >= len(plist[sc["id"]]))]
    first = scripts[0]
    # picture nodes whose prompt port is fed by an AI Writer show that text as their prompt
    for im in [n for n in graph["nodes"] if n["type"] == "LoadImage"]:
        pi = next((i for i, p in enumerate(im["inputs"]) if p["name"] == "prompt"), None)
        if pi is None:
            continue
        il = next((l for l in graph["links"] if l["to"] == im["id"] and l["toSlot"] == pi), None)
        im["inputs"][pi]["linked"] = bool(il)
        src = next((a for a in graph["nodes"] if il and a["id"] == il["from"]), None)
        if src and src["type"] in ("AIWriter", "ScriptNote"):
            txt = ""
            if src["type"] == "AIWriter":
                txt = next((str(w["value"]) for w in src["widgets"] if w["name"] == "result"), "")
            elif il["fromSlot"] < len(plist.get(src["id"], [])):
                txt = plist[src["id"]][il["fromSlot"]]
            pw = next((w for w in im["widgets"] if w["name"] == "prompt"), None)
            if pw is None:
                pw = {"name": "prompt", "type": "STRING", "value": ""}
                im["widgets"].append(pw)
            if txt.strip():
                pw["value"] = txt
    shots = [n for n in graph["nodes"] if n["type"] == "Wan22ImageToVideo"]
    k = 0
    for idx, node in enumerate(shots):
        pi = _prompt_port(node)
        wl = next((l for l in graph["links"] if l["to"] == node["id"] and l["toSlot"] == pi and any(a["id"] == l["from"] and a["type"] == "AIWriter" for a in graph["nodes"])), None)
        if wl:   # fed by an AI Writer: its text is the prompt (not by a script)
            src = next(a for a in graph["nodes"] if a["id"] == wl["from"])
            txt = next((str(w["value"]) for w in src["widgets"] if w["name"] == "result"), "")
            node["inputs"][pi]["linked"] = True
            for w in node["widgets"]:
                if w["name"] == "prompt" and txt.strip():
                    w["value"] = txt
            node["prompt_source"] = "writer"
            continue
        link = next((l for l in graph["links"] if l["to"] == node["id"] and l["toSlot"] == pi and l["from"] in plist), None)
        if not link and idx < len(plist[first["id"]]) and not any(l["to"] == node["id"] and l["toSlot"] == pi for l in graph["links"]):
            link = {"id": max([l["id"] for l in graph["links"]] + [0]) + 1, "from": first["id"], "fromSlot": idx, "to": node["id"], "toSlot": pi, "type": "STRING"}
            graph["links"].append(link)
        node["inputs"][pi]["linked"] = bool(link) or any(l["to"] == node["id"] and l["toSlot"] == pi for l in graph["links"])
        if link:
            for w in node["widgets"]:
                if w["name"] == "prompt":
                    w["value"] = plist[link["from"]][link["fromSlot"]]
            node["prompt_source"] = "script"
            k += 1
    return k


PLACEHOLDER_MARK = "(waiting for the AI Writer)"


def placeholder_script(title: str, shots: int) -> str:
    """Empty-looking script with the right number of Shot sections; the AI Writer replaces it when the run starts."""
    body = "\n\n".join(f"### Shot {k}\n{PLACEHOLDER_MARK}" for k in range(1, max(1, shots) + 1))
    return f"# {title or 'Script'}\n\n{body}\n"


def is_placeholder(text: str | None) -> bool:
    return not (text or "").strip() or PLACEHOLDER_MARK in (text or "")
