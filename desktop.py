"""Kinoswap desktop window: opens the UI at once, starts the AI engine in the background, stops it on quit. Run with ./kinoswap"""
import os, sys, pathlib, threading
import webview

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run as swap
import server

MISSING = f"""<html><body style="font:15px -apple-system;background:#0d0d0f;color:#f5f5f7;padding:48px;line-height:1.5">
<h2>The AI engine isn't installed</h2><p style="color:#b4b4ba">Open Terminal in the kinoswap folder and run <code>./install.sh</code>, then reopen Kinoswap.<br>
Expected location: <code>{swap.ROOT}</code></p></body></html>"""
started = None  # ComfyUI process we launched (stopped on quit); None if it was already running


def engine():
    global started
    started = swap.start_comfy()


if (swap.ROOT / ".venv/bin/python").exists():
    port = server.serve()
    threading.Thread(target=engine, daemon=True).start()   # the UI shows "Starting engine…" until it's up
    win = webview.create_window("Kinoswap", f"http://127.0.0.1:{port}", width=1440, height=940, min_size=(1000, 680),
                                background_color="#0d0d0f")
else:
    win = webview.create_window("Kinoswap", html=MISSING, width=760, height=420)
webview.settings["ALLOW_DOWNLOADS"] = True
webview.start()
if started: swap.stop_comfy()  # free the memory when the app quits
elif server.job.get("paused"): swap.signal_engine("CONT")  # an engine we didn't start: don't leave it frozen
os._exit(0)
