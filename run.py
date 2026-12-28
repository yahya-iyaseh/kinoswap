"""Object swap via ComfyUI (Wan2.1 VACE + SAM2). Starts the engine if it isn't running.
CLI: .venv/bin/python run.py VIDEO OBJECT_IMAGE "prompt" X,Y [X,Y ...] [--frames 49] [--start 0]
X,Y = pixel on the object in the first frame, in output-size coords (832x480 landscape / 480x832 portrait).
X,Y,0 = exclude click (keep that area).
Check a file for the AI-generated marking: .venv/bin/python run.py check FILE"""
import json, os, re, shutil, sys, time, urllib.request, argparse, pathlib, subprocess

HERE = pathlib.Path(__file__).resolve().parent  # repo: this code + object_swap_api.json
ROOT = pathlib.Path(os.environ.get("COMFYUI_DIR", HERE / "ComfyUI"))  # the ComfyUI engine (install.sh puts it here)
DATA = HERE / ".videoswap"  # per-install state: signing key, first-run acceptance
LOG = HERE / "logs/comfyui.log"
PORT = int(os.environ.get("VIDEOSWAP_PORT", 8189))  # not 8188, so a ComfyUI you already run is never touched
API = f"http://127.0.0.1:{PORT}"
DEVICE = "mps" if sys.platform == "darwin" else "cuda"  # SAM2; ComfyUI picks its own device
FPS = 16  # Wan native frame rate; node 1 force_rate
FAST_LORA = "Wan21_CausVid_14B_T2V_lora_rank32_v2.safetensors"  # models/loras, 14B only


RES = {"480p": (832, 480), "720p": (1280, 720)}  # (long side, short side)


def models():
    """VACE models on disk; the app's model picker lists whatever is installed."""
    found = [p.name for d in ("diffusion_models", "unet") for p in (ROOT / "models" / d).glob("*") if "vace" in p.name.lower()]
    return sorted(set(found), key=lambda n: ("14B" in n, n))


def size_for(video, res="480p"):
    """Portrait videos get the portrait size of the chosen resolution."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:stream_side_data=rotation",
                          "-of", "json", str(video)], capture_output=True, text=True).stdout
    s = json.loads(out)["streams"][0]
    w, h = s["width"], s["height"]
    if any(abs(int(d.get("rotation", 0))) == 90 for d in s.get("side_data_list", [])): w, h = h, w
    long, short = RES[res]
    return (short, long) if h > w else (long, short)


def first_frame(video, out_png, start=0.0, res="480p"):
    """Frame at `start` seconds, cropped/scaled exactly like the workflow does, so clicks line up."""
    w, h = size_for(video, res)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(start), "-i", str(video), "-vf",
                    f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}", "-frames:v", "1", str(out_png)], check=True)
    return w, h


def build(video, image, prompt, points, frames=49, steps=20, seed=42, start=0.0, grow=12,
          cfg=6.0, strength=1.0, res="480p", model=None, negative_prompt=None, fast=False):
    """points: (x, y) or (x, y, include: bool). Exclude points keep that area out of the mask."""
    frames = (frames - 1) // 4 * 4 + 1  # Wan needs 4n+1 frames
    w, h = size_for(video, res)
    pts = [(p[0], p[1], p[2] if len(p) > 2 else True) for p in points]
    pos = [{"x": int(x), "y": int(y)} for x, y, inc in pts if inc]
    neg = [{"x": int(x), "y": int(y)} for x, y, inc in pts if not inc]
    if not pos: raise ValueError("Need at least one include click on the object.")
    wf = json.load(open(HERE / "object_swap_api.json"))
    vname, iname = "swap_in" + pathlib.Path(video).suffix, "swap_obj" + pathlib.Path(image).suffix
    for src, name in ((video, vname), (image, iname)):
        if pathlib.Path(src).resolve() != (ROOT / "input" / name).resolve(): shutil.copy(src, ROOT / "input" / name)
    wf["1"]["inputs"].update(video=vname, custom_width=w, custom_height=h, frame_load_cap=frames, skip_first_frames=round(start * FPS))
    wf["2"]["inputs"]["image"] = iname
    wf["3"]["inputs"].update(coordinates=json.dumps(pos), neg_coordinates=json.dumps(neg), width=w, height=h)
    if neg: wf["5"]["inputs"]["coordinates_negative"] = ["3", 1]  # only when present: SAM2 node crashes on an empty list
    wf["4"]["inputs"]["device"] = DEVICE
    wf["6"]["inputs"]["expand"] = grow
    wf["7"]["inputs"].update(width=w, height=h)
    wf["12"]["inputs"]["text"] = prompt
    if negative_prompt: wf["13"]["inputs"]["text"] = negative_prompt
    wf["15"]["inputs"].update(width=w, height=h, length=frames, strength=strength)
    wf["16"]["inputs"].update(steps=steps, seed=seed, cfg=cfg)
    if model:
        wf["9"] = ({"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": model}} if model.endswith(".gguf")
                   else {"class_type": "UNETLoader", "inputs": {"unet_name": model, "weight_dtype": "default"}})
    if fast and model and "14B" in model:  # CausVid distill LoRA: few steps, cfg 1 (one pass per step instead of two)
        wf["50"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["9", 0], "lora_name": FAST_LORA, "strength_model": 1.0}}
        wf["10"]["inputs"]["model"] = ["50", 0]
        wf["16"]["inputs"]["cfg"] = 1.0
    return wf


def select_preview(png, points):
    """Instant 'tap to select': SAM2 mask for one frame from the clicks. Returns the mask PNG path."""
    pos = [{"x": int(x), "y": int(y)} for x, y, inc in points if inc]
    neg = [{"x": int(x), "y": int(y)} for x, y, inc in points if not inc]
    shutil.copy(png, ROOT / "input" / "swap_frame.png")
    w, h = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(png)],
                          capture_output=True, text=True).stdout.strip().split(",")
    wf = {"1": {"class_type": "LoadImage", "inputs": {"image": "swap_frame.png"}},
          "3": {"class_type": "PointsEditor", "inputs": {"points_store": "{}", "coordinates": json.dumps(pos), "neg_coordinates": json.dumps(neg),
                "bbox_store": "{}", "bboxes": "[]", "bbox_format": "xyxy", "width": int(w), "height": int(h), "normalize": False}},
          "4": {"class_type": "DownloadAndLoadSAM2Model", "inputs": {"model": "sam2.1_hiera_base_plus.safetensors", "segmentor": "single_image",
                "device": DEVICE, "precision": "fp32"}},
          "5": {"class_type": "Sam2Segmentation", "inputs": {"sam2_model": ["4", 0], "image": ["1", 0], "keep_model_loaded": True,
                "coordinates_positive": ["3", 0]}},
          "6": {"class_type": "MaskToImage", "inputs": {"mask": ["5", 0]}},
          "7": {"class_type": "PreviewImage", "inputs": {"images": ["6", 0]}}}
    if neg: wf["5"]["inputs"]["coordinates_negative"] = ["3", 1]
    gen = run(wf, poll=0.2)
    try:
        while True: next(gen)
    except StopIteration as done:
        return done.value["images"][0]


def _signer():
    """Per-install ES256 key + local CA, made on first use. Validators show it as 'untrusted' (no public CA), but the
    AI-generated claim stays machine-readable and tamper-evident."""
    import c2pa, datetime
    from cryptography import x509
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    chain_f, key_f = DATA / "c2pa_chain.pem", DATA / "c2pa_key.pem"
    if not key_f.exists():
        now, ten = datetime.datetime.now(datetime.timezone.utc), datetime.timedelta(days=3650)
        name = lambda cn: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Video Swap")])
        ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        base = lambda subj, pub: (x509.CertificateBuilder().subject_name(subj).issuer_name(name("Video Swap local CA")).public_key(pub)
                                  .serial_number(x509.random_serial_number()).not_valid_before(now).not_valid_after(now + ten))
        ca = (base(name("Video Swap local CA"), ca_key.public_key()).add_extension(x509.BasicConstraints(True, 0), True)
              .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True).sign(ca_key, hashes.SHA256()))
        leaf = (base(name("Video Swap"), key.public_key()).add_extension(x509.BasicConstraints(False, None), True)
                .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), True)
                .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False).sign(ca_key, hashes.SHA256()))
        DATA.mkdir(exist_ok=True)
        chain_f.write_bytes(b"".join(c.public_bytes(serialization.Encoding.PEM) for c in (leaf, ca)))
        key_f.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        key_f.chmod(0o600)
    return c2pa.Signer.from_info(c2pa.C2paSignerInfo(c2pa.C2paSigningAlg.ES256, chain_f.read_bytes(), key_f.read_bytes(), None))


def mark(video):
    """Label the result as AI-generated with C2PA Content Credentials (EU AI Act Art. 50 machine-readable marking).
    ponytail: metadata only, re-encoding strips it; an invisible watermark (e.g. Meta Video Seal) is the upgrade."""
    import c2pa
    manifest = {"claim_generator_info": [{"name": "Video Swap", "version": "1.0"}], "title": pathlib.Path(video).name,
                "assertions": [{"label": "c2pa.actions", "data": {"actions": [{"action": "c2pa.created",
                    "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
                    "softwareAgent": {"name": "Video Swap (Wan2.1 VACE + SAM 2)"}}]}}]}
    tmp = pathlib.Path(video).with_suffix(".signing.mp4")
    with c2pa.Builder(manifest) as b, open(video, "rb") as src, open(tmp, "w+b") as dst:
        b.sign(_signer(), "video/mp4", src, dst)
    tmp.replace(video)


def is_marked(video):
    """True if the file carries our AI-generated Content Credentials."""
    import c2pa
    try:
        with c2pa.Reader(str(video)) as r: return "trainedAlgorithmicMedia" in r.json()
    except Exception: return False


def comfy_up():
    try: return bool(urllib.request.urlopen(API + "/system_stats", timeout=2))
    except Exception: return False


def start_comfy(wait=120):
    """Start the engine in the background (log in logs/). Returns the process, or None if already up."""
    if comfy_up(): return None
    LOG.parent.mkdir(parents=True, exist_ok=True)
    log = open(LOG, "w")
    proc = subprocess.Popen([str(ROOT / ".venv/bin/python"), "main.py", "--listen", "127.0.0.1", "--port", str(PORT)], cwd=ROOT,
                            stdout=log, stderr=log, env={**os.environ, "PYTORCH_ENABLE_MPS_FALLBACK": "1"}, start_new_session=True)
    for _ in range(wait):
        if comfy_up() or proc.poll() is not None: break
        time.sleep(1)
    return proc


def stop_comfy():
    pids = subprocess.run(["lsof", "-ti", f"tcp:{PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    if pids: subprocess.run(["kill", *pids])
    for _ in range(20):
        if not comfy_up(): break
        time.sleep(0.5)


def progress():
    """Latest progress bar from ComfyUI's log, e.g. 'Generating · step 2/6 · 298s/step · ~20 min left'."""
    try: entries = json.load(urllib.request.urlopen(API + "/internal/logs/raw", timeout=3))["entries"]
    except Exception: return ""
    text = "".join(e["m"] for e in entries[-40:]).replace("\r", "\n")
    bars = re.findall(r"(propagate in video|Processing Images)?:?\s*\d+%\|[^|]*\|\s*(\d+)/(\d+) \[[\d:]+<([\d:?]+),\s*([\d.?]+)(s/it|it/s)", text)
    if not bars: return ""
    label, n, m, left, rate, unit = bars[-1]
    per = float(rate) if unit == "s/it" else 1 / float(rate) if rate not in ("?", "0") else 0
    phase = "Tracking the object" if label else "Generating"
    return f"{phase} · step {n}/{m} · {per:.0f}s/step · ~{left} left"


def run(wf, poll=5):
    """Queue the workflow; yields elapsed seconds while running, then returns {result, mask_check} paths."""
    req = urllib.request.Request(API + "/prompt", json.dumps({"prompt": wf}).encode(), {"Content-Type": "application/json"})
    try: pid = json.load(urllib.request.urlopen(req))["prompt_id"]
    except urllib.error.HTTPError as e: raise RuntimeError(e.read().decode())
    t0 = time.time()
    while True:
        h = json.load(urllib.request.urlopen(f"{API}/history/{pid}")).get(pid)
        if h and h["status"].get("completed") is not None:
            if h["status"]["status_str"] != "success":
                err = [m[1] for m in h["status"]["messages"] if m[0] == "execution_error"]
                raise RuntimeError(err[0].get("exception_message", "failed") if err else "ComfyUI run failed")
            out = {"images": [str(ROOT / i["type"] / i["subfolder"] / i["filename"]) for o in h["outputs"].values() for i in o.get("images", [])]}
            for o in h["outputs"].values():
                for g in o.get("gifs", []):
                    out["mask_check" if "mask_check" in g["filename"] else "result"] = str(ROOT / "output" / g["subfolder"] / g["filename"])
            if "result" in out: mark(out["result"])
            return out
        yield time.time() - t0
        time.sleep(poll)


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"]:  # run.py check FILE...: is it marked as AI-generated?
        for f in sys.argv[2:]: print(("AI-generated (Video Swap Content Credentials)" if is_marked(f) else "no Video Swap marking"), "·", f)
        sys.exit()
    p = argparse.ArgumentParser(); p.add_argument("video"); p.add_argument("image"); p.add_argument("prompt"); p.add_argument("points", nargs="+")
    p.add_argument("--frames", type=int, default=49); p.add_argument("--steps", type=int, default=20)
    p.add_argument("--seed", type=int, default=42); p.add_argument("--start", type=float, default=0.0)
    a = p.parse_args()
    start_comfy()
    gen = run(build(a.video, a.image, a.prompt, [(*map(int, s.split(",")[:2]), s.count(",") < 2 or s.split(",")[2] != "0") for s in a.points], a.frames, a.steps, a.seed, a.start))
    try:
        while True: print(f"\r{next(gen):.0f}s  {progress()}      ", end="", flush=True)
    except StopIteration as done:
        print("\n" + json.dumps(done.value, indent=1))
    except RuntimeError as e:
        sys.exit(f"\n{e}")
