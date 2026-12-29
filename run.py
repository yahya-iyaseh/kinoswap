"""Object swap via ComfyUI (Wan2.1 VACE + SAM2). Starts the engine if it isn't running.
CLI: .venv/bin/python run.py VIDEO OBJECT_IMAGE "prompt" X,Y [X,Y ...] [--frames 33] [--start 0] [--quality]
X,Y = where the object is in the first frame, as fractions (0.5,0.5 = centre).
X,Y,0 = exclude click (keep that area).
Check a file for the AI-generated marking: .venv/bin/python run.py check FILE"""
import json, os, re, shutil, sys, time, urllib.request, argparse, pathlib, subprocess

HERE = pathlib.Path(__file__).resolve().parent  # repo: this code + object_swap_api.json
ROOT = pathlib.Path(os.environ.get("COMFYUI_DIR", HERE / "ComfyUI"))  # the ComfyUI engine (install.sh puts it here)
DATA = HERE / ".kinoswap"  # per-install state: signing key, first-run acceptance
LOG = HERE / "logs/comfyui.log"
PORT = int(os.environ.get("KINOSWAP_PORT", 8189))  # not 8188, so a ComfyUI you already run is never touched
API = f"http://127.0.0.1:{PORT}"
DEVICE = "mps" if sys.platform == "darwin" else "cuda"  # SAM2; ComfyUI picks its own device
FPS = 16  # Wan native frame rate; both loaders force it
RES = {"480p": 832 * 480, "720p": 1280 * 720}  # working-size pixel budget; aspect ratio is kept
SHARPEN = True  # see composite()
MAX_OUT = 1920  # results keep the original resolution up to this long side
SAM = {"base": "sam2.1_hiera_base_plus.safetensors", "large": "sam2.1_hiera_large.safetensors"}
# Speed modes per model size: distill LoRA (Apache-2.0) + settings it was tuned for. One pass per step (cfg 1).
FAST = {  # few-step distill LoRAs, best first (rCM 4 steps beat Self-Forcing 6 steps on speed at equal quality in dev/bench.py)
    "1.3B": [dict(lora="Wan_2_1_T2V_1_3B_480p_rCM_lora_average_rank_64_bf16.safetensors", steps=4, cfg=1.0, sampler="lcm", scheduler="simple"),
             dict(lora="Wan2_1_self_forcing_dmd_1_3B_lora_rank_32_fp16.safetensors", steps=6, cfg=1.0, sampler="lcm", scheduler="simple")],
    "14B": [dict(lora="lightx2v_T2V_14B_cfg_step_distill_v2_lora_rank32_bf16.safetensors", steps=6, cfg=1.0, sampler="lcm", scheduler="simple")]}
QUALITY = dict(steps=20, cfg=5.0, sampler="uni_pc", scheduler="simple")
WINDOW, OVERLAP = 81, 24  # clips longer than one window (5 s) are generated in overlapping windows that share the reference
T5 = ["umt5-xxl-encoder-Q5_K_M.gguf", "umt5-xxl-encoder-Q8_0.gguf"]  # first one installed is used
REMOVER = "Wan2_1-MiniMaxRemover_1_3B_fp16.safetensors"  # optional purpose-built remover (CC-BY-NC-4.0), run by WanVideoWrapper


def models():
    """VACE models on disk; the app's model picker lists whatever is installed."""
    found = [p.name for d in ("diffusion_models", "unet") for p in (ROOT / "models" / d).glob("*") if "vace" in p.name.lower()]
    return sorted(set(found), key=lambda n: ("14B" in n, n))


def size_class(model):
    return "14B" if model and "14B" in model else "1.3B"


def probe(video):
    """Display size (rotation applied), fps, duration, audio, and whether it needs converting (HDR or not 8-bit 4:2:0)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,avg_frame_rate,pix_fmt,color_transfer:stream_side_data=rotation"
                          ":format=duration", "-of", "json", str(video)], capture_output=True, text=True).stdout
    j = json.loads(out)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    w, h = v["width"], v["height"]
    if any(abs(int(d.get("rotation", 0))) == 90 for d in v.get("side_data_list", [])): w, h = h, w
    n, d = (v.get("avg_frame_rate") or "0/1").split("/")
    return dict(w=w, h=h, fps=float(n) / float(d) if float(d) else 0, duration=float(j["format"].get("duration", 0)),
                audio=any(s["codec_type"] == "audio" for s in j["streams"]),
                hdr=v.get("color_transfer") in ("smpte2084", "arib-std-b67"), plain=v.get("pix_fmt") in ("yuv420p", "yuvj420p"))


def work_size(w, h, res="480p"):
    """Model size: same aspect ratio as the video, ~RES pixels, multiples of 16."""
    k = (RES[res] / (w * h)) ** 0.5
    return max(16, round(w * k / 16) * 16), max(16, round(h * k / 16) * 16)


def out_size(w, h):
    """Result size: the original, capped at MAX_OUT on the long side, multiples of 8."""
    k = min(1, MAX_OUT / max(w, h))
    return round(w * k / 8) * 8, round(h * k / 8) * 8


def frame_at(video, out_png, t=0.0, res="480p"):
    """Frame at `t` seconds at the model's working size (exactly what SAM2 sees). Returns (w, h)."""
    p = probe(video)
    w, h = work_size(p["w"], p["h"], res)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(video), "-vf",
                    f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h}", "-frames:v", "1", str(out_png)], check=True)
    return w, h


def _prompts(points, w, h, start=0.0, box=None):
    """points: (x, y[, include[, t]]) in 0..1 of the frame, t = video time (s) of the frame it was tapped on → SAM 2
    prompts in pixels, one per frame of the clip. box: (x0, y0, x1, y1) in 0..1, added to the first prompt."""
    px = lambda x, y: [int(min(max(x, 0), 1) * (w - 1)), int(min(max(y, 0), 1) * (h - 1))]
    by = {}
    for p in points:
        f = max(0, round(((p[3] if len(p) > 3 and p[3] is not None else start) - start) * FPS))
        by.setdefault(f, {"frame": f, "pos": [], "neg": []})["pos" if (p[2] if len(p) > 2 else True) else "neg"].append(px(p[0], p[1]))
    out = [by[f] for f in sorted(by)] or [{"frame": 0, "pos": [], "neg": []}]
    if box: out[0]["box"] = px(box[0], box[1]) + px(box[2], box[3])
    return [q for q in out if q["pos"] or q.get("box")]


def _put(src, name):
    """Copy an input into ComfyUI/input under a fixed name; returns that name."""
    dst = ROOT / "input" / (name + pathlib.Path(src).suffix.lower())
    dst.parent.mkdir(parents=True, exist_ok=True)
    if pathlib.Path(src).resolve() != dst.resolve(): shutil.copy(src, dst)
    return dst.name


def object_aspect(im):
    """Width / height of the object in a picture on a plain white background (a cut-out or a product photo), else None."""
    g = im.convert("L"); W, H = g.size
    border = [g.getpixel((x, y)) for x in range(0, W, max(1, W // 40)) for y in (0, H - 1)] + \
             [g.getpixel((x, y)) for y in range(0, H, max(1, H // 40)) for x in (0, W - 1)]
    box = g.point(lambda v: 255 if v < 235 else 0).getbbox() if min(border) >= 235 else None
    return (box[2] - box[0]) / max(1, box[3] - box[1]) if box else None


def _reference(image, w, h, mirror=False):
    """The reference as the model needs it: padded with white to the clip's shape (the model centre-crops it to that
    shape, which cut the top and bottom off tall objects), optionally mirrored. Returns (path, aspect): aspect = width /
    height of the object when it sits on a plain white background (a cut-out or a product photo), else None."""
    from PIL import Image, ImageOps
    im = Image.open(image).convert("RGB")
    if mirror: im = ImageOps.mirror(im)
    aspect, (W, H) = object_aspect(im), im.size
    k = min(w / W, h / H)
    canvas = Image.new("RGB", (w, h), "white")
    canvas.paste(im.resize((max(1, round(W * k)), max(1, round(H * k))), Image.LANCZOS), ((w - round(W * k)) // 2, (h - round(H * k)) // 2))
    out = ROOT / "input" / "swap_obj.png"
    out.parent.mkdir(parents=True, exist_ok=True); canvas.save(out)
    return out, aspect


def build(video, image, prompt, points, frames=33, seed=42, start=0.0, grow=12, strength=1.0, res="480p", model=None,
          negative_prompt=None, fast=True, steps=None, cfg=None, sam="base", feather=6, cache=False, shape="outline", size=1.0,
          mirror=False):
    """Swap workflow. points: (x, y[, include]) in 0..1 of the frame. fast: distill LoRA if installed, else quality settings.
    shape: "outline" follows the old object's outline; "box" frees the new object's shape (always used to remove).
    size (box only): the new object's area relative to the old one; its shape follows the reference object. mirror: flip
    the reference left-right (when it faces the other way)."""
    p = probe(video)
    frames = min(int(frames), int((p["duration"] - start) * FPS + 1e-6) or int(frames))  # a clip a little short of the length asked
    frames = max(5, (frames - 1) // 4 * 4 + 1)  # Wan needs 4n+1 frames
    w, h = work_size(p["w"], p["h"], res)
    prompts = [q for q in _prompts(points, w, h, start) if q["frame"] < frames]
    if not prompts: raise ValueError("Tap at least once on the object to replace (on a frame inside the clip).")
    model = model or (models() or ["wan2.1_vace_1.3B_fp16.safetensors"])[0]
    wf = json.load(open(HERE / "object_swap_api.json"))
    vname = _put(video, "swap_in")
    skip = round(start * FPS)
    wf["1"]["inputs"].update(video=vname, custom_width=w, custom_height=h, frame_load_cap=frames, skip_first_frames=skip)
    aspect = None
    if image: ref, aspect = _reference(image, w, h, mirror); wf["2"]["inputs"]["image"] = ref.name
    else:  # remove: no reference; describe the background instead of an object
        del wf["2"]; wf["15"]["inputs"].pop("reference_image")
        grow = int(grow) + 20  # a removed object leaves edges and a contact shadow; any left behind gets rebuilt into a blob
        prompt = (prompt or "the empty background") + ", nothing in the way, clean empty scene, seamless, natural lighting"
        wf["13"]["inputs"]["text"] = "object, person, item, thing, " + (negative_prompt or wf["13"]["inputs"]["text"])
        negative_prompt = None
    del wf["3"]  # taps on any frame of the clip; tracked forward and backward from there
    wf["5"] = {"class_type": "KinoswapSegment", "inputs": {"sam2_model": ["4", 0], "image": ["1", 0], "prompts": json.dumps(prompts)}}
    wf["4"]["inputs"].update(device=DEVICE, model=SAM.get(sam, SAM["base"]))
    remover = not image and remover_installed()
    if shape == "box" or (not image and not remover):  # an outline-shaped hole makes VACE paint an object of that shape back in
        wf["29"] = {"class_type": "KinoswapMaskToBoxes", "inputs": {"mask": ["5", 0], "pad": 0, "smooth": 2,
                                                                   "aspect": float(aspect or 0), "scale": float(size)}}
        wf["6"]["inputs"]["mask"] = ["29", 0]; wf["23"]["inputs"]["mask"] = ["29", 0]
    wf["6"]["inputs"]["expand"] = int(grow)
    wf["23"]["inputs"].update(expand=int(grow) + 4, blur_radius=float(feather))
    wf["7"]["inputs"].update(width=w, height=h)
    wf["11"]["inputs"]["clip_name"] = next((t for t in T5 if (ROOT / "models/text_encoders" / t).exists()), T5[0])
    wf["12"]["inputs"]["text"] = prompt
    if negative_prompt: wf["13"]["inputs"]["text"] = negative_prompt
    wf["15"]["inputs"].update(width=w, height=h, length=frames, strength=float(strength))
    wf["9"] = ({"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": model}} if model.endswith(".gguf")
               else {"class_type": "UNETLoader", "inputs": {"unet_name": model, "weight_dtype": "default"}})
    mode = (fast and fast_mode(model)) or QUALITY
    src = ["9", 0]
    if mode is not QUALITY:
        wf["50"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": src, "lora_name": mode["lora"], "strength_model": 1.0}}
        src = ["50", 0]
    if frames > WINDOW:  # long clip: sliding context windows (built into ComfyUI, VACE-aware); reference latent kept in every window
        wf["52"] = {"class_type": "WanContextWindowsManual", "inputs": {
            "model": src, "context_length": WINDOW, "context_overlap": OVERLAP, "context_schedule": "standard_static", "context_stride": 1,
            "closed_loop": False, "fuse_method": "pyramid", "freenoise": True, "retain_first_frame": True, "split_conds_to_windows": False}}
        src = ["52", 0]
        cache = False  # EasyCache isn't window-aware
    if cache:  # EasyCache: skips steps whose output barely changes (quality-mode speedup)
        wf["51"] = {"class_type": "EasyCache", "inputs": {"model": src, "reuse_threshold": 0.2, "start_percent": 0.15, "end_percent": 0.95,
                                                          "verbose": False}}
        src = ["51", 0]
    wf["10"]["inputs"]["model"] = src
    wf["16"]["inputs"].update(seed=int(seed), steps=int(steps or mode["steps"]), cfg=float(cfg if cfg is not None else mode["cfg"]),
                              sampler_name=mode["sampler"], scheduler=mode["scheduler"])
    return use_remover(wf, w, h, frames, seed) if remover else wf


def remover_installed():
    return (ROOT / "models/diffusion_models" / REMOVER).exists()


def use_remover(wf, w, h, frames, seed):
    """Swap VACE for MiniMax-Remover: trained only to erase, so the gap becomes background instead of a new object.
    Inputs as in its paper: the clip with the hole filled mid-gray, and the mask as a black/white video. No prompt."""
    for k in ("9", "10", "11", "12", "13", "14", "15", "16", "17", "18", "50", "51", "52"): wf.pop(k, None)
    n = lambda cls, **i: {"class_type": cls, "inputs": i}
    tiles = dict(enable_vae_tiling=False, tile_x=272, tile_y=272, tile_stride_x=144, tile_stride_y=128)
    wf.update({
        "40": n("WanVideoVAELoader", model_name="wan_2.1_vae.safetensors", precision="bf16"),
        "41": n("WanVideoModelLoader", model=REMOVER, base_precision="fp16", quantization="disabled", load_device="main_device",
                attention_mode="sdpa"),
        "42": n("WanVideoEncode", vae=["40", 0], image=["8", 0], **tiles),
        "43": n("MaskToImage", mask=["6", 0]),
        "44": n("WanVideoEncode", vae=["40", 0], image=["43", 0], **tiles),
        "45": n("WanVideoMiniMaxRemoverEmbeds", width=w, height=h, num_frames=frames, latents=["42", 0], mask_latents=["44", 0]),
        "46": n("WanVideoSampler", model=["41", 0], image_embeds=["45", 0], steps=12, cfg=1.0, shift=3.0, seed=int(seed),
                force_offload=True, scheduler="unipc", riflex_freq_index=0, rope_function="comfy"),  # float32 RoPE: MPS has no float64
        "47": n("WanVideoDecode", vae=["40", 0], samples=["46", 0], **tiles),
    })
    if frames > WINDOW:  # long clip: the wrapper's own sliding windows
        wf["48"] = n("WanVideoContextOptions", context_schedule="static_standard", context_frames=WINDOW, context_stride=4,
                     context_overlap=OVERLAP, freenoise=True, verbose=False, fuse_method="pyramid")
        wf["46"]["inputs"]["context_options"] = ["48", 0]
    wf["19"]["inputs"]["images"] = ["47", 0]
    return wf


def composite(video, start, gen, mask, out):
    """Blend the generated frames into the original clip: original resolution (capped at MAX_OUT) and frame rate,
    every pixel outside the soft mask copied from the source, original sound. The object is motion-interpolated
    from 16 fps up to the source rate, so the background keeps its native smoothness."""
    p = probe(video)
    ow, oh = out_size(p["w"], p["h"])
    fps = min(round(p["fps"], 3) or FPS, 60)
    g = probe(gen)
    dur = f"{g['duration']:.4f}"  # what was actually generated (a clip near the end of the video can be shorter)
    k = ow / g["w"]  # upscale factor; the new pixels get a light sharpen so they match the crisp original around them
    sharp = f",unsharp=5:5:{min(1.0, 0.45 * (k - 1)):.2f}" if k > 1.3 and SHARPEN else ""
    up = lambda mode: f",minterpolate=fps={fps}:{mode}" if fps > FPS + 0.5 else ""
    graph = (f"[0:v]fps={fps},scale={ow}:{oh}:force_original_aspect_ratio=increase:flags=lanczos,crop={ow}:{oh},setsar=1,format=gbrp[b];"
             f"[1:v]scale={ow}:{oh}:flags=lanczos{sharp}{up('mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1')},setsar=1,format=gbrp[g];"
             f"[2:v]scale={ow}:{oh}:flags=bilinear{up('mi_mode=blend')},setsar=1,format=gbrp[m];"
             "[b][g][m]maskedmerge,format=yuv420p[v]")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.4f}", "-t", dur, "-i", str(video), "-i", str(gen), "-i", str(mask),
                        "-filter_complex", graph, "-map", "[v]", "-map", "0:a?", "-t", dur, "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)], capture_output=True, text=True)
    if r.returncode: raise RuntimeError("Couldn't build the final video: " + r.stderr.strip()[-300:])
    return out


def splice(video, start, result, out):
    """The whole original video with the edited segment put back in place: same size and frame rate as the result,
    the original sound throughout (the result's sound is that same stretch of it)."""
    p, r = probe(video), probe(result)
    end = start + r["duration"]
    norm = f"fps={r['fps']:.3f},scale={r['w']}:{r['h']}:force_original_aspect_ratio=increase:flags=lanczos,crop={r['w']}:{r['h']},setsar=1,format=yuv420p"
    parts, graph = [], [f"[1:v]{norm},setpts=PTS-STARTPTS[mid]"]
    if start > 0.05: graph.append(f"[0:v]trim=end={start:.4f},setpts=PTS-STARTPTS,{norm}[pre]"); parts.append("[pre]")
    parts.append("[mid]")
    if p["duration"] - end > 0.05: graph.append(f"[0:v]trim=start={end:.4f},setpts=PTS-STARTPTS,{norm}[post]"); parts.append("[post]")
    graph.append(f"{''.join(parts)}concat=n={len(parts)}:v=1:a=0[v]")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(result), "-filter_complex", ";".join(graph), "-map", "[v]",
           "-map", "0:a?", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "aac", "-b:a", "192k", "-shortest",
           "-movflags", "+faststart", str(out)]
    r2 = subprocess.run(cmd, capture_output=True, text=True)
    if r2.returncode: raise RuntimeError("Couldn't build the full video: " + r2.stderr.strip()[-300:])
    mark(out)
    return out


def finish(video, start, outputs):
    """Turn an engine run into the saved result: composite, mark as AI-generated, tidy temporary files."""
    d = ROOT / "output" / "swap"
    n = max([int(m.group(1)) for f in d.glob("result_*.mp4") if (m := re.match(r"result_(\d+)", f.name))] + [0]) + 1
    res = composite(video, start, outputs["gen"], outputs["mask"], d / f"result_{n:05d}.mp4")
    mark(res)
    for k in ("gen", "mask"):
        for f in (pathlib.Path(outputs[k]), pathlib.Path(outputs[k]).with_suffix(".png")): f.unlink(missing_ok=True)
    return {"result": str(res), "mask_check": outputs.get("mask_check")}


def fast_mode(model):
    """The best installed fast mode for this model, or None."""
    return next((m for m in FAST[size_class(model)] if lora_installed(m["lora"])), None)


def lora_installed(name):
    return (ROOT / "models" / "loras" / name).exists()


def _run_images(wf):
    gen = run(wf, poll=0.1)
    try:
        while True: next(gen)
    except StopIteration as done:
        return done.value["images"]


def _sam_mask(png, points, sam="base", box=None):
    """SAM 2 mask (PNG path, white = selected) for one image from 0..1 taps and/or a box."""
    from PIL import Image
    w, h = Image.open(png).size
    prompts = _prompts([p[:3] for p in points], w, h, box=box)
    if not prompts: raise ValueError("Tap on the object, or drag a box around it.")
    wf = {"1": {"class_type": "LoadImage", "inputs": {"image": _put(png, "swap_frame")}},
          "4": {"class_type": "DownloadAndLoadSAM2Model", "inputs": {"model": SAM.get(sam, SAM["base"]), "segmentor": "single_image",
                "device": DEVICE, "precision": "fp32"}},
          "5": {"class_type": "KinoswapSegment", "inputs": {"sam2_model": ["4", 0], "image": ["1", 0], "prompts": json.dumps(prompts[:1])}},
          "6": {"class_type": "MaskToImage", "inputs": {"mask": ["5", 0]}},
          "7": {"class_type": "PreviewImage", "inputs": {"images": ["6", 0]}}}
    return _run_images(wf)[0]


def _matte(png):
    """BiRefNet alpha matte (PNG path) of the main subject."""
    wf = {"1": {"class_type": "LoadImage", "inputs": {"image": _put(png, "swap_ref")}},
          "2": {"class_type": "KinoswapRemoveBackground", "inputs": {"image": ["1", 0]}},
          "3": {"class_type": "MaskToImage", "inputs": {"mask": ["2", 0]}},
          "4": {"class_type": "PreviewImage", "inputs": {"images": ["3", 0]}}}
    return _run_images(wf)[0]


def matte_installed():
    return (ROOT / "models/birefnet/model.safetensors").exists()


def _ancestors(wf, node):
    keep, todo = set(), [node]
    while todo:
        n = todo.pop()
        if n in keep: continue
        keep.add(n)
        todo += [v[0] for v in wf[n]["inputs"].values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)]
    return {k: wf[k] for k in keep}


def track_preview(video, frame_png, points, frames=33, start=0.0, res="480p", grow=12, sam="base"):
    """Run only the tracking part of the swap (SAM 2 over the whole segment): a video where gray marks what will be replaced.
    Takes seconds instead of minutes, so the selection can be checked before generating."""
    wf = _ancestors(build(video, frame_png, "preview", points, frames=frames, start=start, grow=grow, res=res, sam=sam), "20")
    gen = run(wf, poll=0.3)
    try:
        while True: next(gen)
    except StopIteration as done:
        return done.value["mask_check"]


def select_preview(png, points, sam="base"):
    """Instant 'tap to select' on a frame. Returns the mask PNG path."""
    return _sam_mask(png, points, sam)


def cutout(image, points, out_png, sam="base", pad=0.12, box=None):
    """Reference cleanup: keep only the object, on white, cropped around it (VACE likes clean references).
    No taps and no box: the main subject (BiRefNet if installed, else SAM 2 from the centre). Taps / box: SAM 2 picks the
    object, and BiRefNet's finer edges are used inside it when the two agree."""
    from PIL import Image, ImageChops, ImageFilter
    im = Image.open(image).convert("RGB")
    src = pathlib.Path(out_png).with_suffix(".src.png"); im.save(src)
    load = lambda f, size=im.size: Image.open(f).convert("L").resize(size)
    fine = None
    if matte_installed():  # BiRefNet on the whole image, or only inside the box (a box makes "the main subject" unambiguous)
        W, H = im.size
        x0, y0, x1, y1 = (int(box[0] * W), int(box[1] * H), int(box[2] * W) + 1, int(box[3] * H) + 1) if box else (0, 0, W, H)
        crop = pathlib.Path(out_png).with_suffix(".crop.png"); im.crop((x0, y0, x1, y1)).save(crop)
        fine = Image.new("L", im.size, 0); fine.paste(load(_matte(crop), (x1 - x0, y1 - y0)), (x0, y0))
    if points and not box and not any(len(q) < 3 or q[2] for q in points):  # only remove taps: trim the automatic result
        import numpy as np
        base = np.array(fine if fine is not None else load(_sam_mask(src, [[.5, .5, True]], sam))) > 127
        ys, xs = np.nonzero(base)
        if len(ys):  # a keep tap on the automatic object: its pixel nearest the centre of mass
            i = int(((ys - ys.mean()) ** 2 + (xs - xs.mean()) ** 2).argmin())
            points = [[xs[i] / im.width, ys[i] / im.height, True], *points]
    if points:  # taps: SAM 2 decides which object (and which parts); the matte only sharpens its edges where they agree
        m = load(_sam_mask(src, points, sam, box))
        if fine is not None:
            both = ImageChops.multiply(fine, m.filter(ImageFilter.MaxFilter(9)))
            hard = lambda x: sum(x.point(lambda v: 1 if v > 127 else 0).getdata())
            m = both if hard(both) > 0.6 * hard(m) else m.filter(ImageFilter.GaussianBlur(1))
        else: m = m.filter(ImageFilter.GaussianBlur(1))
    elif fine is not None: m = fine
    else: m = load(_sam_mask(src, [] if box else [[.5, .5, True]], sam, box)).filter(ImageFilter.GaussianBlur(1))
    box_ = m.point(lambda v: 255 if v > 127 else 0).getbbox()
    if not box_: raise ValueError("Nothing selected in the reference image. Tap on the object or drag a box around it.")
    out = Image.composite(im, Image.new("RGB", im.size, "white"), m)
    white = Image.new("L", im.size, 255)
    Image.merge("RGBA", (white, white, white, m)).save(pathlib.Path(out_png).with_suffix(".mask.png"))  # for the editor's overlay
    x0, y0, x1, y1 = box_
    p = int(max(x1 - x0, y1 - y0) * pad)
    side = max(x1 - x0, y1 - y0) + 2 * p
    canvas = Image.new("RGB", (side, side), "white")  # square, object centred
    canvas.paste(out.crop((x0, y0, x1, y1)), ((side - (x1 - x0)) // 2, (side - (y1 - y0)) // 2))
    canvas.save(out_png)
    return out_png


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
        name = lambda cn: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Kinoswap")])
        ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
        base = lambda subj, pub: (x509.CertificateBuilder().subject_name(subj).issuer_name(name("Kinoswap local CA")).public_key(pub)
                                  .serial_number(x509.random_serial_number()).not_valid_before(now).not_valid_after(now + ten))
        ca = (base(name("Kinoswap local CA"), ca_key.public_key()).add_extension(x509.BasicConstraints(True, 0), True)
              .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True).sign(ca_key, hashes.SHA256()))
        leaf = (base(name("Kinoswap"), key.public_key()).add_extension(x509.BasicConstraints(False, None), True)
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
    manifest = {"claim_generator_info": [{"name": "Kinoswap", "version": "1.0"}], "title": pathlib.Path(video).name,
                "assertions": [{"label": "c2pa.actions", "data": {"actions": [{"action": "c2pa.created",
                    "digitalSourceType": "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
                    "softwareAgent": {"name": "Kinoswap (Wan2.1 VACE + SAM 2)"}}]}}]}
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


def fast_mps_attention():
    """True when the engine's torch is one measured to have fast, memory-light attention on Apple Silicon (2.16+)."""
    # ponytail: threshold is the version tested; older torch may build the full attention matrix (GBs) - lower it once measured
    for d in (ROOT / ".venv/lib").glob("python3*/site-packages/torch-*.dist-info"):
        m = re.match(r"torch-(\d+)\.(\d+)", d.name)
        if m: return (int(m[1]), int(m[2])) >= (2, 16)
    return False


def start_comfy(wait=120):
    """Start the engine in the background (log in logs/). Returns the process, or None if already up."""
    if comfy_up(): return None
    LOG.parent.mkdir(parents=True, exist_ok=True)
    log = open(LOG, "w")
    proc = subprocess.Popen([str(ROOT / ".venv/bin/python"), "main.py", "--listen", "127.0.0.1", "--port", str(PORT)]
                            # ComfyUI's Mac default (sub-quadratic attention) was ~6x slower and needed ~6.5 GB more per call than
                            # PyTorch's own attention with torch 2.16 on Apple Silicon, same output (dev measurement, 832x480 clips)
                            + (["--use-pytorch-cross-attention"] if sys.platform == "darwin" and fast_mps_attention() else []), cwd=ROOT,
                            stdout=log, stderr=log, env={**os.environ, "PYTORCH_ENABLE_MPS_FALLBACK": "1"}, start_new_session=True)
    for _ in range(wait):
        if comfy_up() or proc.poll() is not None: break
        time.sleep(1)
    return proc


def signal_engine(sig):
    """Send a signal to the engine process: STOP freezes it mid-step (memory stays held), CONT carries on where it was."""
    pids = subprocess.run(["lsof", "-ti", f"tcp:{PORT}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
    if pids: subprocess.run(["kill", f"-{sig}", *pids])
    return pids


def stop_comfy():
    if signal_engine("CONT"): signal_engine("TERM")  # CONT first: a paused engine can't act on the kill
    for _ in range(20):
        if not comfy_up(): break
        time.sleep(0.5)


def status():
    """Live progress parsed from the engine log: {phase, step, steps, per_step, left} or {} when idle."""
    try: entries = json.load(urllib.request.urlopen(API + "/internal/logs/raw", timeout=3))["entries"]
    except Exception: return {}
    text = "".join(e["m"] for e in entries[-40:]).replace("\r", "\n")
    bars = re.findall(r"(propagate in video|Processing Images)?:?\s*\d+%\|[^|]*\|\s*(\d+)/(\d+) \[[\d:]+<([\d:?]+),\s*([\d.?]+)(s/it|it/s)", text)
    if not bars: return {}
    label, n, m, left, rate, unit = bars[-1]
    per = float(rate) if unit == "s/it" else 1 / float(rate) if rate not in ("?", "0") and float(rate) else 0
    secs = sum(int(x) * 60 ** i for i, x in enumerate(reversed(left.split(":")))) if "?" not in left else None
    return dict(phase="Tracking the object" if label else "Generating", step=int(n), steps=int(m), per_step=per, left=secs)


def progress():
    """One-line progress, e.g. 'Generating · step 2/6 · 30s/step · ~2:00 left'."""
    s = status()
    if not s: return ""
    left = f" · ~{s['left'] // 60}:{s['left'] % 60:02d} left" if s["left"] is not None else ""
    return f"{s['phase']} · step {s['step']}/{s['steps']} · {s['per_step']:.0f}s/step{left}"


def run(wf, poll=5):
    """Queue the workflow; yields elapsed seconds while running, then returns output paths {gen, mask, mask_check, images}."""
    req = urllib.request.Request(API + "/prompt", json.dumps({"prompt": wf}).encode(), {"Content-Type": "application/json"})
    try: pid = json.load(urllib.request.urlopen(req))["prompt_id"]
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        if "missing_node_type" in body or "does not exist" in body:  # a node pack (or the app's own nodes) isn't installed
            m = re.search(r'"class_type": "(\w+)"', body) or re.search(r"[Nn]ode '?(\w+)'? (?:not found|does not exist)", body)
            raise RuntimeError(f"The engine is missing a component{' (' + m.group(1) + ')' if m else ''}. "
                               "Run ./install.sh again, then press Restart engine in System.")
        raise RuntimeError(body)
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
                    f = g["filename"]
                    key = "mask_check" if "mask_check" in f else "mask" if "tmp_mask" in f else "gen" if "tmp_gen" in f else "result"
                    out[key] = str(ROOT / "output" / g["subfolder"] / f)
            return out
        yield time.time() - t0
        time.sleep(poll)


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"]:  # run.py check FILE...: is it marked as AI-generated?
        for f in sys.argv[2:]: print(("AI-generated (Kinoswap Content Credentials)" if is_marked(f) else "no Kinoswap marking"), "·", f)
        sys.exit()
    p = argparse.ArgumentParser(description="Swap an object in a video. Points are fractions of the frame: 0.5,0.5 = centre; add ,0 to exclude.")
    p.add_argument("video"); p.add_argument("image"); p.add_argument("prompt"); p.add_argument("points", nargs="+")
    p.add_argument("--frames", type=int, default=33); p.add_argument("--seed", type=int, default=42)
    p.add_argument("--start", type=float, default=0.0); p.add_argument("--res", default="480p", choices=list(RES))
    p.add_argument("--model"); p.add_argument("--quality", action="store_true", help="no speed LoRA: slower, 20 steps")
    p.add_argument("--steps", type=int); p.add_argument("--grow", type=int, default=12); p.add_argument("--cache", action="store_true")
    a = p.parse_args()
    pts = [(float(s.split(",")[0]), float(s.split(",")[1]), s.count(",") < 2 or s.split(",")[2] != "0") for s in a.points]
    start_comfy()
    t0 = time.time()
    gen = run(build(a.video, a.image, a.prompt, pts, a.frames, a.seed, a.start, a.grow, res=a.res, model=a.model,
                    fast=not a.quality, steps=a.steps, cache=a.cache))
    try:
        while True: print(f"\r{next(gen):.0f}s  {progress()}      ", end="", flush=True)
    except StopIteration as done:
        out = finish(a.video, a.start, done.value)
        print(f"\n{time.time() - t0:.0f}s total\n" + json.dumps(out, indent=1))
    except RuntimeError as e:
        sys.exit(f"\n{e}")
