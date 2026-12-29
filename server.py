"""Kinoswap backend: a small local HTTP server (stdlib only) for the UI in ui/. Bound to 127.0.0.1.
Run directly for browser mode: .venv/bin/python server.py  (desktop.py embeds it in a window)."""
import json, mimetypes, os, pathlib, re, shutil, subprocess, sys, threading, time, urllib.request, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import run as swap
import models as mm
import ai

UI = swap.HERE / "ui"
UP = swap.DATA / "uploads"   # user's videos/images (copied in on upload)
TMP = swap.DATA / "tmp"      # frames, masks, cutouts, thumbnails
OUT = swap.ROOT / "output" / "swap"
SPEED = swap.DATA / "speed.json"
for d in (UP, TMP): d.mkdir(parents=True, exist_ok=True)
for f in TMP.iterdir():  # throwaway previews from earlier sessions (before clips, cutouts and thumbnails are kept: results use them)
    if f.name.split("_")[0] in ("frame", "mask", "track", "strip") and time.time() - f.stat().st_mtime > 86400: f.unlink(missing_ok=True)
VERSION = "1.1"

job = {"state": "idle"}        # the one swap that can run at a time
downloads = {}                 # model key -> {done, total, error}
lock = threading.Lock()


# ---------- helpers ----------
def url(path):
    """Local file -> URL the UI can load (only files under our roots are served)."""
    return "/media?p=" + urllib.request.quote(str(path)) + f"&v={int(pathlib.Path(path).stat().st_mtime)}"


def allowed(path):
    p = pathlib.Path(path).resolve()
    return any(p.is_relative_to(r.resolve()) for r in (UP, TMP, OUT))


def mine(path):
    """A path from the UI that the AI assistant may read (never arbitrary files)."""
    if path and not allowed(path): raise RuntimeError("Not allowed")
    return path


def before_clip(video, start, result):
    """The original segment matching the result (size, frame rate, length), for the before/after compare."""
    dst = TMP / f"before_{uuid.uuid4().hex[:8]}.mp4"
    r = swap.probe(result)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{r['duration']:.3f}",
                    "-vf", f"scale={r['w']}:{r['h']}:force_original_aspect_ratio=increase,crop={r['w']}:{r['h']},fps={r['fps']:.3f}",
                    "-an", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", str(dst)], check=True)
    return dst


def strip(video, n):
    """n small thumbnails across the video for the timeline."""
    d = swap.probe(video)["duration"] or 1
    key = f"strip_{abs(hash((str(video), pathlib.Path(video).stat().st_mtime))) % 10**10}"
    out = []
    for i in range(n):
        t = TMP / f"{key}_{i}.jpg"
        if not t.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * (i + .5) / n:.2f}", "-i", str(video), "-vf", "scale=-2:88",
                            "-frames:v", "1", str(t)])
        if t.exists(): out.append(url(t))
    return out


def info(path):
    p = swap.probe(path)
    p["frames_max"] = int(p["duration"] * swap.FPS)
    return p


def latent(frames):
    return (int(frames) - 1) // 4 + 1


def speed_table():
    try: return json.loads(SPEED.read_text())
    except Exception: return {}


# Measured on an M5 / 24 GB at 832x480: seconds per step for 9 latent frames (33 video frames).
# seconds per step at 832x480, 2 s. "|pt" = the engine runs with PyTorch attention (Mac, torch 2.16+): 3-6x faster than without
BASE = {"1.3B|fast|pt": 13.0, "1.3B|quality|pt": 26.0, "14B|fast|pt": 190.0, "14B|quality|pt": 380.0,
        "1.3B|fast": 35.0, "1.3B|quality": 70.0, "14B|fast": 160.0, "14B|quality": 320.0, "remover": 10.0}
PT = sys.platform == "darwin" and swap.fast_mps_attention()


def speed_key(model, fast, remover=False):  # the remover runs its own attention, the same either way
    return "remover" if remover else f"{swap.size_class(model)}|{'fast' if fast else 'quality'}" + ("|pt" if PT else "")


def estimate(model, w, h, frames, fast, steps, remover=False):
    """Seconds for a run: steps × per-step time scaled from the last measurement (or BASE) by tokens^1.3, plus overhead."""
    key = speed_key(model, fast, remover)
    ref = speed_table().get(key) or {"per": BASE[key], "tokens": 832 * 480 * 9}
    per = ref["per"] * (w * h * min(latent(frames), latent(swap.WINDOW)) / ref["tokens"]) ** 1.3
    return int(steps * per * windows(frames) + 45 + frames * 1.2)  # overhead: tracking, loading, encoding, blending (measured)


def windows(frames):
    """Context windows the sampler runs per step (1 for clips up to swap.WINDOW frames)."""
    lat, win, ov = latent(frames), latent(swap.WINDOW), swap.OVERLAP // 4
    return 1 if lat <= win else -(-(lat - ov) // (win - ov))


def record_speed(model, fast, w, h, frames, per, remover=False):
    """Remember seconds per step for one window, so long and short clips calibrate each other."""
    if per <= 0: return
    t = speed_table(); t[speed_key(model, fast, remover)] = {
        "per": per / windows(frames), "tokens": w * h * min(latent(frames), latent(swap.WINDOW))}
    SPEED.write_text(json.dumps(t))


def memory():
    """Memory snapshot: total/free GB, swap used GB, biggest apps (macOS gives the details)."""
    total = mm.ram_gb()
    out = {"total": round(total, 1), "free_pct": None, "swap_gb": 0.0, "top": [], "vm": False}
    if sys.platform == "darwin":
        m = re.search(r"free percentage: (\d+)", subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout)
        s = re.search(r"used = ([\d.]+)M", subprocess.run(["sysctl", "vm.swapusage"], capture_output=True, text=True).stdout)
        top = subprocess.run(["top", "-l", "1", "-o", "mem", "-n", "6", "-stats", "command,mem"], capture_output=True, text=True).stdout
        apps = [l.rsplit(None, 1) for l in top.strip().splitlines()[-6:] if l.strip()]
        out.update(free_pct=int(m.group(1)) if m else None, swap_gb=round(float(s.group(1)) / 1024, 1) if s else 0,
                   top=[{"name": nice_name(a[0]), "mem": nice_mem(a[1])} for a in apps if len(a) == 2],
                   vm=any("Virtua" in a[0] for a in apps if a))
    else:
        mi = dict(l.split(":", 1) for l in open("/proc/meminfo").read().splitlines() if ":" in l)
        out["free_pct"] = int(100 * int(mi["MemAvailable"].split()[0]) / int(mi["MemTotal"].split()[0]))
    return out


def nice_name(n):
    n = n.strip()
    for k, v in (("python3", "Kinoswap engine"), ("com.apple.Virtua", "Virtual machine"), ("Microsoft Edge", "Microsoft Edge"),
                 ("Google Chrome", "Google Chrome"), ("WindowServer", "macOS display")):
        if n.startswith(k): return v
    return n


def nice_mem(m):
    """top's '8106M+' / '16G' -> '7.9 GB'."""
    x = re.match(r"([\d.]+)([KMG])", m)
    if not x: return m
    gb = float(x.group(1)) / {"K": 1 << 20, "M": 1024, "G": 1}[x.group(2)]
    return f"{gb:.1f} GB" if gb >= 1 else f"{gb * 1024:.0f} MB"


def model_list():
    rows = []
    for m in mm.CATALOG:
        d = downloads.get(m["key"], {})
        rows.append({k: m[k] for k in ("key", "title", "info", "required", "license", "mem_gb")} |
                    {"size": m["size"], "rec_gb": m.get("rec_gb"), "installed": mm.installed(m["key"]), "fit": mm.fit(m["key"]),
                     "commercial": "non-commercial" not in m["license"].lower(), "download": d})
    return rows


def results():
    files = sorted((f for f in OUT.glob("result_*.mp4") if not f.stem.endswith("_full")),  # full videos belong to their result
                   key=lambda p: p.stat().st_mtime, reverse=True) if OUT.exists() else []
    rows = []
    for f in files[:200]:
        thumb = TMP / f"thumb_{f.stem}.jpg"
        for ss in ("0.3", "0"):  # very short clips have no frame at 0.3 s
            if not thumb.exists():
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", ss, "-i", str(f), "-vf", "scale=480:-2", "-frames:v", "1", str(thumb)])
        meta = f.with_suffix(".json")
        m = json.loads(meta.read_text()) if meta.exists() else {}
        if "duration" not in m:  # older results: probe once, remember
            try: m["duration"] = swap.probe(f)["duration"]; meta.write_text(json.dumps(m))
            except Exception: pass
        ok = lambda k: m.get(k) and pathlib.Path(m[k]).exists()
        rows.append({"name": f.name, "url": url(f), "path": str(f), "thumb": url(thumb) if thumb.exists() else None,
                     "time": f.stat().st_mtime, "size": f.stat().st_size, "prompt": m.get("prompt") or ("Object removed" if m.get("task") == "remove" else None), "duration": m.get("duration"),
                     "mask_url": url(m["mask"]) if ok("mask") else None, "before": m["before"] if ok("before") else None,
                     "before_url": url(m["before"]) if ok("before") else None, "image": m["image"] if ok("image") else None, "full": can_splice(m),
                     # reopen as a project: the settings it was made with (older results: video, start, prompt, image only)
                     "args": (m.get("args") or {k: m.get(k) for k in ("video", "start", "prompt", "image")}) if ok("video") else None,
                     "video_url": url(m["video"]) if ok("video") else None, "image_url": url(m["image"]) if ok("image") else None})
    return rows


def can_splice(meta):
    """A result can be put back into its whole video when that video is still here and longer than the result."""
    v = meta.get("video")
    return bool(v and pathlib.Path(v).exists() and (meta.get("source_duration") or 0) > (meta.get("duration") or 0) + 0.3)


def full_video(result):
    meta = json.loads(pathlib.Path(result).with_suffix(".json").read_text())
    out = pathlib.Path(result).with_name(pathlib.Path(result).stem + "_full.mp4")
    if not out.exists():  # build under a temporary name so a failed or interrupted run never looks finished
        tmp = out.with_name(out.stem + ".part.mp4")
        try: swap.splice(meta["video"], meta["start"], result, tmp); tmp.replace(out)
        finally: tmp.unlink(missing_ok=True)
    return out


finder_ok = True  # until Finder refuses once; then skip it for this session (each refusal can take 20 s)


def trash(path):
    """Move to the system Trash (recoverable)."""
    global finder_ok
    if sys.platform == "darwin":
        try: ok = finder_ok and subprocess.run(["osascript", "-e", f'tell application "Finder" to delete POSIX file "{path}"'],
                                               capture_output=True, timeout=20).returncode == 0
        except subprocess.TimeoutExpired: ok = False  # a permission prompt nobody answered
        finder_ok = ok
        if not ok:  # no permission to script Finder: move it into the Trash folder ourselves (no "Put Back", still recoverable)
            src, bin_ = pathlib.Path(path), pathlib.Path.home() / ".Trash"
            dst = bin_ / src.name
            if dst.exists(): dst = bin_ / f"{src.stem} {time.strftime('%H.%M.%S')}{src.suffix}"
            shutil.move(str(src), dst)
    else:
        subprocess.run(["gio", "trash", str(path)], check=True)


# ---------- the swap job ----------
def run_job(a):
    global job
    try:
        p = swap.probe(a["video"])
        w, h = swap.work_size(p["w"], p["h"], a["res"])
        wf = swap.build(a["video"], a["image"], a["prompt"], a["points"], frames=a["frames"], seed=a["seed"], start=a["start"],
                        grow=a["grow"], strength=a["strength"], res=a["res"], model=a["model"], negative_prompt=a.get("negative") or None,
                        fast=a["fast"], steps=a.get("steps") or None, sam=a["sam"], feather=a["feather"], cache=a.get("cache", False),
                        shape="box" if a.get("shape") == "box" else "outline", size=float(a.get("size") or 1.0), mirror=bool(a.get("mirror")))
        rem = "46" in wf  # MiniMax-Remover graph
        fast = "50" in wf or rem
        steps = (wf.get("16") or wf["46"])["inputs"]["steps"]
        job.update(estimate=estimate(a["model"], w, h, a["frames"], fast, steps, rem), steps_total=steps)
        last_per = 0
        gen = swap.run(wf, poll=1)
        try:
            while True:
                job["elapsed"] = next(gen)
                st = swap.status()
                if job.get("cancel"): raise RuntimeError("Cancelled")
                if job.get("paused"): continue  # the engine is frozen: keep the last progress on screen
                if st.get("phase") == "Generating" and st.get("steps") != steps:  # some other bar (model load, VAE decode)
                    st = {"phase": "Generating", "step": steps, "steps": steps} if last_per else {}
                elif st.get("phase") == "Generating" and st.get("per_step"): last_per = st["per_step"]
                job["live"] = st
        except StopIteration as done:
            job["live"] = {"phase": "Finishing"}
            out = swap.finish(a["video"], a["start"], done.value)
        if not job.get("held"): record_speed(a["model"], fast, w, h, a["frames"], last_per, rem)  # a pause skews the step time
        try:
            before = before_clip(a["video"], a["start"], out["result"])
            job.update(before=str(before), before_url=url(before))
        except Exception: pass
        meta = {"prompt": a["prompt"], "duration": swap.probe(out["result"])["duration"], "mask": out.get("mask_check"),
                "before": job.get("before"), "image": a["image"], "task": "remove" if not a["image"] else "replace",
                "video": a["video"], "start": a["start"], "source_duration": p["duration"], "args": a}  # args: reopen as a project
        pathlib.Path(out["result"]).with_suffix(".json").write_text(json.dumps(meta))
        job.update(state="done", result=out.get("result"), result_url=url(out["result"]), full=can_splice(meta),
                   mask_url=url(out["mask_check"]) if out.get("mask_check") else None, marked=swap.is_marked(out["result"]))
    except Exception as e:
        msg = str(e)
        if "Cancelled" in msg or "Interrupted" in msg or "interrupt" in msg.lower(): job.update(state="idle", note="Cancelled")
        else: job.update(state="error", error=msg[:600])
    finally: job["paused"] = False


def start_job(a):
    global job
    with lock:
        if job.get("state") == "running": raise RuntimeError("A swap is already running.")
        if not swap.comfy_up(): raise RuntimeError("The AI engine isn't running. Open System and press Restart engine.")
        if mm.missing_required(): raise RuntimeError("Some required models are missing. Open Models and install the essentials.")
        job = {"state": "running", "started": time.time(), "elapsed": 0, "live": {}, "args": {k: a[k] for k in ("prompt", "frames", "res", "model")}}
    threading.Thread(target=run_job, args=(a,), daemon=True).start()


def pause_job(on):
    if job.get("state") != "running": raise RuntimeError("Nothing is generating.")
    swap.signal_engine("STOP" if on else "CONT")
    job.update(paused=on, held=job.get("held") or on)


def cancel_job():
    job["cancel"] = True
    if job.get("paused"): pause_job(False)
    for path, body in (("/interrupt", b"{}"), ("/queue", b'{"clear": true}')):
        try: urllib.request.urlopen(urllib.request.Request(swap.API + path, body, {"Content-Type": "application/json"}), timeout=5)
        except Exception: pass


def download_model(key):
    downloads[key] = {"done": 0, "total": mm.BY_KEY[key]["size"]}
    try:
        for done, total in mm.download(key): downloads[key].update(done=done, total=total)
        downloads.pop(key, None)
    except Exception as e:
        downloads[key] = {"error": str(e)[:300]}


def engine_post(path, body=b"{}"):
    urllib.request.urlopen(urllib.request.Request(swap.API + path, body, {"Content-Type": "application/json"}), timeout=10)


# ---------- HTTP ----------
class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def send(self, code, body=b"", ctype="application/json", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj).encode())

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def file(self, path):
        """Static/media file with HTTP Range support (needed for video seeking in WebKit)."""
        p = pathlib.Path(path)
        if not p.is_file(): return self.send(404, b"not found", "text/plain")
        size, ctype = p.stat().st_size, mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        rng = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        a, b = 0, size - 1
        if rng:
            a = int(rng.group(1)) if rng.group(1) else size - int(rng.group(2))
            b = int(rng.group(2)) if rng.group(1) and rng.group(2) else size - 1
            b = min(b, size - 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", ctype); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        if rng: self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        if self.command == "HEAD": return
        with open(p, "rb") as f:
            f.seek(a); left = b - a + 1
            while left > 0 and (chunk := f.read(min(1 << 20, left))):
                try: self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError): return
                left -= len(chunk)

    def local(self):
        """Refuse requests from other websites (CSRF) and other host names (DNS rebinding)."""
        host = (self.headers.get("Host") or "").split(":")[0]
        origin = self.headers.get("Origin")
        if host not in ("127.0.0.1", "localhost"): return False
        if origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost"): return False
        return True

    def do_HEAD(self): self.do_GET()

    def do_GET(self):
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self.local(): return self.send(403, b"forbidden", "text/plain")
        try:
            if u.path in ("/", "/index.html"): return self.file(UI / "index.html")
            if u.path.startswith("/ui/"):
                p = (UI / u.path[4:]).resolve()
                return self.file(p) if p.is_relative_to(UI.resolve()) else self.send(403)
            if u.path == "/media":
                return self.file(q["p"]) if allowed(q.get("p", "")) else self.send(403, b"forbidden", "text/plain")
            if u.path == "/api/state":
                return self.json({"version": VERSION, "engine": bool(job.get("paused")) or swap.comfy_up(), "accepted": (swap.DATA / "accepted").exists(),
                                  "missing": mm.missing_required(), "models": swap.models(), "ram": round(mm.ram_gb()),
                                  "fit": {"1.3B": mm.fit("vace13"), "14B": mm.fit("vace14")},
                                  "disk_free": round(mm.disk_free_gb()), "fast": {k: bool(swap.fast_mode(k)) for k in swap.FAST},
                                  "sam_large": mm.installed("sam2l"), "matte": swap.matte_installed(), "remover": swap.remover_installed(), "platform": sys.platform, "ai": ai.state(),
                                  "negative": json.load(open(swap.HERE / "object_swap_api.json"))["13"]["inputs"]["text"]})
            if u.path == "/api/job":
                j = {k: v for k, v in job.items() if k not in ("cancel",)}
                return self.json(j)
            if u.path == "/api/models": return self.json({"models": model_list(), "ram": round(mm.ram_gb()), "disk_free": round(mm.disk_free_gb()),
                                                          "dir": str(swap.ROOT / "models")})
            if u.path == "/api/library": return self.json({"items": results(), "dir": str(OUT)})
            if u.path == "/api/system": return self.json({"engine": bool(job.get("paused")) or swap.comfy_up(), "memory": memory(), "log": str(swap.LOG)})
            return self.send(404, b"not found", "text/plain")
        except Exception as e:
            return self.json({"error": str(e)[:500]}, 500)

    def do_PUT(self):
        """Upload: PUT /api/upload?name=clip.mov with the file as the body."""
        u = urlparse(self.path); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path != "/api/upload": return self.send(404)
        if not self.local(): return self.send(403, b"forbidden", "text/plain")
        ext = pathlib.Path(q.get("name", "file")).suffix.lower()[:6] or ".bin"
        dest = UP / f"{uuid.uuid4().hex[:12]}{ext}"
        n = int(self.headers.get("Content-Length") or 0)
        with open(dest, "wb") as f:
            while n > 0 and (chunk := self.rfile.read(min(1 << 20, n))):
                f.write(chunk); n -= len(chunk)
        try:
            if ext in (".png", ".jpg", ".jpeg", ".webp", ".heic", ".bmp", ".tif", ".tiff", ".gif"):
                from PIL import Image
                if ext not in (".png", ".jpg", ".jpeg"):  # normalise for the engine
                    png = dest.with_suffix(".png"); Image.open(dest).convert("RGB").save(png); dest = png
                w, h = Image.open(dest).size
                return self.json({"path": str(dest), "url": url(dest), "w": w, "h": h, "kind": "image"})
            meta = info(dest)
            if not meta["w"]: raise ValueError("Not a video")
            play = dest
            if ext not in (".mp4", ".m4v", ".mov") or meta["hdr"] or not meta["plain"]:
                # One standard copy that everything uses (window, tracking, model, final blend): other formats become
                # playable, and HDR (e.g. iPhone HLG) is tone-mapped to SDR, which would otherwise come out washed out.
                play = dest.with_name(dest.stem + "_sdr.mp4")
                m = swap.MAX_OUT  # results never exceed this, so neither does the working copy
                fit = f"scale=w='if(gte(iw,ih),min(iw,{m}),-2)':h='if(gte(iw,ih),-2,min(ih,{m}))':flags=lanczos"
                tone = ":out_transfer=bt709:out_primaries=bt709:out_color_matrix=bt709:out_range=tv" if meta["hdr"] else ""
                enc = lambda vf: subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(dest), "-vf", vf + ",format=yuv420p", "-c:v", "libx264",
                                                 "-preset", "fast", "-crf", "14", "-color_primaries", "bt709", "-color_trc", "bt709",
                                                 "-colorspace", "bt709", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(play)])
                # tone mapping needs FFmpeg 8+; older builds still get a playable (if flatter) copy
                if enc(fit + tone).returncode and (not tone or enc(fit).returncode): raise RuntimeError("ffmpeg couldn't convert it")
                dest.unlink(missing_ok=True); meta = info(play)
            return self.json({"path": str(play), "url": url(play), "kind": "video", **meta})
        except Exception as e:
            dest.unlink(missing_ok=True); dest.with_name(dest.stem + "_sdr.mp4").unlink(missing_ok=True)
            return self.json({"error": f"Couldn't read that file: {str(e)[:200]}"}, 400)

    def do_POST(self):
        u = urlparse(self.path)
        if not self.local() or "application/json" not in (self.headers.get("Content-Type") or ""):
            return self.send(403, b"forbidden", "text/plain")
        try:
            a = self.body()
            if u.path == "/api/accept":
                swap.DATA.mkdir(exist_ok=True); (swap.DATA / "accepted").touch(); return self.json({"ok": True})
            if u.path == "/api/frame":
                png = TMP / f"frame_{uuid.uuid4().hex[:8]}.png"
                w, h = swap.frame_at(a["video"], png, float(a.get("t", 0)), a.get("res", "480p"))
                return self.json({"path": str(png), "url": url(png), "w": w, "h": h})
            if u.path == "/api/select":
                if not swap.comfy_up(): raise RuntimeError("The AI engine isn't running yet.")
                if job.get("state") == "running": raise RuntimeError("Wait for the current swap to finish (or cancel it) to change the selection.")
                m = swap.select_preview(a["frame"], a["points"], a.get("sam", "base"))
                keep = TMP / f"mask_{uuid.uuid4().hex[:8]}.png"; shutil.copy(m, keep)
                return self.json({"url": url(keep)})
            if u.path == "/api/track":
                if not swap.comfy_up(): raise RuntimeError("The AI engine isn't running yet.")
                if job.get("state") == "running": raise RuntimeError("Wait for the current swap to finish to preview tracking.")
                m = swap.track_preview(a["video"], a["frame"], a["points"], a["frames"], a["start"], a.get("res", "480p"),
                                       a.get("grow", 12), a.get("sam", "base"))
                keep = TMP / f"track_{uuid.uuid4().hex[:8]}.mp4"; shutil.move(m, keep)
                return self.json({"url": url(keep)})
            if u.path == "/api/cutout":
                if job.get("state") == "running": raise RuntimeError("Wait for the current swap to finish to edit the reference.")
                out = TMP / f"cutout_{uuid.uuid4().hex[:8]}.png"
                swap.cutout(a["image"], a.get("points") or [], out, a.get("sam", "base"), box=a.get("box"))
                from PIL import Image
                return self.json({"path": str(out), "url": url(out), "mask_url": url(out.with_suffix(".mask.png")),
                                  "aspect": swap.object_aspect(Image.open(out))})
            if u.path == "/api/estimate":
                p = swap.probe(a["video"]); w, h = swap.work_size(p["w"], p["h"], a["res"])
                fm = a["fast"] and swap.fast_mode(a["model"]); fast = bool(fm)
                steps = a.get("steps") or (fm["steps"] if fm else swap.QUALITY["steps"])
                rem = bool(a.get("remove") and swap.remover_installed())
                if rem: fast, steps = True, 12
                return self.json({"seconds": estimate(a["model"], w, h, a["frames"], fast, steps, rem), "w": w, "h": h,
                                  "out": swap.out_size(p["w"], p["h"]), "fast": fast, "steps": steps,
                                  "remover": rem})
            if u.path == "/api/strip": return self.json({"urls": strip(mine(a["video"]), min(int(a.get("n", 12)), 30))})
            if u.path == "/api/probe": return self.json(info(mine(a["path"])))
            if u.path == "/api/ai/config":
                st, reply = ai.configure(a.get("provider"), a.get("model"), a.get("key"), a.get("url"))
                return self.json({"ai": st, "reply": reply})
            if u.path == "/api/ai/models": return self.json({"models": ai.list_models(a["provider"], a.get("url"))})
            if u.path == "/api/ai/write": return self.json(ai.write_prompt(mine(a["image"]), mine(a.get("frame")), a.get("hint", "")))
            if u.path == "/api/ai/improve": return self.json(ai.improve_prompt(a["prompt"], mine(a.get("image")), mine(a.get("frame"))))
            if u.path == "/api/ai/suggest": return self.json(ai.suggest(mine(a["frame"]), a.get("points", []), a.get("prompt", ""), float(a.get("duration", 0))))
            if u.path == "/api/ai/ask": return self.json(ai.find(mine(a["frame"]), a["text"], mine(a.get("image"))))
            if u.path == "/api/ai/check": return self.json(ai.check(mine(a["result"]), mine(a.get("image")), a.get("prompt", ""), mine(a.get("before"))))
            if u.path == "/api/run": start_job(a); return self.json({"ok": True})
            if u.path == "/api/cancel": cancel_job(); return self.json({"ok": True})
            if u.path == "/api/pause": pause_job(bool(a.get("on"))); return self.json({"ok": True})
            if u.path == "/api/reset": job.clear(); job["state"] = "idle"; return self.json({"ok": True})
            if u.path == "/api/full":
                f = full_video(mine(a["path"])); return self.json({"path": str(f), "url": url(f)})
            if u.path == "/api/reveal":
                p = a["path"]
                if not allowed(p): raise RuntimeError("Not allowed")
                subprocess.run(["open", "-R", p] if sys.platform == "darwin" else ["xdg-open", str(pathlib.Path(p).parent)])
                return self.json({"ok": True})
            if u.path == "/api/open_folder":
                folder = {"results": OUT, "models": swap.ROOT / "models", "logs": swap.LOG.parent}[a["which"]]
                folder.mkdir(parents=True, exist_ok=True)
                subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
                return self.json({"ok": True})
            if u.path == "/api/library/delete":
                p = OUT / pathlib.Path(a["name"]).name
                trash(p)
                if (full := p.with_name(p.stem + "_full.mp4")).exists(): trash(full)
                p.with_suffix(".json").unlink(missing_ok=True)
                return self.json({"ok": True})
            if u.path == "/api/models/download":
                keys = [m["key"] for m in mm.CATALOG if m["required"] and not mm.installed(m["key"])] if a.get("key") == "required" else [a["key"]]
                def worker():
                    for k in keys:
                        if not mm.installed(k): download_model(k)
                threading.Thread(target=worker, daemon=True).start()
                for k in keys: downloads.setdefault(k, {"done": 0, "total": mm.BY_KEY[k]["size"], "queued": True})
                return self.json({"ok": True})
            if u.path == "/api/models/delete": mm.delete(a["key"]); return self.json({"ok": True})
            if u.path == "/api/engine/free": engine_post("/free", b'{"unload_models": true, "free_memory": true}'); return self.json({"ok": True})
            if u.path == "/api/engine/restart":
                swap.stop_comfy(); swap.start_comfy(); return self.json({"ok": swap.comfy_up()})
            return self.send(404)
        except Exception as e:
            return self.json({"error": str(e)[:600]}, 400)


def serve(port=0):
    """Start the server in a background thread; returns the port."""
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


if __name__ == "__main__":  # browser mode
    port = serve(int(os.environ.get("KINOSWAP_UI_PORT", 7860)))
    print(f"Kinoswap: http://127.0.0.1:{port}  (starting the AI engine…)")
    webbrowser.open(f"http://127.0.0.1:{port}")
    swap.start_comfy()
    print("Engine ready. Ctrl+C to quit.")
    try:
        while True: time.sleep(3600)
    except KeyboardInterrupt:
        swap.stop_comfy()
