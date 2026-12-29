# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

(A local web UI shown in a native macOS window via pywebview/WKWebView; the same UI also opens in a desktop browser.)

## Stack

Existing codebase: static HTML/CSS/JS in `ui/` (no build step, no framework), served by a stdlib Python server (`server.py`) on 127.0.0.1; ComfyUI runs headless as the AI engine.

## Users

Everyday creators (confirmed): people making clips for social media and personal projects on a Mac. They want quick, good-looking object swaps without learning AI tools, node graphs or model jargon.

## Product Purpose

Replace an object in an existing video with a new object from a reference image. The user taps the object, gives a reference image and a short description, and gets the swapped clip, rendered locally. Success: a believable swap on the first or second try, with honest expectations about time.

## Positioning

"The Mac app for editing objects in your own videos: tap an object, give a reference image, get the swapped clip, all on your machine. Free, open source, private." (confirmed). Neighbours either generate new footage (Draw Things, Phosphene), edit but not on Mac (WanGP), or require node graphs (ComfyUI).

## Operating Context

- Runs on Apple Silicon Macs (reference machine: M5, 24 GB). Renders take minutes (≈30 s per step); memory pressure from other apps (e.g. VMs) slows runs.
- Workflow: add video → pick the start of the shot → tap to select (SAM 2 highlight) → reference image (optionally isolate the object) → describe → swap → compare before/after → save, take again, or chain another swap.
- Models (several GB) are downloaded once inside the app.

## Capabilities and Constraints

- Short clips (1–5 s at 16 fps), working size ~480p or ~720p; results keep the original resolution (up to 1080p) and audio outside the swapped area.
- Fast mode (distilled, ~6 steps) and Best quality (~20 steps); 1.3B and optional 14B models.
- Every result carries C2PA Content Credentials marking it as AI-generated; first run requires accepting responsibility for use.
- No accounts, no cloud, no telemetry. No content checks on user inputs (user decision).
- AGPL-3.0 (was GPL-3.0 before the public release); distributed as source (git clone + install.sh), no App Store or signing.

## Brand Commitments

Name: "Kinoswap". Existing icon: a rounded blue-to-violet gradient square with a white tile and a yellow circle joined by swap arrows. Voice: plain, friendly, honest about limits (time, memory, licences).

## Evidence on Hand

No real-footage demo yet; test clips are synthetic or generated. No testimonials, user counts or benchmarks beyond the reference machine timings; do not fabricate any.

## Product Principles

1. The video is the hero: the frame and the result get the space, controls stay out of the way.
2. One clear path: choices have good defaults; advanced settings stay folded away.
3. Honest about time and limits: show estimates, progress and memory warnings plainly.
4. Private by construction: everything stays on the machine, and the UI says so without fuss.
5. Responsible by default: marking and the responsibility notice are part of the product, not hidden.
