# Kinoswap

[![Licence: AGPL v3](https://img.shields.io/badge/licence-AGPL--3.0-blue.svg)](LICENSE)
[![Open source](https://img.shields.io/badge/open%20source-yes-brightgreen.svg)](https://github.com/yahya-iyaseh/kinoswap)
[![Pull requests welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

> **Kinoswap is open source (AGPL-3.0).** Anyone may use, study, change and share it, including commercially.
> If you share a changed version, or run one as a service for other people, you must publish your full source code
> under the same licence. **Please send your fixes and improvements back here as pull requests** so everyone
> gets them. See [CONTRIBUTING.md](CONTRIBUTING.md).

**Tap an object in your video, give it a reference image, get the swapped clip. All on your own computer.**

Kinoswap is a small open-source app for replacing objects in existing video with generative AI.
You tap the thing you want to replace, the AI selects it (like "lift subject" on a phone) and tracks it
through the clip, and [Wan 2.1 VACE](https://github.com/ali-vilab/VACE) paints your reference object into
its place, following the original motion. Everything runs locally; nothing is uploaded unless you connect an online AI assistant.

![Left: the original clip of a mug on a table. Right: Kinoswap's result, the mug replaced by a succulent in a terracotta pot](docs/demo.gif)

*Left: the original clip. Right: the swapped clip, made on a MacBook.*

![Before and after: a mug on a table replaced by a succulent in a terracotta pot](docs/compare.jpg)

It is a focused interface on top of [ComfyUI](https://github.com/Comfy-Org/ComfyUI), which runs as a hidden engine,
with a built-in model manager that downloads pinned, checksum-verified models.

> Status: early (v1.1). Built and tested on an Apple Silicon Mac (M5, 24 GB). Linux with an NVIDIA GPU should work
> but is untested. Windows: not supported yet (try WSL).

## What you need

| | Minimum | Recommended |
|---|---|---|
| Computer | Apple Silicon Mac (M1 or newer), 16 GB memory | 24 GB+ for the small model, 32 GB+ for the large one |
| Disk | ~15 GB (small model) | ~30 GB (all models) |
| Software | `git`, `ffmpeg` | — |

Get the software with `xcode-select --install` and `brew install ffmpeg` (macOS) or `sudo apt install git ffmpeg` (Linux).
The installer gets everything else (it uses [uv](https://docs.astral.sh/uv) for Python).

## Install

```bash
git clone https://github.com/yahya-iyaseh/kinoswap.git
cd kinoswap
./install.sh
./kinoswap
```

On first start you'll be asked to accept responsibility for how you use the tool (see below). Then press
**Download essentials** (about 9 GB, once).

- `./kinoswap --browser` opens the interface in your web browser instead of a window.
- `./build_app.sh` (macOS) adds a **Kinoswap** app to `/Applications` with its own Dock icon. It's built on your
  Mac, so it needs no signing and Gatekeeper doesn't block it.
- Already use ComfyUI? `COMFYUI_DIR=/path/to/ComfyUI ./install.sh` reuses it without modifying it
  (you'll need the five custom node packs it lists, a link to this app's own nodes and their one extra package, timm; the installer prints all three, and
  Kinoswap is fastest on Apple Silicon with torch 2.16 or newer). Kinoswap runs its engine on port 8189, so it never touches a
  ComfyUI you have open on 8188.
- **Update:** `git pull && ./install.sh`. **Uninstall:** delete the folder.

## How to use

1. **Drop a video** on the window (MP4, MOV, MKV, WebM…; iPhone HDR and 4K are converted to a standard copy first). Drag the yellow frame along the filmstrip (or use ← →) to choose which part to edit: 1, 2, 3, 5 or 10 seconds.
   10 s clips are made in overlapping 5 s windows that share your reference, so they take about three times as long.
2. **Tap the object** you want to replace. It lifts out with a glow, like "lift subject" on a phone. Tap again to add
   to the selection; hold **⌥** (or switch to **Exclude**, key **E**; **S** goes back to Select) and tap to remove a part. **⌘Z** undoes a tap.
   The object doesn't have to be in the first frame: pause where it's visible, or drag the white playhead (⇧← ⇧→ step one frame), and tap
   it there. It's tracked forward and backward from that frame; frames where it isn't in view stay untouched. Yellow dots
   on the filmstrip show where you tapped. If tracking loses the object, go to that frame and tap it again.
3. Optional: **Preview tracking** shows in a few seconds how the selection follows the object through the clip.
4. **Add a reference image** of the new object. **Isolate object** removes its background automatically. If it picked the
   wrong thing, click the image (or **Fix the selection…**) to open a larger editor: tap the object to keep it, drag a box
   around it, or switch to **Remove** (or hold ⌥) and tap a part to take it out. **Automatic** starts over. Install the
   **Background remover** (BiRefNet, 0.44 GB) in **Models** for clean edges. **Describe it** in a sentence: what it is, how it looks, how it sits in the scene.
5. Press **Swap**. You'll see each stage and the time left, and can cancel at any point. **Pause** freezes the swap where it is (the Mac's processor and graphics are free again, but its memory stays in use) and **Continue** picks it up from the same step. Quitting Kinoswap while paused ends the swap.
**Projects.** Each tab above the video is a project with its own clip, taps, reference, settings and result; switch
between them and close the ones you're done with (×). **+** or ⌘T, or **New project** in the Library, starts a new one,
and opening a swap from the Library reopens it as a project with everything it was made with. Open tabs are kept when
you quit.

6. Drag the **before/after slider** (the speaker button or **M** mutes the sound), switch to **Mask** to see exactly what was replaced, try **Another take**
   (new seed), **Swap more** to replace a second thing in the result, or **Full video** to save the whole original video
   with your edit put back in place (original sound throughout).

![Tap to select: the mug lifts out with a glow; Free shape shows the area that will be regenerated](docs/create.jpg)

**Remove instead of replace:** switch **Replace → Remove** above the reference image. No reference is needed; the selected
object is taken out and the background filled in. **Tap the object's shadow too**, once on each dark part of a long
shadow (check with **Preview tracking**): a shadow left behind makes the model put something back to cast it, or stays
in the result. The filled-in area can look a little softer than the rest of the frame. For the cleanest results install **Clean remove** (MiniMax-Remover) in **Models**; it is
made only for erasing and is faster, but its licence allows **non-commercial use only**. Without it, Remove uses the
swap model, which may put a new object in the gap (try **Another take**, or describe what's behind it).

**Shape.** By default (**Free shape**) the app regenerates a box around the object (shown dashed on the video), so a
tall vase can replace a short mug. The box takes the proportions of the isolated reference (or of a product photo on
white) and stands where the old object stood, shrunk if it wouldn't fit under the top of the frame. **Size of the new
object** makes it bigger (it always covers the old object, so it can't make it smaller), and **Flip left–right** on the
reference turns the new object to face the other way. **Same outline** makes the new object fill the old one's exact silhouette and touches
less of the scene: use it only for a similar object, such as one mug for another (the large model otherwise copies
details like handles into the new object).

The result keeps the **original resolution** (up to 1920 px on the long side), **frame rate and sound**. Only the selected
area is regenerated (the model works at 16 fps; the new object is motion-interpolated up to your video's rate); every
other pixel is copied from your video. Results are in the **Library** tab.

Tips: raise **Selection margin** if edges of the old object remain; use **Best quality** and the **Large** model for
complex objects; **Detail: High** works at 720p (slower).

Command line, for scripting (points are fractions of the frame, `0.5,0.5` is the centre; add `,0` to exclude):

```bash
.venv/bin/python run.py VIDEO.mp4 OBJECT.png "a red ceramic mug" 0.48,0.62 [X,Y ...] [X,Y,0] --frames 33 [--quality] [--res 720p]
```

### How long it takes

Measured on an M5 with 24 GB, 2-second clip at 480p, small model:

| Mode | Steps | Time |
|---|---|---|
| Fast (rCM, default) | 4 | about 2½ minutes |
| Best quality | 20 | about 9 minutes |
| Fast, 10-second clip (1080p output) | 4 | about 15 minutes |
| Clean remove, 2-second clip | 12 | about 2½ minutes |

Times above were measured with a virtual machine using 8 GB at the same time; with free memory they are shorter.
In side-by-side tests Fast was as sharp as Best quality on simple objects; use Best quality for complex
shapes or fast motion. A 10-second clip is made in overlapping 5-second windows, so it takes about three times as long as a 5-second one.
The time shown before you press Swap learns from your Mac's own past runs.

Your Mac will differ from the test Mac: chips with more GPU cores (Pro, Max, Ultra) are faster, Macs with
16 GB are slower, and the time shown before you press Swap adjusts to your Mac after the first run.

The Large (14B) model gives better results on complex objects. It needs about 20 GB while it runs, so it is best on
Macs with 32 GB or more. On the 24 GB test Mac, with an 8 GB virtual machine also running, a 2-second clip took about
22 minutes because memory spilled to disk; it should be faster with enough free memory. The **System** tab shows memory
use and can free memory.

## AI assistant (optional)

Kinoswap can use a language model to help, in **Models → AI assistant**:

- **Write the description** from your reference image, and **improve** one you wrote.
- **Suggest settings** for the clip and object.
- **Describe what to swap** ("replace the mug on the left with this plant") and it taps the object for you.
- **Check the result**: it scores the swap, lists problems and can retry with better settings (automatically if you
  turn on **Check results with AI and retry once** under Advanced).

Supported: **Claude** (Anthropic), **ChatGPT** (OpenAI), **Gemini** (Google), **Kimi** (Moonshot AI), **DeepSeek**,
**Ollama** (runs on your Mac, nothing leaves it) and any OpenAI-compatible server.
API keys are stored in the macOS Keychain. For Claude you can skip the key if you're signed in with Anthropic's CLI:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

**Privacy:** the assistant is off until you turn it on. When it's on, the frames and images it needs are sent to the
provider you chose and are subject to its terms. The video swap itself always runs on your computer.

## Models

The **Models** tab installs, verifies (sha256) and deletes models. Each one is pinned to an exact Hugging Face
revision. Downloads resume if interrupted. It also checks your Mac's memory and marks each swap model
**Runs well**, **Slow on this Mac** (it fits but spills to disk) or **Too big for this Mac**. The model picker in
Create shows the same note.

| Swap model | Minimum memory | Runs well with |
|---|---|---|
| Small (1.3B) and Clean remove | 16 GB | 24 GB+ |
| Large (14B, 4-bit) | 24 GB | 32 GB+ |

| Model | Size | Licence | Needed |
|---|---|---|---|
| [Wan2.1 VACE 1.3B](https://huggingface.co/Comfy-Org/Wan-2.1) | 4.3 GB | Apache-2.0 | yes |
| [UMT5-XXL text encoder, Q5_K_M GGUF](https://huggingface.co/city96/umt5-xxl-encoder-gguf) | 4.1 GB | Apache-2.0 | yes |
| [Wan 2.1 VAE](https://huggingface.co/Comfy-Org/Wan-2.1) | 0.25 GB | Apache-2.0 | yes |
| [SAM 2.1 base+](https://huggingface.co/Kijai/sam2-safetensors) | 0.3 GB | Apache-2.0 | yes |
| [rCM fast mode for 1.3B](https://huggingface.co/Kijai/WanVideo_comfy) | 0.19 GB | Apache-2.0 | yes |
| [Self-Forcing fast mode for 1.3B](https://huggingface.co/Kijai/WanVideo_comfy) | 0.09 GB | Apache-2.0 | optional |
| [Wan2.1 VACE 14B, Q4 GGUF](https://huggingface.co/QuantStack/Wan2.1_14B_VACE-GGUF) | 11.6 GB | Apache-2.0 | optional |
| [Lightx2v fast mode for 14B](https://huggingface.co/Kijai/WanVideo_comfy) | 0.32 GB | Apache-2.0 | optional |
| [SAM 2.1 large](https://huggingface.co/Kijai/sam2-safetensors) | 0.9 GB | Apache-2.0 | optional |
| [BiRefNet background remover](https://huggingface.co/ZhengPeng7/BiRefNet) | 0.44 GB | MIT | optional |
| [MiniMax-Remover](https://huggingface.co/zibojia/minimax-remover) ([Kijai's conversion](https://huggingface.co/Kijai/WanVideo_comfy)) | 2.25 GB | **CC-BY-NC-4.0, non-commercial only** | optional |

Check each model's licence before commercial use.

## AI-generated marking

Every result Kinoswap saves carries **[C2PA Content Credentials](https://c2pa.org)** stating that it was made by
an AI model (`trainedAlgorithmicMedia`). This is the machine-readable marking that rules like the EU AI Act
(Article 50) expect from generative AI tools. Check any file with:

```bash
.venv/bin/python run.py check result.mp4
```

The credentials are signed with a key created on your computer, so C2PA validators will show the signer as
"untrusted". The AI-generated label is still readable and tamper-evident. Re-encoding or editing the video can
strip the metadata.

## Responsible use and disclaimer

**You are solely responsible for what you create with Kinoswap and how you use, share or publish it.**
The authors and contributors provide the tool only, do not see or control what you make with it, and accept no
liability for its use.

By using Kinoswap you agree that:

- You will only use videos and images you own or have permission to use.
- You will not use it to deceive, defraud, defame, harass or impersonate anyone, to interfere with elections, or to
  create sexual or intimate content of a real person without their consent. In many countries these are crimes.
- You will follow the laws where you live and where you publish. Many places (including the EU, China, South Korea
  and several US states) require you to **disclose** when realistic content has been generated or altered by AI.
- You will not remove the AI-generated marking from results you publish.

Kinoswap is provided **"as is", without warranty of any kind**. See sections 15–17 of the [licence](LICENSE).
This is not legal advice.

## Licence

Kinoswap is free and open-source software under the **[GNU Affero General Public License v3.0](LICENSE)** (AGPL-3.0).

- **You may** use it for anything (including commercial work), study it, change it and share it.
- **If you share a changed version** (a download, an app, a fork), you must publish its complete source code under AGPL-3.0
  and keep the copyright and licence notices.
- **If you run a changed version as an online service** for other people, you must offer those users its complete source
  code too (AGPL section 13). This is the difference from the plain GPL.
- **Changes you keep to yourself** don't have to be published. We still ask that you send improvements back as pull
  requests: see [CONTRIBUTING.md](CONTRIBUTING.md).

Copyright © 2026 the Kinoswap authors and contributors.

It builds on:

| Project | Licence |
|---|---|
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | GPL-3.0 |
| [ComfyUI-VideoHelperSuite](https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite), [ComfyUI-KJNodes](https://github.com/kijai/ComfyUI-KJNodes) | GPL-3.0 |
| [ComfyUI-GGUF](https://github.com/city96/ComfyUI-GGUF), [ComfyUI-segment-anything-2](https://github.com/kijai/ComfyUI-segment-anything-2), [ComfyUI-WanVideoWrapper](https://github.com/kijai/ComfyUI-WanVideoWrapper) | Apache-2.0 |
| [c2pa-python](https://github.com/contentauth/c2pa-python) | MIT or Apache-2.0 |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) | MIT |
| [pywebview](https://github.com/r0x0r/pywebview) | BSD-3-Clause |
| [PyTorch](https://github.com/pytorch/pytorch) | BSD-3-Clause |

Models are downloaded from their authors' Hugging Face repositories and keep their own licences (table above).
Kinoswap is an independent project, not affiliated with or endorsed by Comfy Org, Alibaba (Wan) or Meta (SAM).

## Troubleshooting

- **Logs:** `logs/comfyui.log` (engine) and `logs/app.log` (app built with `build_app.sh`).
- **Tapping does nothing / "engine isn't running":** the engine isn't running. Go to **System** and press **Restart engine**.
- **Very slow, or the computer freezes:** memory is full. Use the 1.3B model, fewer frames, close other apps, or
  press **Free memory**.
- **Edges of the old object remain:** raise **Selection margin**, or tap more of the object.
- **The selection drifts off the object:** use **Preview tracking**, add taps, or turn on **Precise selection** (SAM 2.1 large).

## Contributing

Kinoswap grows through shared improvements. If you fix or improve something, please send it back as a pull request,
even a small one. Most wanted: Linux and Windows testing, speed measurements on other Macs, and new models for the
catalog (add the Hugging Face revision, sha256 and licence in `models.py`). Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

Questions and results go in [Discussions](https://github.com/yahya-iyaseh/kinoswap/discussions); security problems
are reported privately (see [SECURITY.md](SECURITY.md)). The name and logo have their own short policy: [TRADEMARKS.md](TRADEMARKS.md).
