"""Video Swap desktop window: starts the engine with the app and stops it on quit. Run with ./videoswap"""
import json, os, socket, sys, pathlib
import webview

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as swap

LOADING = """<html><body style="font:15px -apple-system;background:#111;color:#eee;padding:40px">
<h2>Video Swap</h2><p id=s>Starting…</p>
<pre id=l style="color:#9a9;font-size:12px;white-space:pre-wrap;max-height:70vh;overflow:auto"></pre>
<script>function s(t){document.getElementById('s').textContent=t}
function log(t){const l=document.getElementById('l');l.textContent+=t;l.scrollTop=l.scrollHeight}</script></body></html>"""
started = None  # ComfyUI process we launched (stopped on quit); None if it was already running


def boot(window):
    global started
    js = lambda fn, text: window.evaluate_js(f"{fn}({json.dumps(text)})")
    if not (swap.ROOT / ".venv/bin/python").exists():
        return js("s", f"The AI engine isn't installed at {swap.ROOT}. Run ./install.sh in the video-swap folder, then reopen.")
    js("s", "Starting the AI engine…")
    started = swap.start_comfy()
    if not swap.comfy_up(): return js("s", f"The AI engine didn't start. Log: {swap.LOG}")
    js("s", "Opening…")
    import app  # heavy (gradio); imported after the window is up
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    app.app.queue().launch(server_name="127.0.0.1", server_port=port, prevent_thread_lock=True, inbrowser=False, quiet=True)
    window.load_url(f"http://127.0.0.1:{port}")


webview.settings["ALLOW_DOWNLOADS"] = True
win = webview.create_window("Video Swap", html=LOADING, width=1440, height=960, min_size=(1000, 700))
webview.start(boot, win)
if started: swap.stop_comfy()  # free the memory when the app quits
os._exit(0)
