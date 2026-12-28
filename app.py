"""Point-and-click UI for the object swap. Desktop window: ./videoswap · in your browser: ./videoswap --browser"""
import sys, tempfile, pathlib, urllib.request, subprocess, re
import gradio as gr
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import run as swap
import models as mm

TMP = pathlib.Path(tempfile.mkdtemp(prefix="swap_ui_"))
NEG_DEFAULT = swap.json.load(open(swap.HERE / "object_swap_api.json"))["13"]["inputs"]["text"]


def mark(png, points):
    """Frame + AI selection (blue highlight with white outline, like phone 'lift subject') + click dots."""
    im = Image.open(png).convert("RGB")
    if any(inc for *_, inc in points):
        try:
            m = Image.open(swap.select_preview(png, points)).convert("L").resize(im.size)
            im = Image.composite(Image.blend(im, Image.new("RGB", im.size, (40, 120, 255)), 0.45), im, m)
            edge = m.filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(3))
            im.paste((255, 255, 255), mask=edge)
        except Exception as e:
            gr.Warning(f"Selection preview failed (is the engine running?): {str(e)[:150]}")
    d = ImageDraw.Draw(im)
    for x, y, inc in points:
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=(0, 220, 0) if inc else (230, 30, 30), outline="white", width=3)
    return im


def load_video(video, start, res):
    if not video: return None, None, []
    png = TMP / "frame.png"
    swap.first_frame(video, png, start or 0, res)
    return mark(png, []), str(png), []


def add_point(png, points, mode, evt: gr.SelectData):
    if not png: return None, points
    points = points + [(*evt.index, mode == "Include")]
    return mark(png, points), points


def undo_point(png, points):
    points = points[:-1]
    return (mark(png, points) if png else None), points


def post(path, body=b"{}"):
    urllib.request.urlopen(urllib.request.Request(swap.API + path, body, {"Content-Type": "application/json"}), timeout=10)


def system_status():
    if sys.platform != "darwin":  # ponytail: detailed memory view is macOS-only
        lines = [f"**Engine:** {'🟢 running' if swap.comfy_up() else '🔴 stopped — press Restart engine'}"]
        if swap.progress(): lines.append(f"**Current run:** {swap.progress()}")
        return "\n\n".join(lines)
    free = re.search(r"free percentage: (\d+)", subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout)
    swp = re.search(r"used = ([\d.]+)M", subprocess.run(["sysctl", "vm.swapusage"], capture_output=True, text=True).stdout)
    top = subprocess.run(["top", "-l", "1", "-o", "mem", "-n", "5", "-stats", "command,mem"], capture_output=True, text=True).stdout
    apps = [l.split() for l in top.strip().splitlines()[-5:]]
    lines = [f"**Engine:** {'🟢 running' if swap.comfy_up() else '🔴 stopped — press Restart engine'}",
             f"**Memory free:** {free.group(1) if free else '?'}% · **Swap used:** {float(swp.group(1)) / 1024 if swp else 0:.1f} GB",
             "**Biggest memory users:** " + ", ".join(f"{' '.join(a[:-1])} ({a[-1]})" for a in apps if len(a) > 1)]
    if any("Virtua" in " ".join(a) for a in apps):
        lines.append("⚠️ A virtual machine is running and holding memory. Close it before using the **14B** model.")
    if swp and float(swp.group(1)) > 8000:
        lines.append("⚠️ Heavy swapping: runs will crawl. Press **Free memory**, close apps, or use the 1.3B model.")
    if swap.progress(): lines.append(f"**Current run:** {swap.progress()}")
    return "\n\n".join(lines)


def cancel_run():
    if not swap.comfy_up(): return "The engine isn't running."
    post("/interrupt"); post("/queue", b'{"clear": true}')
    return "Run cancelled."


def free_memory():
    if not swap.comfy_up(): return "The engine isn't running."
    post("/free", b'{"unload_models": true, "free_memory": true}')
    return "Models unloaded from memory."


def restart_comfy():
    swap.stop_comfy()
    swap.start_comfy()
    return "Engine restarted ✔" if swap.comfy_up() else f"The engine didn't start, see {swap.LOG}"


def go(video, image, prompt, points, start, frames, steps, seed, grow, cfg, strength, res, model, neg_prompt, fast):
    if not video or not image: raise gr.Error("Add a video and a reference image first.")
    if not any(inc for *_, inc in points): raise gr.Error("Click (Include) on the thing you want to replace.")
    if not prompt.strip(): raise gr.Error("Describe the new object in the prompt.")
    if not swap.comfy_up(): raise gr.Error("ComfyUI isn't running. Open System and press Restart ComfyUI.")
    wf = swap.build(video, image, prompt, points, int(frames), int(steps), int(seed), start or 0, int(grow),
                    cfg, strength, res, model, neg_prompt, fast)
    gen = swap.run(wf)
    try:
        while True:
            t = next(gen)
            yield f"Working… {t // 60:.0f}m {t % 60:02.0f}s elapsed · {swap.progress() or 'loading models'}", None, None, None
    except StopIteration as done:
        out = done.value
        yield f"Done ✔ saved to `{out.get('result')}`", out.get("result"), out.get("mask_check"), out.get("result")
    except RuntimeError as e:
        raise gr.Error(str(e)[:500])


def models_banner():
    miss = mm.missing_required()
    return f"⚠️ Missing required models: {', '.join(miss)}. Open the **Models** tab and press **Download required**." if miss else ""


def model_row(key):
    m = mm.BY_KEY[key]
    state = "✅ installed" if mm.installed(key) else ("❌ not installed (required)" if m["required"] else "not installed")
    fit = "" if mm.ram_gb() >= m["mem_gb"] else f" · ⚠️ needs {m['mem_gb']} GB memory, this computer has {mm.ram_gb():.0f} GB"
    return f"**{m['title']}** · {m['size'] / 1e9:.1f} GB · {state}  \n{m['info']} · Licence: {m['license']}{fit}"


def download(key):
    try:
        for done, total in mm.download(key):
            yield f"{model_row(key)}  \n⬇️ {done / 1e9:.2f} / {total / 1e9:.2f} GB ({100 * done / max(total, 1):.0f}%)"
    except Exception as e:
        yield f"{model_row(key)}  \n⚠️ {str(e)[:200]}"
        return
    yield model_row(key)


def download_required():
    for m in mm.CATALOG:
        if m["required"] and not mm.installed(m["key"]):
            for line in download(m["key"]): yield f"Downloading {m['title']}…  \n{line}"
    yield "All required models are installed ✔"


def delete(key, armed):
    """Two clicks to delete: first arms the button, second deletes."""
    if not mm.installed(key): return model_row(key), gr.Button("Delete"), False
    if not armed: return model_row(key), gr.Button("Click again to delete", variant="stop"), True
    mm.delete(key)
    return model_row(key), gr.Button("Delete"), False


def show_in_finder(path):
    if path: subprocess.run(["open", "-R", path] if sys.platform == "darwin" else ["xdg-open", str(pathlib.Path(path).parent)])


ACCEPTED = swap.DATA / "accepted"
NOTICE = """### Before you start
Video Swap edits videos with AI. **You are fully responsible for what you make with it and how you use it.**
Only use footage and images you have the right to use. Don't use it to deceive, defame, harass, impersonate, or make
sexual or intimate content of real people without their consent, and follow the laws where you live and publish —
many places require you to say when a video has been altered by AI.

Every result is saved with Content Credentials (C2PA) that label it as AI-generated.
The software comes with **no warranty** (GPL-3.0). See the README for details."""


def accept():
    swap.DATA.mkdir(exist_ok=True); ACCEPTED.touch()
    return gr.Column(visible=False), gr.Column(visible=True)


with gr.Blocks(title="Video Swap") as app:
    with gr.Column(visible=not ACCEPTED.exists()) as gate:
        gr.Markdown(NOTICE)
        agree = gr.Button("I understand and accept responsibility", variant="primary")
    with gr.Column(visible=ACCEPTED.exists()) as main:
        banner = gr.Markdown()
        with gr.Tab("Swap"):
            gr.Markdown("1. Add a video → 2. tap the thing to replace (**Include**) and anything next to it that must stay "
                        "(**Exclude**) → 3. add the reference image and describe it → 4. Run.")
            png = gr.State(); points = gr.State([]); result_path = gr.State()
            with gr.Row():
                with gr.Column():
                    video = gr.Video(label="Video", sources=["upload"])
                    with gr.Row():
                        start = gr.Number(label="Start at second (pick the shot)", value=0, minimum=0)
                        res = gr.Radio(["480p", "720p"], value="480p", label="Resolution",
                                       info="720p: sharper detail, ~3× slower; best with the 14B model")
                    mode = gr.Radio(["Include", "Exclude"], value="Include", label="Clicks on the frame")
                    frame = gr.Image(label="Tap the object: the AI highlights what it selected (add clicks to grow it, Exclude to trim it)",
                                     interactive=False)
                    with gr.Row():
                        undo = gr.Button("Undo last click", size="sm")
                        clear = gr.Button("Clear clicks", size="sm")
                with gr.Column():
                    image = gr.Image(label="Reference image (new object, plain background works best)", type="filepath",
                                     sources=["upload", "clipboard"])
                    prompt = gr.Textbox(label="Describe the new object", lines=2,
                                        placeholder="e.g. a red ceramic coffee mug with a white handle, on the table, soft daylight")
                    with gr.Accordion("Settings", open=False):
                        model = gr.Dropdown(swap.models(), value=(swap.models() or [None])[0], label="Model",
                                            info="1.3B = fast. 14B = much better on complex objects, much slower. Add more in the Models tab.")
                        fast = gr.Checkbox(True, label="Fast mode (14B only)",
                                           info="Speed add-on: ~6 steps, one pass per step. Untick for max quality (20+ steps, very slow).")
                        frames = gr.Slider(17, 81, value=33, step=4, label="Frames (33 ≈ 2 s at 16 fps)")
                        steps = gr.Slider(4, 40, value=12, step=1, label="Steps", info="More = cleaner detail, slower. 20–30 for complex objects.")
                        cfg = gr.Slider(1, 10, value=6, step=0.5, label="Prompt strength (CFG)",
                                        info="Higher follows your description harder; too high looks burnt.")
                        strength = gr.Slider(0.5, 1.5, value=1.0, step=0.05, label="Reference / video strength",
                                             info="Higher sticks closer to the reference image and the original motion.")
                        grow = gr.Slider(0, 60, value=12, step=1, label="Mask grow (px)",
                                         info="Raise for big or fuzzy objects, or when edges of the old object remain.")
                        seed = gr.Number(label="Seed (change for a different take)", value=42, precision=0)
                        neg_prompt = gr.Textbox(label="Negative prompt (what to avoid)", value=NEG_DEFAULT, lines=2)
                    with gr.Row():
                        btn = gr.Button("Run swap", variant="primary")
                        stop = gr.Button("Cancel", variant="stop")
                    status = gr.Markdown()
                    result = gr.Video(label="Result")
                    mask = gr.Video(label="Mask check across the whole clip (gray = area being replaced)")
                    with gr.Row():
                        finder = gr.Button("Show result in Finder", size="sm")
                        reuse = gr.Button("Use result as the new input (swap another thing)", size="sm")

        with gr.Tab("Models"):
            disk = gr.Markdown()
            req_btn = gr.Button("Download required", variant="primary")
            req_md = gr.Markdown()
            for m in mm.CATALOG:
                with gr.Row(equal_height=True):
                    row = gr.Markdown(model_row(m["key"]))
                    dl = gr.Button("Download", size="sm", scale=0)
                    rm = gr.Button("Delete", size="sm", scale=0)
                    armed = gr.State(False)
                dl.click(download, gr.State(m["key"]), row).then(lambda: gr.Dropdown(choices=swap.models()), None, model).then(models_banner, None, banner)
                rm.click(delete, [gr.State(m["key"]), armed], [row, rm, armed]).then(lambda: gr.Dropdown(choices=swap.models()), None, model)
            req_btn.click(download_required, None, req_md).then(models_banner, None, banner)

        with gr.Tab("System"):
            sys_md = gr.Markdown()
            with gr.Row():
                refresh = gr.Button("Refresh", size="sm")
                cancel = gr.Button("Cancel run", size="sm", variant="stop")
                freem = gr.Button("Free memory", size="sm")
                restart = gr.Button("Restart engine", size="sm")
            sys_msg = gr.Markdown()

    gr.Markdown("<small>Results are saved with Content Credentials marking them as AI-generated. "
                "You are responsible for how you use them. Video Swap is free software (GPL-3.0), no warranty.</small>")
    agree.click(accept, None, [gate, main])
    gr.Timer(15).tick(system_status, None, sys_md)
    app.load(system_status, None, sys_md).then(models_banner, None, banner)
    app.load(lambda: f"**Disk free:** {mm.disk_free_gb():.0f} GB · models live in `{swap.ROOT / 'models'}`", None, disk)
    refresh.click(system_status, None, sys_md)
    cancel.click(cancel_run, None, sys_msg)
    stop.click(cancel_run, None, status)
    freem.click(free_memory, None, sys_msg).then(system_status, None, sys_md)
    restart.click(restart_comfy, None, sys_msg).then(system_status, None, sys_md)

    video.change(load_video, [video, start, res], [frame, png, points])
    start.submit(load_video, [video, start, res], [frame, png, points])
    res.change(load_video, [video, start, res], [frame, png, points])
    frame.select(add_point, [png, points, mode], [frame, points])
    undo.click(undo_point, [png, points], [frame, points])
    clear.click(lambda p: undo_point(p, [None]), png, [frame, points])
    btn.click(go, [video, image, prompt, points, start, frames, steps, seed, grow, cfg, strength, res, model, neg_prompt, fast],
              [status, result, mask, result_path])
    fast.change(lambda f, m: (6, 1) if f and m and "14B" in m else (12, 6), [fast, model], [steps, cfg])
    model.change(lambda f, m: (6, 1) if f and m and "14B" in m else (12, 6), [fast, model], [steps, cfg])
    finder.click(show_in_finder, result_path)
    reuse.click(lambda r: (r, 0), result, [video, start])

if __name__ == "__main__":  # browser mode (./videoswap --browser): no desktop window needed, e.g. on Linux
    swap.start_comfy()
    app.queue().launch(server_name="127.0.0.1", server_port=7860, inbrowser=True)
