"""The AI Writer node: asks the LLM (the user's own Gemini key) for a script, an image prompt or a video shot prompt on the spot."""
from __future__ import annotations

import re

import httpx

from . import costs, scriptlib, storage
from .config import is_placeholder, llm_config
from .providers.base import ProviderError

MODES = ("script", "image", "shot")

_RULES = {
    "script": ("You write scripts for short AI-generated films. Output ONLY the script, in exactly this markdown format: a '# Title' line, then a header with "
               "'**Style:**', '**Characters:**' (each character with fixed, distinctive visual details so they can be drawn identically every time) and '**Setting:**', "
               "then EXACTLY {n} sections titled '### Shot 1', '### Shot 2' and so on. Each section has 'Visual:', 'Action:', 'Dialogue:' (spoken lines in quotes, saying who "
               "speaks and how) and 'Audio:' lines. Every shot is one continuous ~5 second shot. No commentary before or after."),
    "image": ("You write prompts for an AI image generator. Output ONLY one prompt of 60 to 120 words: subject, setting, composition, lighting and art style. "
              "Describe every character with the SAME fixed visual details used in the script header so they look identical across images. No preamble, no quotes."),
    "shot": ("You write prompts for an AI video generator that also creates sound. Output ONLY one prompt: a vivid single continuous shot with the characters named "
             "consistently, what moves, camera, setting, spoken lines in quotes (who says them and how) and the sounds. Say 'No background music.' if the soundtrack is added "
             "separately. No preamble."),
}


def _context_from_graph(graph: dict, node_id: str | None) -> str:
    """Text arriving on the node's 'context' port: a Script 'Shot N' section, another writer's result, or an image's prompt."""
    node = next((n for n in graph.get("nodes", []) if n["id"] == node_id), None)
    if not node:
        return ""
    for i, p in enumerate(node.get("inputs", [])):
        if p["name"] != "context":
            continue
        for l in graph.get("links", []):
            if l["to"] == node["id"] and l["toSlot"] == i:
                src = next((n for n in graph["nodes"] if n["id"] == l["from"]), None)
                if not src:
                    continue
                if src["type"] == "ScriptNote":
                    ps = scriptlib.shot_prompts(src.get("note") or "")
                    return ps[l["fromSlot"]] if l["fromSlot"] < len(ps) else ""
                w = {x["name"]: x["value"] for x in src.get("widgets", [])}
                return str(w.get("result") or w.get("prompt") or "")
    return ""


def write(pid: str, mode: str, instruction: str, graph: dict | None = None, node_id: str | None = None) -> str:
    if mode not in MODES:
        raise ProviderError(f"Unknown writer mode '{mode}'.")
    cfg = llm_config()
    if is_placeholder(cfg.get("api_key")) or cfg.get("provider", "gemini") != "gemini":
        raise ProviderError("The AI Writer needs a Gemini key in config/credentials/llm.json.")
    graph = graph or storage.get_graph(pid)
    if not instruction.strip() and mode != "script":
        instruction = "Write it from the script and project context."
    n = 3
    m = re.search(r"(\d+)\s*[- ]?\s*shots?", instruction, re.I)
    if m:
        n = max(1, min(12, int(m.group(1))))
    system = _RULES[mode].format(n=n)
    script = next((x.get("note") or "" for x in graph.get("nodes", []) if x["type"] == "ScriptNote"), "")
    ctx = _context_from_graph(graph, node_id)
    chars = [f["path"] for f in storage.list_assets(pid)["files"] if f["path"].startswith("Characters/")]
    user = (f"Request: {instruction.strip()}\n\n"
            + (f"Text wired into this node (write about THIS):\n{ctx}\n\n" if ctx else "")
            + (f"The current script, for consistency:\n{script[:4000]}\n\n" if script and mode != "script" else "")
            + (f"Character sheets available: {chars}\n\n" if chars else "")
            + f"Project memory:\n{storage.get_memory(pid)[:1000]}")
    model = cfg.get("model") or "gemini-2.5-flash"
    url = (cfg.get("base_url") or "https://generativelanguage.googleapis.com/v1beta") + f"/models/{model}:generateContent"
    r = httpx.post(url, headers={"x-goog-api-key": cfg["api_key"]}, timeout=90,
                   json={"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}]})
    if r.status_code >= 400:
        raise ProviderError(f"The AI Writer call failed ({r.status_code}).")
    j = r.json()
    um = j.get("usageMetadata") or {}
    tin, tout = um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0) + um.get("thoughtsTokenCount", 0)
    with costs.project_ctx(pid):
        costs.record("llm", "gemini", model, tin + tout, "token", costs.estimate_llm(model, tin, tout), tokens_in=tin, tokens_out=tout)
    text = "".join(p.get("text", "") for p in ((j.get("candidates") or [{}])[0].get("content", {}).get("parts", []))).strip()
    text = re.sub(r"^```(?:markdown|md)?\s*|\s*```$", "", text).strip()
    if not text:
        raise ProviderError("The AI Writer returned nothing. Try rewording the request.")
    return text


def fill_empty(pid: str) -> int:
    """At run time: any AI Writer that feeds something but has no text yet writes it now (on the spot)."""
    g = storage.get_graph(pid)
    done = 0
    for n in g.get("nodes", []):
        if n["type"] != "AIWriter":
            continue
        w = {x["name"]: x for x in n["widgets"]}
        if str(w.get("result", {}).get("value") or "").strip() or not str(w.get("instruction", {}).get("value") or "").strip():
            continue
        if not any(l["from"] == n["id"] for l in g["links"]):
            continue
        mode = str(w.get("mode", {}).get("value") or "shot")
        if mode == "script":
            sc = next((m for l in g["links"] if l["from"] == n["id"] for m in g["nodes"] if m["id"] == l["to"] and m["type"] == "ScriptNote"), None)
            if sc and not (sc.get("note") or "").strip():
                text = write(pid, "script", str(w["instruction"]["value"]), g, n["id"])
                w["result"]["value"] = text
                sc["note"] = text
                if sc.get("source"):
                    storage.asset_path(pid, sc["source"]).write_text(text)
                done += 1
            continue
        w["result"]["value"] = write(pid, mode, str(w["instruction"]["value"]), g, n["id"])
        done += 1
    if done:
        scriptlib.apply_to_graph(g)
        storage.save_graph(pid, g)
    return done
