# Video Swap

**Tap an object in your video, give it a reference image, get the swapped clip. All on your own computer.**

Video Swap is a small open-source app for replacing objects in existing video with generative AI.
You tap the thing you want to replace, the AI selects it (like "lift subject" on a phone) and tracks it
through the clip, and [Wan 2.1 VACE](https://github.com/ali-vilab/VACE) paints your reference object into
its place, following the original motion. Nothing is uploaded anywhere.

It is a focused interface on top of [ComfyUI](https://github.com/Comfy-Org/ComfyUI), which runs as a hidden engine,
with a built-in model manager that downloads pinned, checksum-verified models.

> Status: early (v1.0). Built and tested on an Apple Silicon Mac (M5, 24 GB). Linux with an NVIDIA GPU should work
> but is untested. Windows: not supported yet (try WSL).

## What you need

| | Minimum | Recommended |
|---|---|---|
| Computer | Apple Silicon Mac (M1 or newer) | 24 GB+ memory |
| Disk | ~15 GB (small model) | ~30 GB (all models) |
| Software | `git`, `ffmpeg` | — |

Get the software with `xcode-select --install` and `brew install ffmpeg` (macOS) or `sudo apt install git ffmpeg` (Linux).
The installer gets everything else (it uses [uv](https://docs.astral.sh/uv) for Python).

## Install

```bash
git clone https://github.com/yahya-iyaseh/video-swap.git
cd video-swap
./install.sh
./videoswap
```

On first start you'll be asked to accept responsibility for how you use the tool (see below). Then open the
**Models** tab and press **Download required** (about 11 GB).

- `./videoswap --browser` opens the interface in your web browser instead of a window.
- `./build_app.sh` (macOS) adds a **Video Swap** app to `/Applications` with its own Dock icon. It's built on your
  Mac, so it needs no signing and Gatekeeper doesn't block it.
- Already use ComfyUI? `COMFYUI_DIR=/path/to/ComfyUI ./install.sh` reuses it without modifying it
  (you'll need the four custom nodes it lists). Video Swap runs its engine on port 8189, so it never touches a
  ComfyUI you have open on 8188.
- **Update:** `git pull && ./install.sh`. **Uninstall:** delete the folder.

## How to use

1. **Add a video.** Pick the start second (the shot you want).
2. **Tap the object** to replace. It turns blue. Add more taps to grow the selection, switch to **Exclude** and tap
   anything next to it that must stay.
3. **Add a reference image** of the new object (a plain background works best) and **describe it** in a sentence.
4. **Run swap.** You'll see the progress and the time left. The **mask check** video shows exactly what was replaced.

Tips: raise **Mask grow** if edges of the old object remain; use more **Steps** and the **14B** model for complex
objects; change the **Seed** for a different take; **Use result as the new input** to swap a second thing.

Command line, for scripting:

```bash
.venv/bin/python run.py VIDEO.mp4 OBJECT.png "a red ceramic mug" 420,260 [X,Y ...] [X,Y,0 = exclude] --frames 33 --steps 12
```

### How long it takes

On an M5 with 24 GB: the small model takes about **30 s per step** at 480p, so a 2-second clip at 12 steps takes
about 6–7 minutes. The 14B model gives better results but needs ~20 GB of free memory (close virtual machines and big
apps first) and is several times slower. The **System** tab shows memory use and can free memory or cancel a run.

## Models

The **Models** tab installs, verifies (sha256) and deletes models. Each one is pinned to an exact Hugging Face
revision. Downloads resume if interrupted.

| Model | Size | Licence | Needed |
|---|---|---|---|
| [Wan2.1 VACE 1.3B](https://huggingface.co/Comfy-Org/Wan-2.1) | 4.3 GB | Apache-2.0 | yes |
| [UMT5-XXL text encoder, Q8 GGUF](https://huggingface.co/city96/umt5-xxl-encoder-gguf) | 6.0 GB | Apache-2.0 | yes |
| [Wan 2.1 VAE](https://huggingface.co/Comfy-Org/Wan-2.1) | 0.25 GB | Apache-2.0 | yes |
| [SAM 2.1 base+](https://huggingface.co/Kijai/sam2-safetensors) | 0.3 GB | Apache-2.0 | yes |
| [Wan2.1 VACE 14B, Q4 GGUF](https://huggingface.co/QuantStack/Wan2.1_14B_VACE-GGUF) | 11.6 GB | Apache-2.0 | optional |
| [CausVid LoRA (Fast mode for 14B)](https://huggingface.co/Kijai/WanVideo_comfy) | 0.2 GB | **CC-BY-NC-4.0, non-commercial only** | optional |

Check each model's licence before commercial use.

## AI-generated marking

Every result Video Swap saves carries **[C2PA Content Credentials](https://c2pa.org)** stating that it was made by
an AI model (`trainedAlgorithmicMedia`). This is the machine-readable marking that rules like the EU AI Act
(Article 50) expect from generative AI tools. Check any file with:

```bash
.venv/bin/python run.py check result.mp4
```

The credentials are signed with a key created on your computer, so C2PA validators will show the signer as
"untrusted". The AI-generated label is still readable and tamper-evident. Re-encoding or editing the video can
strip the metadata.

## Responsible use and disclaimer

**You are solely responsible for what you create with Video Swap and how you use, share or publish it.**
The authors and contributors provide the tool only, do not see or control what you make with it, and accept no
liability for its use.

By using Video Swap you agree that:

- You will only use videos and images you own or have permission to use.
- You will not use it to deceive, defraud, defame, harass or impersonate anyone, to interfere with elections, or to
  create sexual or intimate content of a real person without their consent. In many countries these are crimes.
- You will follow the laws where you live and where you publish. Many places (including the EU, China, South Korea
  and several US states) require you to **disclose** when realistic content has been generated or altered by AI.
- You will not remove the AI-generated marking from results you publish.

Video Swap is provided **"as is", without warranty of any kind**. See sections 15–17 of the [licence](LICENSE).
This is not legal advice.

## Licence

Video Swap is free software under the **[GNU GPL v3.0](LICENSE)**. You may use, study, change and share it,
including commercially, as long as shared versions stay under the GPL with their source code.

It builds on:

| Project | Licence |
|---|---|
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | GPL-3.0 |
| [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite), [ComfyUI-KJNodes](https://github.com/kijai/ComfyUI-KJNodes) | GPL-3.0 |
| [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF), [ComfyUI-segment-anything-2](https://github.com/kijai/ComfyUI-segment-anything-2) | Apache-2.0 |
| [Gradio](https://github.com/gradio-app/gradio), [c2pa-python](https://github.com/contentauth/c2pa-python) | Apache-2.0 / MIT or Apache-2.0 |
| [pywebview](https://github.com/r0x0r/pywebview) | BSD-3-Clause |
| [PyTorch](https://github.com/pytorch/pytorch) | BSD-3-Clause |

Models are downloaded from their authors' Hugging Face repositories and keep their own licences (table above).
Video Swap is an independent project, not affiliated with or endorsed by Comfy Org, Alibaba (Wan) or Meta (SAM).

## Troubleshooting

- **Logs:** `logs/comfyui.log` (engine) and `logs/app.log` (app built with `build_app.sh`).
- **"Selection preview failed":** the engine isn't running. Go to **System** and press **Restart engine**.
- **Very slow, or the computer freezes:** memory is full. Use the 1.3B model, fewer frames, close other apps, or
  press **Free memory**.
- **Edges of the old object remain:** raise **Mask grow**, or add more Include taps.

## Contributing

Issues and pull requests are welcome, especially Linux and Windows testing, speed measurements on other Macs, and
new models for the catalog (add the Hugging Face revision, sha256 and licence in `models.py`).
