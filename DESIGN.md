---
name: Video Swap
description: A photo-editor feel for video. Graphite surfaces, hairlines, system type, one yellow.
colors:
  selection-yellow: "#ffd60a"
  selection-yellow-hover: "#ffe03d"
  yellow-ink: "#1d1700"
  yellow-halo: "rgba(255, 214, 10, .16)"
  ground: "#0d0d0f"
  stage-black: "#000000"
  graphite-1: "#1c1c1e"
  graphite-2: "#2c2c2e"
  graphite-3: "#3a3a3c"
  graphite-4: "#48484a"
  hairline: "rgba(255, 255, 255, .09)"
  hairline-strong: "rgba(255, 255, 255, .16)"
  text-primary: "#f5f5f7"
  text-secondary: "#b4b4ba"
  text-tertiary: "#9d9da3"
  signal-red: "#ff6961"
  signal-green: "#32d74b"
  signal-orange: "#ff9f0a"
typography:
  headline:
    fontFamily: "-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, system-ui, sans-serif"
    fontSize: "22px"
    fontWeight: 700
    lineHeight: 1.45
    letterSpacing: "-.01em"
  title:
    fontFamily: "-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 600
    lineHeight: 1.45
  body:
    fontFamily: "-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  body-strong:
    fontFamily: "-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 600
    lineHeight: 1.45
  label:
    fontFamily: "-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
    fontFeature: "tnum"
  micro:
    fontFamily: "-apple-system, BlinkMacSystemFont, SF Pro Text, Helvetica Neue, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 600
    lineHeight: 1
rounded:
  chip: "5px"
  control: "7px"
  r: "8px"
  well: "10px"
  r2: "12px"
  sheet: "16px"
  drop: "18px"
  pill: "99px"
spacing:
  xxs: "4px"
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  page-y: "28px"
  page-x: "32px"
components:
  button-primary:
    backgroundColor: "{colors.selection-yellow}"
    textColor: "{colors.yellow-ink}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "28px"
  button-primary-hover:
    backgroundColor: "{colors.selection-yellow-hover}"
  button-primary-disabled:
    backgroundColor: "{colors.graphite-3}"
    textColor: "{colors.text-tertiary}"
  button-primary-big:
    backgroundColor: "{colors.selection-yellow}"
    textColor: "{colors.yellow-ink}"
    rounded: "{rounded.well}"
    height: "40px"
  button-secondary:
    backgroundColor: "{colors.graphite-3}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "28px"
  button-secondary-hover:
    backgroundColor: "{colors.graphite-4}"
  button-plain:
    backgroundColor: "transparent"
    textColor: "{colors.text-secondary}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "28px"
  segmented:
    backgroundColor: "{colors.graphite-2}"
    rounded: "{rounded.r}"
    padding: "3px"
  segmented-active:
    backgroundColor: "{colors.graphite-4}"
    textColor: "{colors.text-primary}"
    rounded: "6px"
    padding: "3px 10px"
  tab-active:
    backgroundColor: "{colors.graphite-4}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.control}"
    padding: "5px 16px"
  input:
    backgroundColor: "{colors.graphite-2}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.control}"
    padding: "5px 9px"
  chip:
    backgroundColor: "{colors.graphite-2}"
    textColor: "{colors.text-secondary}"
    typography: "{typography.micro}"
    rounded: "{rounded.chip}"
    padding: "1px 7px"
  panel:
    backgroundColor: "{colors.graphite-1}"
    rounded: "{rounded.r2}"
    padding: "18px"
  toast:
    backgroundColor: "{colors.graphite-2}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.well}"
    padding: "10px 14px"
---

# Design System: Video Swap

## Overview

**Creative North Star: "The Photos Editor, for Video"**

A native-feeling Mac editor in dark graphite. The clip is the canvas and owns the space; bars and the inspector sit around it as quiet, hairline-separated graphite layers. Controls are the standard Mac vocabulary (segmented controls, sliders, switches, popups) at Mac density (13 px body, 28 px controls), so nothing needs learning. Tapping an object lifts it like a phone's subject lift: white lift-outline, soft yellow halo.

Colour is almost absent on purpose. One yellow marks what is selected and the one thing to press next; everything else is graphite and three greys of text. Status colours (red, green, orange) appear only as small signals. The world refuses the AI-tool default of a settings form beside a preview box.

**Key Characteristics:**
- Dark only; graphite ladder from near-black ground to raised thumbs.
- 1 px hairlines and 1 px ring shadows instead of borders and cards.
- System font, tabular numerals for every time, size and percentage.
- One yellow, rationed.
- Mac-standard controls, compact density, calm motion.

## Colors

Graphite neutrals with a single saturated yellow and small system-style status signals.

### Primary
- **Selection Yellow** (`selection-yellow`): the current selection (tapped-object halo and tap points, the timeline range frame, the chosen provider ring, the current progress step) and the single primary action on screen. Text on it is **Yellow Ink** (`yellow-ink`). **Yellow Halo** (`yellow-halo`) is its soft 3 px focus/selection glow.

### Tertiary (signals)
- **Signal Red** (`signal-red`): errors, destructive text, Exclude tap points, armed delete.
- **Signal Green** (`signal-green`): engine ready dot, installed and "marked" checks, good scores.
- **Signal Orange** (`signal-orange`): warnings, memory pressure, mid scores. Signals tint at 10-12 % alpha for chip backgrounds.

### Neutral
- **Ground** (`ground`): app background, tool row and timeline bars.
- **Stage Black** (`stage-black`): around the video only.
- **Graphite 1** (`graphite-1`): title bar, inspector, panels, sheets.
- **Graphite 2** (`graphite-2`): wells: inputs, segmented tracks, chips, timeline track, toasts.
- **Graphite 3** (`graphite-3`): secondary button fill, slider and progress tracks.
- **Graphite 4** (`graphite-4`): active segment and active tab thumb.
- **Hairline / Hairline Strong** (`hairline`, `hairline-strong`): separators and 1 px rings; strong for button borders and toast rings.
- **Text Primary / Secondary / Tertiary**: content, labels and inactive controls, meta and placeholders. Tertiary (#9d9da3) is the lowest text tone allowed.

### Named Rules
**The One Yellow Rule.** #ffd60a marks only the current selection and the single primary action on screen: Swap in edit mode, Done in result mode (the Swap bar is hidden while a result is shown). Secondary actions are plain or graphite buttons, never yellow. Yellow also carries live state that belongs to the selection or the action: keyboard focus ring, progress fill, checked switch, the current step, dropzone hover.

**The Graphite Thumb Rule.** Active segments and tabs are a lighter graphite thumb (`graphite-4`), not yellow. Choosing an option is not a selection of content.

## Typography

**Display Font:** none; the system UI face throughout (-apple-system / SF Pro Text, Helvetica Neue fallback)
**Body Font:** same
**Label/Mono Font:** same, with `font-variant-numeric: tabular-nums` for numbers

**Character:** Native Mac text: small, even, antialiased. Hierarchy comes from weight and tone, not size jumps.

### Hierarchy
- **Headline** (700, 22px, -.01em): page titles (Library, Models, System). The first-run sheet title uses 600 at 20px.
- **Title** (600, 17px): empty-state and drop-zone headings.
- **Body Strong** (600, 13px): inspector section heads, panel heads, list-row titles, brand (14px).
- **Body** (400, 13px, 1.45): everything else; controls use 500. Prose blocks cap at 72ch.
- **Label** (400, 12px, tabular): sub-text, meta, time readouts, hints, estimates.
- **Micro** (500-600, 11px): chips, video tags (Before/After), duration badges, progress-step names.

### Named Rules
**The Tabular Rule.** Every number that changes (time, size, %, score, progress) uses tabular numerals.

## Layout

Three fixed bands and a side inspector. Title bar 48 px (brand left, centred tab control, engine pill right; draggable). Create view: a stage column (tool row min 46 px, black stage with 20 px padding, timeline band min 64 px) beside an inspector 340 px wide (300 px under 1100 px). The inspector scrolls; its Swap / progress footer is pinned. Inspector sections pad 16 px with 10 px internal gaps, separated by hairlines.

Pages (Library, Models, System) centre at max 1120 px (narrow 760 px) with 28/32/48 px padding; Library is an auto-fill grid of 240 px minimum tiles with 18 px gaps.

Responsive: under 1240 px the tool-row labels, meta and the "Marked" badge collapse; buttons go icon-only and keep their name in `aria-label`. Supported down to a 1000 px window. Spacing steps are 4/6/8/10/12/16/20/28 px; controls 24 (small), 28, 30 (icon), 40 (big) px tall.

## Elevation & Depth

Flat tonal layering. Depth comes from the graphite ladder plus 1 px ring shadows (`0 0 0 1px` hairline) around viewport, thumbnails, panels and lists. Real shadow is reserved for things that float above the app: sheets, toasts and the compare handle. Overlays on video (hint, busy, tags, track note) are translucent graphite (`rgba(20,20,22,.82)`) with a 10-12 px backdrop blur.

### Shadow Vocabulary
- **Float** (`box-shadow: 0 12px 32px rgba(0,0,0,.45), 0 2px 6px rgba(0,0,0,.3)`): sheet, toast, compare handle knob.
- **Thumb** (`box-shadow: 0 1px 2px rgba(0,0,0,.3)`): active segment and tab thumb, switch knob.
- **Hairline ring** (`box-shadow: 0 0 0 1px rgba(255,255,255,.09)`): panels, lists, thumbnails, viewport, reference image.
- **Selection halo** (`box-shadow: 0 0 0 3px rgba(255,214,10,.16)`): focused fields, chosen provider, current progress step.

### Named Rules
**The Ring Not Border Rule.** Containers get a 1 px ring shadow, not a border and not a drop shadow. Drop shadows are only for things floating over the app.

## Shapes

Soft, Mac-scale corners that grow with the size of the object: chips 5 px, segment thumbs 6 px, controls/inputs/tabs 7 px, segmented tracks 8 px, thumbnails 9 px, big buttons/toasts/wells 10 px, panels 12 px, sheets 16 px, the empty drop zone 18 px. Status, hint and engine pills are fully round. Drop zones are 1.5 px dashed (`rgba(255,255,255,.18)`). Icons are 16 px stroked line SVGs (1.7 stroke, round caps), 14 px in small controls, 22/44 px for empty states.

## Components

### Buttons
- **Shape:** gently rounded (7 px), 28 px tall, 12 px side padding; big 40 px / 10 px radius / 15 px text; small 24 px / 12 px text.
- **Primary (accent):** Selection Yellow with Yellow Ink, 600 weight. At most one per screen. Disabled becomes flat graphite-3 with tertiary text (not faded yellow).
- **Secondary:** graphite-3 fill, hairline-strong border; hover graphite-4.
- **Plain:** transparent, secondary text; hover 7 % white wash. The default for toolbar and result actions.
- **Danger:** plain or secondary with red text.
- **States:** press scales to .98; disabled .4 opacity; focus is the global yellow 2 px outline, 2 px offset.

### Segmented controls and tabs
- Graphite-2 track, 3 px (tabs 2 px) inset, graphite-4 thumb with Thumb shadow on the active item. Expose `aria-pressed` (segments, inside `role=group` with a label) or `aria-current="page"` (tabs).

### Inputs / Fields
- **Style:** graphite-2 fill, hairline border, 7 px radius, 5×9 px padding; selects carry a drawn chevron.
- **Focus:** border goes yellow at 60 %, plus the 3 px Selection halo. The assistant ask bar is a 10 px-radius well that takes the same focus treatment via `:focus-within`.
- **Sliders:** 4 px track filled in secondary text to the value; 16 px white thumb. **Switches:** 30×18, yellow when on.

### Chips, badges, pills
- Chips 11 px on graphite-2 (warn/good tinted). Badges 12 px round on graphite-2 with a green icon. Engine pill: round, hairline border, status dot (green ok, pulsing yellow busy, red bad).

### Panels and lists
- Graphite-1, 12 px radius, hairline ring, 16-18 px padding; list rows separated by hairlines.

### Toasts
- Top-centre, 62 px from the top (just under the title bar), graphite-2, 10 px radius, Float shadow plus a hairline-strong ring. Errors get a red ring and a red "Couldn't do that." lead, `role=alert`; others `role=status` inside a polite live region. Assistant connection errors appear inline in its status line (orange), not as toasts.

### Signature: the stage and timeline
- **Selection lift:** the frame dims 28 %, the selected object gets a white lift-outline with a yellow glow; tap points are yellow (include) or red (exclude) dots with a white ring.
- **Timeline:** 44 px filmstrip at 55 % opacity in a graphite-2 track; the swap range is a 3 px yellow frame with ink grips that dims everything outside it; white 2 px playhead. The track is a focusable `role=slider` moved with ←/→ (Home/End).
- **Compare wipe:** before/after split with a 2 px white line and a 26 px white round knob; a focusable slider, ←/→ in 5 % steps.
- **Progress:** a step route (done steps grey, current step yellow with halo) above a 4 px yellow progress bar, with tabular time lines.

### Motion
- One easing, `cubic-bezier(.16,1,.3,1)`. Colour/hover 150-200 ms; thumb and switch moves 180-250 ms; sheets and toasts rise 12 px with a .98 scale in 450/350 ms; bars fill over 600 ms. `prefers-reduced-motion` collapses all of it.

### Keyboard
- S = Select, E = Exclude, ⌘Z = undo last tap, Space = play (or toggle compare on a result), ←/→ on the timeline and the compare handle.

## Do's and Don'ts

### Do:
- **Do** keep exactly one yellow button on screen: Swap while editing, Done while a result is shown.
- **Do** make secondary actions plain or graphite buttons, with icons and a text label that collapses to icon-only under 1240 px while `aria-label` keeps the name.
- **Do** use tabular numerals for every changing number.
- **Do** separate regions with 1 px hairlines and wrap containers in a 1 px ring shadow.
- **Do** give every segmented control `aria-pressed`, every tab `aria-current="page"`, and every custom drag surface `role=slider` with arrow-key support.
- **Do** send errors to a `role=alert` toast, and show assistant errors inline in its status line.

### Don't:
- **Don't** use yellow for a secondary action, an active segment, decoration or a heading.
- **Don't** add a light theme or a second accent colour.
- **Don't** drop-shadow anything that sits inside the app; shadows are only for sheets, toasts and the compare knob.
- **Don't** use text lighter than Text Tertiary (#9d9da3) on graphite.
- **Don't** replace Mac-standard controls (segmented, switch, slider, popup) with custom inventions.
