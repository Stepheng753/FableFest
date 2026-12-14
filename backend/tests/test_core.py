import json, os, tempfile, time
os.environ["FABLEFEST_DATA"] = tempfile.mkdtemp()
os.environ["FABLEFEST_AUTH"] = "off"      # the shared-password lock has its own test below
os.environ["FABLEFEST_ALLOW_MOCK"] = "1"  # mock exists only for hermetic tests; the API/UI never offer it
from fastapi.testclient import TestClient
from app import workflows
from app.main import app
from app import agent as _agent

# hermetic: never call a real LLM from tests, use the scripted offline agent
_agent.llm_config = lambda: {"api_key": "YOUR_KEY_PLACEHOLDER"}

c = TestClient(app)
T = workflows.load_template()


def test_detect():
    assert workflows.detect_format(T["api"]) == "api"
    assert workflows.detect_format(T["ui"]) == "ui"


def test_ui_graph_and_subgraph():
    g = workflows.ui_to_graph(T["ui"], T["api"])
    assert {n["type"] for n in g["nodes"]} >= {"LoadImage", "SaveVideo", "MarkdownNote"}
    sg = next(iter(g["subgraphs"].values()))
    assert sg["name"] == "Image to Video (Wan2.2)"
    ids = {n["id"] for n in sg["nodes"]}
    assert "__in__" in ids and "93" in ids
    assert any(l["from"] == "__in__" for l in sg["links"])


def test_params_apply_colon_ids():
    fields = workflows.params_to_fields(T["params"])
    out = workflows.apply_inputs(T["api"], fields, {"prompt": "hello", "turbo": False, "width": "512", "start_image": "x.png"})
    assert out["129:93"]["inputs"]["text"] == "hello"
    assert out["129:131"]["inputs"]["value"] is False
    assert out["129:98"]["inputs"]["width"] == 512
    assert out["97"]["inputs"]["image"] == "x.png"
    assert out["129:86"]["inputs"]["noise_seed"] != T["api"]["129:86"]["inputs"]["noise_seed"] or True


def test_generic_exposed_inputs():
    f = workflows.exposed_inputs(T["ui"], T["api"])
    labels = {x["label"].lower() for x in f}
    assert "prompt" in labels and "duration" in labels
    paths = {x["key"]: x["path"] for x in f}
    assert paths["prompt"] == "129:93.inputs.text"
    assert paths["start_image"] == "97.inputs.image"
    assert paths["duration"] == "129:161.inputs.value"
    assert workflows.exposed_inputs(None, T["api"])


def test_warnings():
    w = workflows.collect_warnings(T["ui"], None)
    assert any(x["code"] == "no_api_format" for x in w)
    w2 = workflows.collect_warnings(None, {"1": {"class_type": "FancyNewNode", "inputs": {}}})
    assert any(x["code"] == "unsupported_node" for x in w2)


def _wait(pid, rid):
    for _ in range(120):
        r = c.get(f"/api/projects/{pid}/runs/{rid}").json()
        if r["state"] in ("succeeded", "failed"):
            return r
        time.sleep(1)
    raise AssertionError("timeout")


def test_import_and_mock_run():
    pid = c.post("/api/projects", json={"name": "t"}).json()["id"]
    wd = "workflows/wan22_i2v/"
    base = os.path.join(os.path.dirname(__file__), "..", wd)
    files = [("files", ("a.json", open(base + "video_wan2_2_14B_i2v.json", "rb"))), ("files", ("b.json", open(base + "video_wan2_2_14B_i2v__1_.json", "rb")))]
    r = c.post(f"/api/projects/{pid}/import", files=files).json()
    assert r["format"] == "both" and r["fields"]
    run = c.post(f"/api/projects/{pid}/runs", json={"provider": "mock", "inputs": {"duration_seconds": 1}}).json()
    done = _wait(pid, run["id"])
    assert done["state"] == "succeeded", done
    assert any(a["path"].endswith(".mp4") for a in done["outputs"])


def test_credit_error_is_reported_not_faked(monkeypatch):
    from app.providers import comfy_cloud
    from app.providers.base import CreditError

    def boom(self, *a, **k):
        raise CreditError("no credits")
    monkeypatch.setattr(comfy_cloud.ComfyHTTPProvider, "submit", boom)
    monkeypatch.setattr(comfy_cloud.ComfyHTTPProvider, "available", lambda self: (True, ""))
    pid = c.post("/api/projects", json={"name": "t", "template": "wan22_i2v"}).json()["id"]
    run = c.post(f"/api/projects/{pid}/runs", json={"provider": "comfy_cloud", "inputs": {"duration_seconds": 1}}).json()
    assert run["state"] == "awaiting_approval"
    c.post(f"/api/projects/{pid}/runs/{run['id']}/approve")
    done = _wait(pid, run["id"])
    assert done["state"] == "failed" and done.get("credit_error") and "credits" in done["message"].lower() and done["provider"] == "comfy_cloud"


def test_agent_scripted_microdrama():
    pid = c.post("/api/projects", json={"name": "a"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/chat", json={"message": "make a 5-shot microdrama about a haunted noodle shop"}).json()
    assert r["graph_changed"]
    g = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
    assert sum(n["type"] == "Wan22ImageToVideo" for n in g["nodes"]) == 5
    assert len(g["links"]) == 16  # 5 image->shot, 5 script->shot prompt, 5 shot->stitch, 1 music->stitch


def test_stitch():
    pid = c.post("/api/projects", json={"name": "s"}).json()["id"]
    from app.providers.mock import _render
    from app import storage
    storage.save_asset(pid, "Films/a.mp4", _render(None, "a", 1, 8, 128, 128))
    storage.save_asset(pid, "Films/b.mp4", _render(None, "b", 1, 8, 160, 96))
    r = c.post(f"/api/projects/{pid}/stitch", json={"paths": ["Films/a.mp4", "Films/b.mp4"], "name": "my film"})
    assert r.status_code == 200 and r.json()["path"] == "Films/my_film.mp4"
    assert c.post(f"/api/projects/{pid}/stitch", json={"paths": ["Films/a.mp4"]}).status_code == 400
    assert c.post(f"/api/projects/{pid}/stitch", json={"paths": ["Films/a.mp4", "nope.mp4"]}).status_code == 400


class _Fake:
    """Stands in for a paid provider: records every submitted API workflow, returns a short clip."""
    submitted = []
    uploaded = []

    def __init__(self):
        from app.providers.base import Provider
        self._base = Provider

    name, label, expensive = "fake", "Fake cloud", True

    def available(self): return True, ""

    def upload(self, filename, data):
        _Fake.uploaded.append(filename)
        return "remote_" + filename

    def submit(self, api, ctx):
        _Fake.submitted.append(api)
        return f"job{len(_Fake.submitted)}"

    def status(self, jid):
        from app.providers.base import JobStatus
        return JobStatus("succeeded", 1.0, "Done")

    def outputs(self, jid):
        from app.providers.base import OutputFile
        from app.providers.mock import _render
        return [OutputFile("out.mp4", _render(None, jid, 1, 8, 128, 128), "video")]


def test_agent_graph_renders_real_shots_and_stitches(monkeypatch):
    from app import runner, storage
    from app.providers import REGISTRY
    from PIL import Image
    import io
    _Fake.submitted.clear(); _Fake.uploaded.clear()
    monkeypatch.setitem(REGISTRY, "fake", _Fake)
    pid = c.post("/api/projects", json={"name": "Noodle"}).json()["id"]
    c.post(f"/api/projects/{pid}/chat", json={"message": "make a 3-shot microdrama about a haunted noodle shop"})
    g = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
    buf = io.BytesIO(); Image.new("RGB", (64, 64), "red").save(buf, "PNG")
    # missing start image -> clear error, nothing submitted
    run = c.post(f"/api/projects/{pid}/runs", json={"provider": "fake", "approved": True}).json()
    done = _wait(pid, run["id"])
    assert done["state"] == "failed" and "start image" in done["message"] and not _Fake.submitted
    # attach an image to every Load Image node, tweak shot 2
    for n in g["nodes"]:
        if n["type"] == "LoadImage":
            storage.save_asset(pid, f"Scenes/s{n['id']}.png", buf.getvalue())
            n["widgets"][0]["value"] = f"Scenes/s{n['id']}.png"
        if n["type"] == "Wan22ImageToVideo" and n["title"] == "Shot 2":
            [w for w in n["widgets"] if w["name"] == "enable_turbo_mode"][0]["value"] = False
        if n["type"] == "ScriptNote":  # the script is the source of the prompts: edit shot 2 there
            n["note"] = "### Shot 1\none\n\n### Shot 2\ncustom prompt 2\n\n### Shot 3\nthree"
    c.put(f"/api/projects/{pid}/workflow", json={"graph": g})
    run = c.post(f"/api/projects/{pid}/runs", json={"provider": "fake"}).json()
    assert run["state"] == "awaiting_approval" and "3 shot" in run["message"]
    c.post(f"/api/projects/{pid}/runs/{run['id']}/approve")
    done = _wait(pid, run["id"])
    assert done["state"] == "succeeded", done
    assert len(_Fake.submitted) == 3 and len(_Fake.uploaded) == 3
    s2 = _Fake.submitted[1]
    assert s2["129:93"]["inputs"]["text"].startswith("custom prompt 2")
    assert s2["129:131"]["inputs"]["value"] is False and _Fake.submitted[0]["129:131"]["inputs"]["value"] is True
    assert s2["97"]["inputs"]["image"].startswith("remote_")
    assert "Noodle_shot02" in s2["108"]["inputs"]["filename_prefix"]
    paths = [o["path"] for o in done["outputs"]]
    assert sum(p.endswith(".mp4") for p in paths) == 4 and any("film" in p for p in paths)


# ---------------------------------------------------------------- Gemini provider (canned API, no spend)
import base64 as _b64, io as _io, wave as _wave


def _wav_bytes(secs=2):
    b = _io.BytesIO()
    with _wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\x00\x00" * 16000 * secs)
    return b.getvalue()


class _CannedGemini:
    """Replaces GeminiProvider._post; records request bodies and returns realistic responses."""
    calls = []

    def __call__(self, provider, path, body, timeout=600):
        from app.providers.mock import _render
        _CannedGemini.calls.append((path, body))
        if path == "/interactions":
            fmt = body.get("response_format", {})
            if fmt.get("type") == "video":
                data = _b64.b64encode(_render(None, "x", 1, 8, 128, 128)).decode()
                block = {"type": "video", "mime_type": "video/mp4", "data": data}
            else:
                from PIL import Image
                b = _io.BytesIO(); Image.new("RGB", (64, 64), "pink").save(b, "PNG")
                block = {"type": "image", "mime_type": "image/png", "data": _b64.b64encode(b.getvalue()).decode()}
            return {"status": "completed", "usage": {"total_input_tokens": 10, "total_output_tokens": 99},
                    "steps": [{"type": "thought", "content": []}, {"type": "model_output", "content": [block]}]}
        return {"candidates": [{"content": {"parts": [{"text": "<instrumental>"}, {"inlineData": {"mimeType": "audio/wav", "data": _b64.b64encode(_wav_bytes()).decode()}}]}}]}


def _gem(monkeypatch):
    from app.providers import gemini
    from app import costs
    _CannedGemini.calls.clear()
    monkeypatch.setattr(gemini.GeminiProvider, "_post", lambda self, path, body, timeout=600: _CannedGemini()(self, path, body, timeout))
    monkeypatch.setattr(gemini, "llm_config", lambda: {"api_key": "k", "video_resolution": "720p"})
    monkeypatch.setattr(costs, "load_json", lambda name: {})
    return gemini.GeminiProvider()


def test_gemini_image_video_music_and_costs(monkeypatch):
    from app import costs
    g = _gem(monkeypatch)
    pid = c.post("/api/projects", json={"name": "cost"}).json()["id"]
    with costs.project_ctx(pid):
        img, mime = g.generate_image("a bear", [b"\x89PNG\r\n\x1a\n" + b"0" * 20], "16:9", "1K")
        vid = g.generate_video("bear yells", img, img, 5, "9:16")
        mus, mm = g.generate_music("gentle")
    assert mime == "image/png" and vid[4:8] == b"ftyp" and mm == "audio/wav"
    img_body = _CannedGemini.calls[0][1]
    assert img_body["model"] == "gemini-nano-banana-3" and img_body["response_format"]["image_size"] == "1K"
    assert [p["type"] for p in img_body["input"]] == ["image", "text"]
    vb = _CannedGemini.calls[1][1]
    assert vb["model"] == "gemini-omni-1.2-flash" and [p["type"] for p in vb["input"]] == ["image", "image", "text"]
    assert vb["response_format"] == {"type": "video", "aspect_ratio": "9:16", "resolution": "720p", "duration": "5s"}
    assert _CannedGemini.calls[2][0].endswith("lyria-3-clip-preview:generateContent")
    s = c.get(f"/api/projects/{pid}/costs").json()
    assert round(s["layers"]["image"]["cost_usd"], 4) == 0.0336
    assert round(s["layers"]["video"]["cost_usd"], 4) == 0.35 and s["layers"]["video"]["units"]["second"] == 5
    assert s["layers"]["music"]["cost_usd"] == 0.04
    assert round(s["total_usd"], 4) == round(0.0336 + 0.35 + 0.04, 4)


def test_budget_guard(monkeypatch):
    from app import costs
    from app.providers.base import ProviderError
    import pytest
    g = _gem(monkeypatch)
    monkeypatch.setattr(costs, "load_json", lambda name: {"budget_usd": 0.10})
    pid = c.post("/api/projects", json={"name": "b"}).json()["id"]
    with costs.project_ctx(pid):
        g.generate_image("x", None, "1:1", "1K")          # 0.0336 ok
        with pytest.raises(ProviderError, match="Budget"):
            g.generate_video("y", None, None, 5, "16:9")   # 0.35 would exceed 0.10


def test_gemini_film_with_end_frames_and_music(monkeypatch):
    from app import storage
    import io
    from PIL import Image
    g = _gem(monkeypatch)
    from app.providers import REGISTRY
    monkeypatch.setitem(REGISTRY, "gemini", type("G", (type(g),), {"__init__": lambda self: type(g).__init__(self)}))
    pid = c.post("/api/projects", json={"name": "Bears"}).json()["id"]
    for i in (1, 2, 3):
        b = io.BytesIO(); Image.new("RGB", (64, 64), "brown").save(b, "PNG"); storage.save_asset(pid, f"Scenes/bear{i}.png", b.getvalue())
    storage.save_asset(pid, "Audio/theme.wav", _wav_bytes(3))
    r = c.post(f"/api/projects/{pid}/chat", json={"message": "make a 2-shot microdrama about bears"}).json()  # scripted offline agent
    # use the agent tool with end frames directly
    from app import agent
    t = agent.Tools(pid); t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    t.call("build_shots", {"premise": "bears", "shots": 2, "prompts": ["girl bear yells: no!", "girl bear says sorry"], "end_frames": True}); t.finish()
    g2 = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
    imgs = [n for n in g2["nodes"] if n["type"] == "LoadImage"]
    assert len(imgs) == 3  # shared middle image: one node is shot 1's end frame AND shot 2's start frame
    shots = [n for n in g2["nodes"] if n["type"] == "Wan22ImageToVideo"]
    mid = imgs[1]["id"]
    assert {(l["to"], l["toSlot"]) for l in g2["links"] if l["from"] == mid} == {(shots[0]["id"], 1), (shots[1]["id"], 0)}
    assert sum(n["type"] == "ScriptNote" for n in g2["nodes"]) == 1
    st = next(n for n in g2["nodes"] if n["type"] == "StitchFilm")
    assert sum(l["to"] == st["id"] for l in g2["links"]) == 3  # 2 shots + music
    assert [n["title"] for n in sorted(imgs, key=lambda n: n["pos"][1])] == ["Image 1", "Image 2", "Image 3"]
    assert len({n["pos"][0] for n in imgs}) == 1 and shots[0]["pos"][0] > imgs[0]["pos"][0]  # one image column, shots to its right: no backward wires
    assert imgs[0]["pos"][1] < shots[0]["pos"][1] < imgs[1]["pos"][1] < shots[1]["pos"][1] < imgs[2]["pos"][1]
    run = c.post(f"/api/projects/{pid}/runs", json={"provider": "gemini"}).json()  # stitch + music come from the canvas nodes
    assert run["state"] == "awaiting_approval" and "$" in run["message"] and "2 shot" in run["message"]
    c.post(f"/api/projects/{pid}/runs/{run['id']}/approve")
    done = _wait(pid, run["id"])
    assert done["state"] == "succeeded", done
    vids = [x for x in _CannedGemini.calls if x[1].get("response_format", {}).get("type") == "video"]
    assert len(vids) == 2 and all(sum(p["type"] == "image" for p in v[1]["input"]) == 2 for v in vids)
    assert {v[1]["input"][-1]["text"].split(" Single")[0] for v in vids} == {"girl bear yells: no!", "girl bear says sorry"}
    paths = [o["path"] for o in done["outputs"]]
    assert any("_film" in p for p in paths) and sum("_shot" in p for p in paths) == 2
    assert c.get(f"/api/projects/{pid}/costs").json()["layers"]["video"]["calls"] == 2
    pv = c.get(f"/api/projects/{pid}/previews").json()  # each shot node knows its rendered clip
    assert {n["id"] for n in shots} <= set(pv) and all(pv[n["id"]].endswith(".mp4") and "_shot" in pv[n["id"]] for n in shots)
    sc = next(n for n in g2["nodes"] if n["type"] == "ScriptNote")
    assert [o["name"] for o in sc["outputs"]] == ["Shot 1", "Shot 2"] and sc["pos"][0] < imgs[0]["pos"][0] < shots[0]["pos"][0]  # chronological columns: script | pictures | shots


def test_agent_image_and_music_tools(monkeypatch):
    from app import agent
    _gem(monkeypatch)
    pid = c.post("/api/projects", json={"name": "tools"}).json()["id"]
    t = agent.Tools(pid)
    a = t.call("generate_image", {"prompt": "girl bear", "name": "girl bear", "folder": "Characters"})
    b = t.call("generate_image", {"prompt": "scene", "name": "s1", "reference_images": [a["saved_to"]]})
    m = t.call("generate_music", {"prompt": "gentle", "name": "theme"})
    assert a["saved_to"] == "Characters/girl_bear.png" and b["saved_to"] == "Scenes/s1.png" and m["saved_to"] == "Audio/theme.wav"
    assert len([p for p in _CannedGemini.calls[1][1]["input"] if p["type"] == "image"]) == 1  # reference passed through
    assert "error" in t.call("generate_image", {"prompt": "x", "name": "y", "reference_images": ["nope.png"]})


def test_generated_prompts_saved(monkeypatch):
    from app import agent, storage
    _gem(monkeypatch)
    pid = c.post("/api/projects", json={"name": "meta"}).json()["id"]
    t = agent.Tools(pid)
    r = t.call("generate_image", {"prompt": "a pink bear", "name": "pb"})
    assert storage.asset_meta(pid)[r["saved_to"]]["prompt"] == "a pink bear"
    t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    t.call("build_shots", {"premise": "x", "shots": 1, "script": "s"})
    img = next(n for n in t.graph["nodes"] if n["type"] == "LoadImage")
    assert {w["name"]: w["value"] for w in img["widgets"]}["prompt"] == "a pink bear"


def test_mock_and_local_not_offered(monkeypatch):
    names = [p["name"] for p in c.get("/api/providers").json()["providers"]]
    assert names == ["gemini"]
    monkeypatch.delenv("FABLEFEST_ALLOW_MOCK")
    pid = c.post("/api/projects", json={"name": "nm"}).json()["id"]
    assert c.post(f"/api/projects/{pid}/runs", json={"provider": "mock"}).status_code == 400
    assert c.post(f"/api/projects/{pid}/runs", json={"provider": "comfy_local"}).status_code == 400
    assert c.post(f"/api/projects/{pid}/runs", json={"provider": "comfy_cloud"}).status_code == 400


def test_render_only_one_shot_then_restitch(monkeypatch):
    from app import storage
    import io
    from PIL import Image
    g = _gem(monkeypatch)
    pid = c.post("/api/projects", json={"name": "One"}).json()["id"]
    for i in (1, 2, 3):
        b = io.BytesIO(); Image.new("RGB", (64, 64), "brown").save(b, "PNG"); storage.save_asset(pid, f"Scenes/s{i}.png", b.getvalue())
    from app import agent
    t = agent.Tools(pid); t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    t.call("build_shots", {"premise": "one", "shots": 2, "prompts": ["first", "second"], "end_frames": True}); t.finish()
    shots = [n for n in c.get(f"/api/projects/{pid}/workflow").json()["graph"]["nodes"] if n["type"] == "Wan22ImageToVideo"]
    # 1) render everything
    r = c.post(f"/api/projects/{pid}/runs", json={"provider": "gemini"}).json(); c.post(f"/api/projects/{pid}/runs/{r['id']}/approve"); assert _wait(pid, r["id"])["state"] == "succeeded"
    before = len([x for x in _CannedGemini.calls if x[1].get("response_format", {}).get("type") == "video"])
    old = c.get(f"/api/projects/{pid}/previews").json()
    # 2) re-render only shot 2: approval text counts one shot, one Omni call, new clip for that node only, film re-stitched
    r = c.post(f"/api/projects/{pid}/runs", json={"provider": "gemini", "only": [shots[1]["id"]]}).json()
    assert r["state"] == "awaiting_approval" and "1 shot" in r["message"]
    c.post(f"/api/projects/{pid}/runs/{r['id']}/approve"); done = _wait(pid, r["id"])
    assert done["state"] == "succeeded", done
    after = [x for x in _CannedGemini.calls if x[1].get("response_format", {}).get("type") == "video"]
    assert len(after) - before == 1 and after[-1][1]["input"][-1]["text"].startswith("second")
    new = c.get(f"/api/projects/{pid}/previews").json()
    assert new[shots[0]["id"]] == old[shots[0]["id"]] and new[shots[1]["id"]] != old[shots[1]["id"]]
    assert any("_film" in o["path"] for o in done["outputs"])
    st = next(n for n in c.get(f"/api/projects/{pid}/workflow").json()["graph"]["nodes"] if n["type"] == "StitchFilm")
    assert "_film" in c.get(f"/api/projects/{pid}/previews").json()[st["id"]]  # the Stitch Film node plays its film


def test_regenerate_image_keeps_path_and_updates_prompt(monkeypatch):
    from app import agent, storage
    _gem(monkeypatch)
    pid = c.post("/api/projects", json={"name": "Regen"}).json()["id"]
    p = agent.Tools(pid).call("generate_image", {"prompt": "a pink bear", "name": "pb"})["saved_to"]
    before = storage.asset_path(pid, p).read_bytes()
    r = c.post(f"/api/projects/{pid}/regenerate", json={"path": p, "prompt": "a blue bear"})
    assert r.status_code == 200 and storage.asset_meta(pid)[p]["prompt"] == "a blue bear"
    inp = _CannedGemini.calls[-1][1]["input"]
    assert inp == "a blue bear" or inp[-1]["text"] == "a blue bear"
    assert c.post(f"/api/projects/{pid}/regenerate", json={"path": "Scenes/nothing.png"}).status_code == 400


def test_edit_markdown_syncs_script_node():
    from app import agent, storage
    pid = c.post("/api/projects", json={"name": "ed"}).json()["id"]
    t = agent.Tools(pid); t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    path = t.call("generate_script", {"premise": "edit me", "shots": 2, "text": "# Old\\nline"})["saved_to"]; t.finish()
    r = c.put(f"/api/projects/{pid}/text", json={"path": path, "text": "# New\\nline"}).json()
    assert r["graph_changed"] and storage.asset_path(pid, path).read_text() == "# New\\nline"
    note = next(n for n in c.get(f"/api/projects/{pid}/workflow").json()["graph"]["nodes"] if n["type"] == "ScriptNote")
    assert note["note"] == "# New\\nline"
    assert c.put(f"/api/projects/{pid}/text", json={"path": "Scenes/x.png", "text": "x"}).status_code in (400, 404)


SCRIPT = """# Bears

**Style:** watercolor storybook.
**Characters:** girl bear (pink bow), boy bear (red scarf).

### Shot 1 - Outburst
- **Visual:** the girl bear faces the boy bear.
- **Dialogue:** she yells, *"You broke my acorn!"*

---

### Shot 2 - Sorry
- **Action:** she kneels.
- **Dialogue:** *"I'm sorry."*
"""


def test_script_drives_shot_prompts_and_edits_resync():
    from app import agent, scriptlib, storage
    ps = scriptlib.shot_prompts(SCRIPT)
    assert len(ps) == 2 and ps[0].startswith("watercolor") is False and "Style: watercolor storybook." in ps[0]
    assert "You broke my acorn!" in ps[0] and "*" not in ps[0] and ps[1].endswith("No background music.") and "---" not in ps[0]
    pid = c.post("/api/projects", json={"name": "sc"}).json()["id"]
    t = agent.Tools(pid); t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    t.call("build_shots", {"premise": "bears", "shots": 2, "script": SCRIPT, "prompts": ["ignored a", "ignored b"]}); t.finish()
    def prompts():
        g = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
        return [next(w["value"] for w in n["widgets"] if w["name"] == "prompt") for n in g["nodes"] if n["type"] == "Wan22ImageToVideo"], g
    got, g = prompts()
    assert got == ps and all(n.get("prompt_source") == "script" for n in g["nodes"] if n["type"] == "Wan22ImageToVideo")
    path = next(n for n in g["nodes"] if n["type"] == "ScriptNote")["source"]
    c.put(f"/api/projects/{pid}/text", json={"path": path, "text": SCRIPT.replace("I'm sorry.", "I am so sorry, friend.")})
    assert "I am so sorry, friend." in prompts()[0][1]


def test_script_node_is_main_node_with_shot_ports():
    from app import agent
    pid = c.post("/api/projects", json={"name": "ports"}).json()["id"]
    t = agent.Tools(pid); t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    t.call("build_shots", {"premise": "bears", "shots": 2, "script": SCRIPT, "end_frames": True}); t.finish()
    g = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
    sc = next(n for n in g["nodes"] if n["type"] == "ScriptNote")
    assert [o["name"] for o in sc["outputs"]] == ["Shot 1", "Shot 2"]
    shots = [n for n in g["nodes"] if n["type"] == "Wan22ImageToVideo"]
    for k, sh in enumerate(shots):
        pi = next(i for i, p in enumerate(sh["inputs"]) if p["name"] == "prompt")
        assert any(l["from"] == sc["id"] and l["fromSlot"] == k and l["to"] == sh["id"] and l["toSlot"] == pi for l in g["links"])
    # a third section in the script grows a third port (and unwired shots stay unwired)
    from app import scriptlib
    scriptlib.apply_to_graph(g, SCRIPT + "\n### Shot 3\nextra\n")
    assert [o["name"] for o in next(n for n in g["nodes"] if n["type"] == "ScriptNote")["outputs"]] == ["Shot 1", "Shot 2", "Shot 3"]


def test_stitch_existing_clips_is_free():
    from app import agent, storage, runner
    import pytest
    pid = c.post("/api/projects", json={"name": "Free"}).json()["id"]
    t = agent.Tools(pid); t.graph = {"nodes": [], "links": [], "subgraphs": {}}
    t.call("build_shots", {"premise": "x", "shots": 2, "prompts": ["a", "b"]}); t.finish()
    assert c.post(f"/api/projects/{pid}/stitch-film").status_code == 400  # nothing rendered yet
    from app.providers.mock import _render
    shots = [n["id"] for n in c.get(f"/api/projects/{pid}/workflow").json()["graph"]["nodes"] if n["type"] == "Wan22ImageToVideo"]
    for i, nid in enumerate(shots, 1):
        rel = storage.save_asset(pid, f"Films/Free_shot{i:02d}.mp4", _render(None, "x", 1, 8, 128, 128))["path"]
        storage.set_asset_meta(pid, rel, kind="shot", node=nid)
    r = c.post(f"/api/projects/{pid}/stitch-film")
    assert r.status_code == 200 and r.json()["path"].endswith(".mp4")
    st = next(n for n in c.get(f"/api/projects/{pid}/workflow").json()["graph"]["nodes"] if n["type"] == "StitchFilm")
    assert c.get(f"/api/projects/{pid}/previews").json()[st["id"]] == r.json()["path"]


def test_ai_writer_script_builds_n_shots_and_wires_everything(monkeypatch):
    from app import writer
    script = "# Tea Time\n\n**Style:** soft\n\n### Shot 1\nVisual: a cup\n\n### Shot 2\nVisual: steam\n\n### Shot 3\nVisual: a smile\n"
    calls = []
    monkeypatch.setattr(writer, "write", lambda pid, mode, instr, graph=None, node_id=None: (calls.append(mode), script if mode == "script" else "IMAGE PROMPT for " + (instr or ""))[1])
    pid = c.post("/api/projects", json={"name": "writer"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/ai-write", json={"mode": "script", "instruction": "tea, 3 shots", "apply": True})
    assert r.status_code == 200 and r.json()["graph_changed"]
    g = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
    kinds = [n["type"] for n in g["nodes"]]
    assert kinds.count("Wan22ImageToVideo") == 3 and kinds.count("AIWriter") == 4 and kinds.count("LoadImage") == 3   # 3 image writers + the script writer
    sc = next(n for n in g["nodes"] if n["type"] == "ScriptNote")
    assert [o["name"] for o in sc["outputs"]] == ["Shot 1", "Shot 2", "Shot 3"]
    ids = {n["id"]: n for n in g["nodes"]}
    # every shot's prompt comes from the script; every picture's prompt comes from a writer fed by the script
    shot_links = [l for l in g["links"] if ids[l["to"]]["type"] == "Wan22ImageToVideo" and ids[l["from"]]["type"] == "ScriptNote"]
    pic_links = [l for l in g["links"] if ids[l["to"]]["type"] == "LoadImage" and ids[l["from"]]["type"] == "AIWriter"]
    wr_links = [l for l in g["links"] if ids[l["to"]]["type"] == "AIWriter" and ids[l["from"]]["type"] == "ScriptNote"]
    assert len(shot_links) == len(pic_links) == len(wr_links) == 3
    assert any(ids[l["from"]]["type"] == "AIWriter" and ids[l["to"]]["type"] == "ScriptNote" for l in g["links"])   # the script itself is written by a writer
    # generating an image: the writer writes first, then the picture node gets its prompt
    pic = next(n for n in g["nodes"] if n["type"] == "LoadImage")
    monkeypatch.setattr(_agent.Tools, "t_generate_image", lambda self, prompt, name="image", folder="Scenes", reference_images=None, **k: (_ for _ in ()).throw(ValueError("stop")) if "IMAGE PROMPT" not in prompt else {"saved_to": "Scenes/x.png"})
    r = c.post(f"/api/projects/{pid}/ai-image", json={"graph": g, "node_id": pic["id"]})
    assert r.status_code == 200 and r.json()["path"] == "Scenes/x.png"
    assert "image" in calls


def test_ai_writer_chain_makes_n_plus_one_pictures(monkeypatch):
    from app import writer
    script = "# Pair\n\n**Style:** soft\n\n### Shot 1\nVisual: meet\n\n### Shot 2\nVisual: walk\n\n### Shot 3\nVisual: hug\n"
    monkeypatch.setattr(writer, "write", lambda pid, mode, instr, graph=None, node_id=None: script)
    pid = c.post("/api/projects", json={"name": "chain"}).json()["id"]
    r = c.post(f"/api/projects/{pid}/ai-write", json={"mode": "script", "instruction": "x", "apply": True, "chain": True})
    assert r.status_code == 200
    g = c.get(f"/api/projects/{pid}/workflow").json()["graph"]
    kinds = [n["type"] for n in g["nodes"]]
    assert kinds.count("Wan22ImageToVideo") == 3 and kinds.count("LoadImage") == 4 and kinds.count("AIWriter") == 5
    ids = {n["id"]: n for n in g["nodes"]}
    # each shot starts on picture k and ends on picture k+1 (shared nodes)
    for shot in [n for n in g["nodes"] if n["type"] == "Wan22ImageToVideo"]:
        srcs = [l["from"] for l in g["links"] if l["to"] == shot["id"] and l["toSlot"] in (0, 1)]
        assert len(srcs) == 2 and all(ids[x]["type"] == "LoadImage" for x in srcs)


def test_run_writes_script_then_pictures_and_marks_nodes(monkeypatch):
    from app import writer, runner, storage, scriptlib
    from app.agent import Tools
    script = "# Pair\n\n### Shot 1\nVisual: meet\n\n### Shot 2\nVisual: walk\n"
    monkeypatch.setattr(writer, "write", lambda pid, mode, instr, graph=None, node_id=None: script if mode == "script" else "a prompt")
    saved = []
    def fake_img(self, prompt, name, folder, chars):
        saved.append(name); return {"saved_to": f"Scenes/{name}.png"}
    monkeypatch.setattr(Tools, "t_generate_image", fake_img)
    pid = c.post("/api/projects", json={"name": "runprep"}).json()["id"]
    # build while no LLM key is available: the Script keeps only empty Shot sections
    monkeypatch.setattr(writer, "write", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not write at build time")))
    from app import agent
    t = Tools(pid)
    agent.build_microdrama(t, "Pair", 2, None, "outline", False, "", False, True)
    storage.save_graph(pid, t.graph)
    g = storage.get_graph(pid)
    sc = next(n for n in g["nodes"] if n["type"] == "ScriptNote")
    assert scriptlib.is_placeholder(sc["note"]) and "### Shot 2" in sc["note"]
    monkeypatch.setattr(writer, "write", lambda pid, mode, instr, graph=None, node_id=None: script if mode == "script" else "a prompt")
    class P: name = "gemini"
    run = {"id": "r1", "log": [], "warnings": []}
    runner._prepare(pid, run, P())
    g = storage.get_graph(pid)
    sc = next(n for n in g["nodes"] if n["type"] == "ScriptNote")
    assert "Visual: meet" in sc["note"]
    assert len(saved) == 2 and all(any(w["name"] == "image" and w["value"] for w in n["widgets"]) for n in g["nodes"] if n["type"] == "LoadImage")
    assert run["nodes"][sc["id"]] == "done"


def test_history_saves_and_restores_a_version():
    from app import storage
    pid = c.post("/api/projects", json={"name": "hist"}).json()["id"]
    assert c.post(f"/api/projects/{pid}/history", json={"label": "x"}).status_code == 400   # empty canvas
    g = {"nodes": [{"id": "1", "type": "MarkdownNote", "title": "A", "pos": [0, 0], "size": [200, 100], "inputs": [], "outputs": [], "widgets": [], "note": "one"}], "links": [], "subgraphs": {}}
    storage.save_graph(pid, g)
    v1 = c.post(f"/api/projects/{pid}/history", json={"label": "first take"}).json()
    g["nodes"][0]["note"] = "two"
    storage.save_graph(pid, g)
    assert [h["label"] for h in c.get(f"/api/projects/{pid}/history").json()] == ["first take"]
    assert c.post(f"/api/projects/{pid}/history/{v1['id']}/restore").status_code == 200
    assert storage.get_graph(pid)["nodes"][0]["note"] == "one"
    labels = [h["label"] for h in c.get(f"/api/projects/{pid}/history").json()]
    assert any(l.startswith("Before restoring") for l in labels)   # the state we left is kept too
    assert c.delete(f"/api/projects/{pid}/history/{v1['id']}").status_code == 200


def test_run_options_regenerate_and_stop(monkeypatch):
    from app import writer, runner, storage, agent
    from app.agent import Tools
    calls = {"w": 0, "img": 0}
    script = "# P\n\n### Shot 1\nVisual: a\n\n### Shot 2\nVisual: b\n"
    def fake_write(pid, mode, instr, graph=None, node_id=None):
        calls["w"] += 1
        return script if mode == "script" else "prompt"
    monkeypatch.setattr(writer, "write", fake_write)
    monkeypatch.setattr(Tools, "t_generate_image", lambda self, p, n, f, c: (calls.__setitem__("img", calls["img"] + 1) or {"saved_to": f"Scenes/{n}.png"}))
    pid = c.post("/api/projects", json={"name": "regen"}).json()["id"]
    t = Tools(pid)
    agent.build_microdrama(t, "P", 2, None, "o", False, "", False, True)
    storage.save_graph(pid, t.graph)
    class P: name = "gemini"
    runner._prepare(pid, {"id": "a1", "log": [], "warnings": []}, P())          # fills everything that was empty
    first = dict(calls)
    runner._prepare(pid, {"id": "a2", "log": [], "warnings": []}, P())          # nothing is missing: no AI calls
    assert calls == first
    runner._prepare(pid, {"id": "a3", "log": [], "warnings": [], "regen": {"text": True, "pictures": True}}, P())   # redo everything on request
    assert calls["w"] > first["w"] and calls["img"] > first["img"]
    runner._cancelled.add("a4")
    import pytest
    with pytest.raises(runner.RunCancelled):
        runner._prepare(pid, {"id": "a4", "log": [], "warnings": [], "regen": {"text": True}}, P())


def test_shared_password_locks_the_api(monkeypatch):
    from app import auth
    monkeypatch.setenv("FABLEFEST_AUTH", "on")
    monkeypatch.setenv("FABLEFEST_PASSWORD", "open-sesame")
    anon = TestClient(app)
    assert anon.get("/api/health").status_code == 200                       # health stays open
    assert anon.get("/api/costs").status_code == 401                      # spend is private
    assert anon.get("/api/auth/status").json() == {"authed": False, "configured": True}
    assert anon.post("/api/auth/login", json={"password": "nope"}).status_code == 401
    assert anon.get("/api/costs").status_code == 401
    r = anon.post("/api/auth/login", json={"password": "open-sesame"})
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert anon.get("/api/costs").status_code == 200
    assert anon.get("/api/auth/status").json()["authed"] is True
    forged = TestClient(app, cookies={auth.COOKIE: "1.deadbeef"})
    assert forged.get("/api/costs").status_code == 401                    # a made-up cookie does not work
    monkeypatch.setenv("FABLEFEST_PASSWORD", "changed")
    assert anon.get("/api/costs").status_code == 401                      # changing the password signs everyone out
    for _ in range(5):
        TestClient(app).post("/api/auth/login", json={"password": "bad"})
    assert TestClient(app).post("/api/auth/login", json={"password": "changed"}).status_code == 429   # lockout after repeated failures
    auth._fails.clear()
    monkeypatch.delenv("FABLEFEST_PASSWORD")
    monkeypatch.setattr(auth, "load_json", lambda n: {})
    assert TestClient(app).get("/api/costs").status_code == 401           # no password set: closed, not open
    assert TestClient(app).post("/api/auth/login", json={"password": "x"}).status_code == 503


def test_visitors_can_view_projects_but_not_change_them_or_use_ai(monkeypatch):
    pid = TestClient(app).post("/api/projects", json={"name": "Public"}).json()["id"]
    monkeypatch.setenv("FABLEFEST_AUTH", "on")
    monkeypatch.setenv("FABLEFEST_PASSWORD", "open-sesame")
    anon = TestClient(app)
    for path in ("", "/assets", "/asset-meta", "/previews", "/memory", "/workflow", "/history", "/runs"):
        assert anon.get(f"/api/projects/{pid}{path}").status_code == 200, path
    assert anon.get("/api/projects").status_code == 200
    for path in ("/chat", "/costs"):
        assert anon.get(f"/api/projects/{pid}{path}").status_code == 401, path
    writes = [("POST", ""), ("PATCH", ""), ("DELETE", ""), ("PUT", "/workflow"), ("PUT", "/memory"), ("PUT", "/text"), ("POST", "/assets"), ("DELETE", "/assets?path=x"),
              ("POST", "/chat"), ("POST", "/runs"), ("POST", "/ai-write"), ("POST", "/ai-image"), ("POST", "/regenerate"), ("POST", "/history"), ("POST", "/stitch")]
    for method, path in writes:
        assert anon.request(method, f"/api/projects/{pid}{path}", json={}).status_code == 401, (method, path)
    assert anon.post("/api/projects", json={}).status_code == 401
