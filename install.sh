#!/usr/bin/env bash
# Installs Kinoswap: the app environment and the AI engine (ComfyUI + 4 custom nodes, pinned versions).
# Safe to re-run; after `git pull`, re-run it to move the engine to the new pinned versions.
# COMFYUI_DIR=/path/to/your/ComfyUI ./install.sh  → use an existing ComfyUI instead (left untouched).
set -euo pipefail
cd "$(dirname "$0")"
ENGINE="${COMFYUI_DIR:-$PWD/ComfyUI}"
COMFY="Comfy-Org/ComfyUI f0c5e28f8d8e083bff003c144175964b94e40eaf"  # v0.50.0 + 17, tested
NODES=(
  "city96/ComfyUI-GGUF 6ea2651e7df66d7585f6ffee804b20e92fb38b8a"
  "Kosinkadink/ComfyUI-VideoHelperSuite 079c7abc852394afeec2f516696b13372e23fb35"
  "kijai/ComfyUI-segment-anything-2 0c35fff5f382803e2310103357b5e985f5437f32"
  "kijai/ComfyUI-KJNodes 01cec8f4519e35fdbd4f3e40c8e72bcf3fe692db"
  "kijai/ComfyUI-WanVideoWrapper a7439db30bed0c5b5fa437d77ae8a7bb220dfd00"
)
TORCH="torch==2.16.0 torchvision==0.29.2 torchaudio==2.11.1"

need() { command -v "$1" >/dev/null || { echo "Missing $1. Install it first: $2"; exit 1; }; }
need git "macOS: xcode-select --install · Linux: sudo apt install git"
need ffmpeg "macOS: brew install ffmpeg · Linux: sudo apt install ffmpeg"
if ! command -v uv >/dev/null; then
  echo "Installing uv (Python manager, https://docs.astral.sh/uv)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

pin() {  # pin OWNER/REPO COMMIT DIR: clone if missing, then check out the tested commit
  [ -d "$3/.git" ] || git clone -q --filter=blob:none "https://github.com/$1.git" "$3"
  git -C "$3" cat-file -e "$2^{commit}" 2>/dev/null || git -C "$3" fetch -q origin
  git -C "$3" checkout -q "$2"
}

if [ ! -e "$ENGINE" ] || [ -f "$ENGINE/.kinoswap-managed" ]; then
  echo "Setting up the AI engine in ${ENGINE}…"
  pin $COMFY "$ENGINE"
  touch "$ENGINE/.kinoswap-managed"
  for n in "${NODES[@]}"; do set -- $n; pin "$1" "$2" "$ENGINE/custom_nodes/${1#*/}"; done
  ln -sfn "$PWD/engine_nodes" "$ENGINE/custom_nodes/kinoswap_nodes"  # the app's own small nodes
  [ -x "$ENGINE/.venv/bin/python" ] || uv venv -q --python 3.12 "$ENGINE/.venv"
  echo "Installing engine packages (PyTorch etc., a few minutes the first time)…"
  uv pip install -q --python "$ENGINE/.venv/bin/python" $TORCH
  uv pip install -q --python "$ENGINE/.venv/bin/python" -r "$ENGINE/requirements.txt"
  for n in "${NODES[@]}"; do set -- $n; r="$ENGINE/custom_nodes/${1#*/}/requirements.txt"
    [ -f "$r" ] && uv pip install -q --python "$ENGINE/.venv/bin/python" -r "$r"; done
  uv pip install -q --python "$ENGINE/.venv/bin/python" -r engine_nodes/requirements.txt
else
  echo "Using your existing ComfyUI at $ENGINE (not modified). It needs these custom nodes:"
  for n in "${NODES[@]}"; do echo "  https://github.com/${n%% *}"; done
  echo "  plus: $ENGINE/.venv/bin/python -m pip install -r $PWD/engine_nodes/requirements.txt"
  echo "  and this app's own nodes: ln -s \"$PWD/engine_nodes\" \"$ENGINE/custom_nodes/kinoswap_nodes\""
fi

echo "Installing the app…"
[ -x .venv/bin/python ] || uv venv -q --python 3.12 .venv
uv pip install -q --python .venv/bin/python -r requirements.txt
chmod +x kinoswap
echo
echo "Done ✔  Start Kinoswap with:  ./kinoswap    (or ./kinoswap --browser)"
echo "On first start, open the Models tab and press 'Download essentials' (about 9 GB)."
[ "$(uname)" = Darwin ] && echo "Optional: ./build_app.sh adds a Kinoswap app to /Applications."
true
