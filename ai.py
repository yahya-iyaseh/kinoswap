"""Optional AI assistant: writes and improves prompts, suggests settings, finds what to swap, and checks results.

Providers: Claude (Anthropic SDK), and OpenAI, Gemini, Kimi, DeepSeek, Ollama or any OpenAI-compatible server (plain HTTP).
Nothing is sent anywhere unless the user turns a provider on. Keys live in the macOS Keychain (file fallback elsewhere).
"""
import base64, io, json, os, re, subprocess, sys, tempfile, urllib.request, urllib.error
from pathlib import Path
from PIL import Image

HERE = Path(__file__).resolve().parent
CONF = HERE / ".videoswap" / "ai.json"
KEYS = HERE / ".videoswap" / "ai_keys.json"   # only used when the Keychain is unavailable
SERVICE = "Video Swap AI"

PROVIDERS = [
    dict(id="anthropic", name="Claude", note="Anthropic", needs_key=True, vision=True, default_model="claude-opus-5-6",
         models=["claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"], key_url="https://platform.claude.com/settings/keys"),
    dict(id="openai", name="ChatGPT", note="OpenAI", needs_key=True, vision=True, base_url="https://api.openai.com/v1",
         default_model="gpt-6-luna", models=["gpt-6-luna", "gpt-6-astra"], key_url="https://platform.openai.com/api-keys", schema=True),
    dict(id="gemini", name="Gemini", note="Google", needs_key=True, vision=True, base_url="https://generativelanguage.googleapis.com/v1beta/openai",
         default_model="gemini-3.8-flash", models=["gemini-3.8-flash"], key_url="https://aistudio.google.com/apikey", schema=True),
    dict(id="kimi", name="Kimi", note="Moonshot AI", needs_key=True, vision=True, base_url="https://api.moonshot.ai/v1",
         default_model="kimi-k2.6", models=["kimi-k2.6"], key_url="https://platform.kimi.ai/console/api-keys"),
    dict(id="deepseek", name="DeepSeek", note="DeepSeek", needs_key=True, vision=True, base_url="https://api.deepseek.com",
         default_model="deepseek-flash", models=["deepseek-flash"], key_url="https://platform.deepseek.com/api_keys"),
    dict(id="ollama", name="Ollama", note="On this Mac", needs_key=False, vision=True, base_url="http://127.0.0.1:11434/v1",
         default_model="qwen3-vl", models=[], key_url=""),
    dict(id="custom", name="Other", note="OpenAI-compatible", needs_key=False, vision=True, custom_url=True, base_url="",
         default_model="", models=[], key_url=""),
]
BY_ID = {p["id"]: p for p in PROVIDERS}


# ---------- config & keys ----------
def config():
    try: return json.loads(CONF.read_text())
    except Exception: return {}

def _keychain(*args, input=None):
    return subprocess.run(["security", *args], capture_output=True, text=True, input=input)

def get_key(pid):
    if sys.platform == "darwin":
        r = _keychain("find-generic-password", "-s", SERVICE, "-a", pid, "-w")
        return r.stdout.strip() if r.returncode == 0 else None
    try: return json.loads(KEYS.read_text()).get(pid)
    except Exception: return None

def set_key(pid, key):
    if sys.platform == "darwin":
        # ponytail: the key is passed as an argument for a split second (visible to `ps` for this user only); stdin needs a tty
        r = _keychain("add-generic-password", "-U", "-s", SERVICE, "-a", pid, "-w", key)
        if r.returncode: raise RuntimeError("Couldn't save the key to the Keychain: " + r.stderr.strip())
        return
    d = {}
    if KEYS.exists(): d = json.loads(KEYS.read_text())
    d[pid] = key
    KEYS.parent.mkdir(parents=True, exist_ok=True)
    KEYS.write_text(json.dumps(d)); os.chmod(KEYS, 0o600)

def state():
    c = config(); pid = c.get("provider"); p = BY_ID.get(pid)
    return dict(enabled=bool(p), provider=pid, model=c.get("model"), url=c.get("url"),
                has_key=bool(p and (not p["needs_key"] or get_key(pid))), vision=bool(p and p["vision"]),
                providers=[{k: v for k, v in q.items() if k != "schema"} for q in PROVIDERS])

def configure(provider, model=None, key=None, url=None):
    """Save settings and make one tiny test call. Returns (state, reply)."""
    if not provider:
        CONF.parent.mkdir(parents=True, exist_ok=True); CONF.write_text("{}")
        return state(), ""
    p = BY_ID[provider]
    if key: set_key(provider, key)
    if p["needs_key"] and not get_key(provider) and provider != "anthropic":  # Claude can also use an `ant auth login` sign-in
        raise RuntimeError(f"Paste your {p['name']} API key first.")
    if p.get("custom_url") and not url: raise RuntimeError("Enter the server address, e.g. http://127.0.0.1:1234/v1")
    old = CONF.read_text() if CONF.exists() else None
    CONF.parent.mkdir(parents=True, exist_ok=True)
    CONF.write_text(json.dumps(dict(provider=provider, model=model or p["default_model"], url=url)))
    try:
        r = ask_json("This is a connection test.", ["Reply with the JSON object {\"ok\": true, \"name\": <your model name>}."],
                     {"ok": "boolean", "name": "string"}, effort="low")
    except Exception:
        if old is None: CONF.unlink()
        else: CONF.write_text(old)
        raise
    return state(), r.get("name") or "ready"

def list_models(provider, url=None):
    """Ask an OpenAI-compatible server which models it has (best effort)."""
    p = BY_ID[provider]
    if provider == "anthropic": return p["models"]
    base = (url or p.get("base_url") or "").rstrip("/")
    if not base.startswith("http"): return p["models"]
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/models", headers=_auth(provider)), timeout=10) as r: data = json.load(r)
        return sorted(m["id"].removeprefix("models/") for m in data.get("data", []))
    except Exception: return p["models"]


# ---------- the call ----------
def _img(path, edge=1024):
    """JPEG at most `edge` px on the long side. Returns (b64, w, h)."""
    im = Image.open(path).convert("RGB"); im.thumbnail((edge, edge))
    b = io.BytesIO(); im.save(b, "JPEG", quality=88)
    return base64.b64encode(b.getvalue()).decode(), im.width, im.height

def _auth(pid):
    k = get_key(pid)
    return {"Authorization": f"Bearer {k}"} if k else {}

def _schema(fields):
    """Tiny schema shorthand: {"name": "string", "tags": ["string"], "n": "integer"}."""
    def t(v):
        if isinstance(v, list): return {"type": "array", "items": t(v[0])}
        if isinstance(v, dict): return {"type": "object", "properties": {k: t(x) for k, x in v.items()}, "required": list(v), "additionalProperties": False}
        return {"type": v}
    return t(fields)

def _parse(text):
    try: return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if not m: raise RuntimeError("The assistant didn't reply with usable data. Try again.")
        return json.loads(m.group(0))

def ask_json(system, parts, fields, effort="low"):
    """parts: list of str (text) or ("image", path, label). Returns the parsed JSON object."""
    c = config(); pid = c.get("provider"); p = BY_ID.get(pid)
    if not p: raise RuntimeError("Turn on the assistant in Models → AI assistant.")
    schema = _schema(fields)
    if pid == "anthropic": return _claude(c, system, parts, schema, effort)
    return _openai_like(c, p, system, parts, schema)

def _claude(c, system, parts, schema, effort):
    import anthropic
    content = []
    for x in parts:
        if isinstance(x, str): content.append({"type": "text", "text": x})
        else:
            b, w, h = _img(x[1])
            content.append({"type": "text", "text": f"{x[2]} ({w}x{h} pixels):"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}})
    key = get_key("anthropic")
    try:
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()  # no key: ANTHROPIC_API_KEY or an `ant auth login` profile
        r = client.beta.messages.create(
            model=c.get("model") or "claude-opus-5-6", max_tokens=16000, system=system,
            messages=[{"role": "user", "content": content or [{"type": "text", "text": "Go."}]}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.AuthenticationError: raise RuntimeError("Claude rejected the API key. Check it in Models → AI assistant.")
    except anthropic.NotFoundError: raise RuntimeError(f"Claude doesn't know the model “{c.get('model')}”.")
    except anthropic.RateLimitError: raise RuntimeError("Claude is rate-limiting this key. Try again in a minute.")
    except anthropic.APIStatusError as e: raise RuntimeError(f"Claude error ({e.status_code}): {e.message}")
    except anthropic.APIConnectionError: raise RuntimeError("Couldn't reach Claude. Check your internet connection.")
    except (anthropic.AnthropicError, TypeError) as e:  # e.g. no credentials at all (raised as TypeError)
        if "api_key" in str(e) or "auth" in str(e).lower(): raise RuntimeError("Paste a Claude API key, or sign in once in Terminal with: ant auth login")
        raise
    if r.stop_reason == "refusal": raise RuntimeError("Claude declined this request.")
    if r.stop_reason != "end_turn": raise RuntimeError(f"Claude stopped early ({r.stop_reason}). Try again.")
    return _parse(next(b.text for b in reversed(r.content) if b.type == "text"))

def _openai_like(c, p, system, parts, schema):
    content = []
    for x in parts:
        if isinstance(x, str): content.append({"type": "text", "text": x})
        else:
            b, w, h = _img(x[1])
            content.append({"type": "text", "text": f"{x[2]} ({w}x{h} pixels):"})
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}})
    body = dict(model=c.get("model") or p["default_model"], messages=[
        {"role": "system", "content": system + "\nReply with only a JSON object matching this schema:\n" + json.dumps(schema)},
        {"role": "user", "content": content or "Go."}])
    body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema, "strict": True}} if p.get("schema") else {"type": "json_object"}
    base = (c.get("url") or p["base_url"]).rstrip("/")
    req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **_auth(p["id"])})
    try:
        with urllib.request.urlopen(req, timeout=180) as r: data = json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:300]
        try: msg = json.loads(msg)["error"]["message"]
        except Exception: pass
        if e.code in (401, 403): raise RuntimeError(f"{p['name']} rejected the API key. Check it in Models → AI assistant.")
        if e.code == 404 and p["id"] == "ollama": raise RuntimeError(f"Ollama doesn't have “{body['model']}”. In Terminal: ollama pull {body['model']}")
        raise RuntimeError(f"{p['name']} error ({e.code}): {msg}")
    except urllib.error.URLError:
        raise RuntimeError(f"Couldn't reach {p['name']}." + (" Is Ollama running?" if p["id"] == "ollama" else " Check your internet connection."))
    return _parse(data["choices"][0]["message"]["content"] or "")


# ---------- features ----------
STYLE = ("You help people use Video Swap, a tool that replaces one object in a short video clip with a new object shown in a reference image. "
         "The swap is done by the Wan 2.1 VACE video model guided by a text description. Good descriptions name the object, its material, colour, "
         "shape and size, and how it sits in the scene and the lighting, in one plain sentence of 15 to 40 words. No people's names, no camera jargon.")

def write_prompt(image, frame=None, hint=""):
    parts = [("image", image, "Reference image of the new object")]
    if frame: parts.append(("image", frame, "Frame from the video where it will go"))
    if hint: parts.append(f"The user's notes: {hint}")
    parts.append("Write the description of the new object as it should appear in this scene.")
    return ask_json(STYLE, parts, {"prompt": "string"})

def improve_prompt(prompt, image=None, frame=None):
    parts = [f"Current description: {prompt}"]
    if image: parts.append(("image", image, "Reference image of the new object"))
    if frame: parts.append(("image", frame, "Frame from the video"))
    parts.append("Rewrite the description so the swap looks more realistic and matches the reference. Keep the user's intent.")
    return ask_json(STYLE, parts, {"prompt": "string"})

SETTINGS_HELP = """Settings you can change:
- grow (0-48 px): how far the mask extends past the object. More for fuzzy edges, motion blur, or a new object bigger than the old one.
- feather (0-24): softness of the blend edge.
- strength (0.5-1.5): how strongly the reference image guides the result.
- steps (0 = automatic, else 4-40): more steps = slower but more detail.
- frames (17, 33, 49, 81 or 161 at 16 fps): clip length. 161 (10 s) takes about 3x as long as 81.
- fast (true/false): fast mode uses a distilled speed-up; false = best quality, about 3x slower.
- res ("480p" or "720p").
- shape ("outline" or "box"): "box" lets the new object have a different shape or size than the old one (taller, wider,
  another form; the default); "outline" makes it fill the old object's exact silhouette (only for a similar object, e.g.
  one mug for another: the large model copies details such as handles into the new object).
- seed_change (true/false): try a different random seed."""

def suggest(frame, points, prompt, duration):
    parts = [("image", frame, "Frame from the video"),
             f"The user tapped these points on the object to replace (as fractions of width and height): {points}. "
             f"New object: {prompt or 'not described yet'}. The video is {duration:.1f} s long.",
             SETTINGS_HELP, "Pick settings for the best realistic result and explain why in one short sentence."]
    r = ask_json(STYLE, parts, {"grow": "integer", "feather": "integer", "strength": "number", "steps": "integer",
                                "frames": "integer", "fast": "boolean", "res": "string", "shape": "string", "why": "string"}, effort="medium")
    why = r.pop("why", "")
    return dict(settings=_clamp(r), why=why)

def _clamp(s):
    rng = dict(grow=(0, 48), feather=(0, 24), strength=(.5, 1.5), steps=(0, 40), frames=(17, 161))
    out = {}
    for k, v in s.items():
        if k in rng and isinstance(v, (int, float)): out[k] = max(rng[k][0], min(rng[k][1], v))
        elif k == "res" and v in ("480p", "720p"): out[k] = v
        elif k == "shape" and v in ("outline", "box"): out[k] = v
        elif k in ("fast", "seed_change", "prompt") and v not in (None, ""): out[k] = v
    if out.get("steps") and out["steps"] < 4: out["steps"] = 0
    return out

def find(frame, text, image=None):
    """'Describe what to swap': points (0..1) on the object to replace or remove, and a prompt if the text names the new object
    (or, for a removal, what should be visible instead)."""
    w, h = Image.open(frame).size
    parts = [("image", frame, "Frame from the video"),
             f"The user says: “{text}”. Find the object they want to replace in this frame. Give 1 to 3 points that lie clearly "
             "inside that object (not on its edges), in pixel coordinates of the image as you see it. If they want it removed rather than "
             "replaced, set remove to true, write a short description of what should be visible there instead (the background), and "
             "add 1 point on the object's shadow if it casts a clearly visible one (a shadow left behind makes the model put something back). "
             "Otherwise, if they describe the new object, write its description; else return an empty prompt. Note says in a few words what you selected, or why nothing was found."]
    if image: parts.append(("image", image, "Reference image of the new object"))
    r = ask_json(STYLE, parts, {"points": [{"x": "number", "y": "number"}], "prompt": "string", "remove": "boolean", "note": "string",
                                "image_width": "integer", "image_height": "integer"}, effort="medium")
    # coordinates are in the downscaled image we sent; normalise with the size the model reports, else our own resize
    sw, sh = _img_size(frame)
    W, H = r.get("image_width") or sw, r.get("image_height") or sh
    if abs(W / H - sw / sh) > .05: W, H = sw, sh
    pts = [[max(0, min(1, p["x"] / W)), max(0, min(1, p["y"] / H))] for p in r.get("points", [])][:4]
    return dict(points=pts, prompt=r.get("prompt", "").strip(), note=r.get("note", ""), remove=bool(r.get("remove")))

def _img_size(path, edge=1024):
    im = Image.open(path); im.thumbnail((edge, edge)); return im.size

def _frames(video, n=3):
    """n frames spread over the clip, as PNG paths."""
    d = Path(tempfile.mkdtemp(prefix="vs_check_"))
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                               capture_output=True, text=True).stdout.strip() or 1)
    out = []
    for i in range(n):
        p = d / f"f{i}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{dur * (i + .5) / n:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale='min(1024,iw)':-2", str(p)], check=True)
        out.append(p)
    return out

def check(result, image=None, prompt="", before=None):
    parts = []
    if image: parts.append(("image", image, "Reference image of the new object"))
    if before:
        for i, f in enumerate(_frames(before)): parts.append(("image", f, f"Original video, frame {i + 1} of 3"))
    for i, f in enumerate(_frames(result)): parts.append(("image", f, f"Result video, frame {i + 1} of 3"))
    parts += [f"The description used: “{prompt}”.",
              "Judge the swap honestly: does the new object match the reference, look real in the scene (lighting, scale, shadows, "
              "perspective), stay consistent across frames, and is everything outside the object unchanged? Score 0-10. List the "
              "main problems (at most 4, short). In fixes, list only the settings worth changing for a retry (setting name and new value as text); leave it empty if none would help.",
              SETTINGS_HELP + "\n- prompt: a better description, if the description was the problem."]
    r = ask_json(STYLE, parts, {"score": "integer", "summary": "string", "issues": ["string"],
                                "fixes": [{"setting": "string", "value": "string"}]}, effort="medium")
    r["score"] = max(0, min(10, int(r.get("score", 0))))
    r["fixes"] = _fixes(r.get("fixes") or []) if r["score"] < 9 else {}
    return r

def _fixes(items):
    """[{setting, value}] as strings -> typed settings dict."""
    out = {}
    for it in items:
        k, v = str(it.get("setting", "")).strip().lower(), str(it.get("value", "")).strip()
        if k in ("fast", "seed_change"): out[k] = v.lower() in ("true", "yes", "1", "on")
        elif k in ("prompt", "res", "shape"): out[k] = v.lower() if k != "prompt" else v
        else:
            try: out[k] = float(v) if k == "strength" else int(float(v))
            except ValueError: pass
    return _clamp(out)

if __name__ == "__main__":
    # offline self-check of the pure helpers
    s = _schema({"a": "string", "b": [{"x": "number"}]})
    assert s["properties"]["b"]["items"]["required"] == ["x"]
    assert _parse('noise {"a": 1} tail') == {"a": 1}
    assert _clamp({"grow": 99, "steps": 2, "res": "8k", "fast": False}) == {"grow": 48, "steps": 0, "fast": False}
    assert _fixes([{"setting": "Grow", "value": "20"}, {"setting": "fast", "value": "false"}, {"setting": "x", "value": "?"}]) == {"grow": 20, "fast": False}
    print("ai OK ·", ", ".join(p["name"] for p in PROVIDERS))
