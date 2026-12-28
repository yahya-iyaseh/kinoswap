#!/bin/zsh
# macOS: adds a "Video Swap" app (Dock icon, own window) that runs this folder's code. Built on your Mac, so no signing
# is needed. Code updates (git pull) apply without rebuilding; rebuild only if you move this folder.
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
APP="${1:-/Applications/Video Swap.app}"
[[ -x "$SRC/.venv/bin/python" ]] || { echo "Run ./install.sh first."; exit 1; }
rm -rf "$APP"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Video Swap</string>
  <key>CFBundleDisplayName</key><string>Video Swap</string>
  <key>CFBundleIdentifier</key><string>io.github.videoswap</string>
  <key>CFBundleVersion</key><string>1.1</string>
  <key>CFBundleShortVersionString</key><string>1.1</string>
  <key>CFBundleExecutable</key><string>VideoSwap</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSArchitecturePriority</key><array><string>arm64</string></array>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF

# Launcher: exec python so the Dock shows this app; output goes to logs/app.log
cat > "$APP/Contents/MacOS/VideoSwap" <<EOF
#!/bin/zsh
export PATH="\$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
mkdir -p "$SRC/logs"; exec >> "$SRC/logs/app.log" 2>&1
exec "$SRC/.venv/bin/python" "$SRC/desktop.py"
EOF
chmod +x "$APP/Contents/MacOS/VideoSwap"

# Icon: two rounded tiles with swap arrows
ICON="$(mktemp -d)/AppIcon.iconset"; mkdir -p "$ICON"
"$SRC/.venv/bin/python" - "$ICON" <<'EOF'
import sys
from PIL import Image, ImageDraw
S = 1024; im = Image.new("RGBA", (S, S)); d = ImageDraw.Draw(im)
for y in range(S):  # vertical gradient background
    t = y / S; d.line([(0, y), (S, y)], fill=(int(40 + 60 * t), int(90 + 20 * t), int(230 - 60 * t)))
m = Image.new("L", (S, S)); ImageDraw.Draw(m).rounded_rectangle((60, 60, S - 60, S - 60), 200, fill=255)
bg = Image.new("RGBA", (S, S)); bg.paste(im, mask=m); d = ImageDraw.Draw(bg)
d.rounded_rectangle((200, 230, 470, 500), 50, fill=(255, 255, 255, 235))
d.ellipse((554, 524, 824, 794), fill=(255, 210, 80, 255))
d.line([(500, 330), (700, 330), (700, 470)], fill="white", width=44); d.polygon([(650, 450), (750, 450), (700, 520)], fill="white")
d.line([(524, 694), (324, 694), (324, 554)], fill="white", width=44); d.polygon([(274, 574), (374, 574), (324, 504)], fill="white")
for s in (16, 32, 128, 256, 512):
    bg.resize((s, s), Image.LANCZOS).save(f"{sys.argv[1]}/icon_{s}x{s}.png")
    bg.resize((s * 2, s * 2), Image.LANCZOS).save(f"{sys.argv[1]}/icon_{s}x{s}@2x.png")
EOF
iconutil -c icns "$ICON" -o "$APP/Contents/Resources/AppIcon.icns"
touch "$APP"
echo "Built: $APP"
