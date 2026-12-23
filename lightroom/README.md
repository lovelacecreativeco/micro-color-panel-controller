# Micro Color Panel for Lightroom Classic

Use the DaVinci Resolve Micro Color Panel in Lightroom Classic, and change what every
knob, ring, trackball and key does in a visual editor.

```
panel --USB/Bluetooth HID--> bridge (Python) --localhost TCP--> MicroPanel.lrplugin (Lua, Lightroom SDK)
                               |
                               +-- layout editor at http://127.0.0.1:37463
```

The Lightroom SDK has no USB access, so a small background program reads the panel and
the plug-in applies the changes through `LrDevelopController`, `LrSelection` and friends.

## Status

Used with the real panel over USB and Bluetooth in Lightroom Classic 16.1 on Windows 11. Not
tried yet: macOS, and every mask command.

## Install

Needs Lightroom Classic 11 or newer and Python 3.9 or newer.

1. In Lightroom: **File > Plug-in Manager > Add**, and choose `MicroPanel.lrplugin` in this
   folder. Leave it here: the plug-in starts `start-bridge.cmd` next to it.
2. The bridge starts with Lightroom. The first start takes a few seconds and needs internet
   access to install `hidapi` into a private `.venv`. It has no window; the Plug-in Manager
   shows whether it is running and has **Start bridge** and **Stop bridge** buttons.
3. Open the editor from **File > Plug-in Extras > Edit panel layout**.

The panel keeps its normal driver, so Resolve still works. While Resolve is the front
window the bridge ignores the panel, and it lets go of the panel when Lightroom and the
editor are closed. To quit the bridge itself, use
**File > Plug-in Extras > Stop panel bridge**; it stays off until you start it or restart Lightroom.

## First time with the panel

Set these once in the editor's **Settings**:

- **Speeds.** Set knobs, rings and balls to taste. Every assignment also has its own speed.
- **Trackball direction.** Right and up on the ball move right and up on the wheel. Reverse
  or swap the axes if you prefer another feel.
- **Indicator lights.** Only the two shift keys are known. *Indicator lights* steps through
  the others and learns each one when you press the key that is lit.

## Default layout

| Control | Does |
|---|---|
| Trackballs, rings | Color grading wheels: shadows, midtones, highlights; rings set luminance |
| Knobs, left to right | Blacks, Exposure, Whites, Contrast, Texture, Clarity, Vibrance, Shadows, Highlights, Saturation, Temperature, Tint |
| Push a knob | Reset that slider |
| Shift Down (hold) | Everything moves at a fifth of the speed |
| Shift Up (hold) | Second set: tone curve, Dehaze, sharpening, noise, vignette, grain, straighten |
| OFFSET | Rings become Temperature, Tint, Exposure; right ball is the global wheel |
| USER | Color mixer on the first eight knobs; PLAY / WIPE / GRAB STILL pick hue, saturation, luminance |
| LOOP | Knobs adjust the selected mask |

Layers work like this: a held layer wins over a switched-on layer, which wins over Base.
A layer only lists what it changes.

Layouts and settings are JSON files in `~/.micro-panel-lightroom`, with `bridge.log`.

## Troubleshooting

- **Nothing happens.** Open the editor at http://127.0.0.1:37463. The line at the top shows
  whether the panel and Lightroom are connected, and the last error.
- **Is it just the battery?** The level is at the top of the editor and in the Plug-in
  Manager. Lightroom shows a warning at 20, 10 and 5 percent, and says when
  charging is complete.
- **The editor does not open.** Click **Start bridge** in the Plug-in Manager.
- **Movement is jerky over Bluetooth.** Move the panel closer to the computer, or use the
  USB-C cable, which is always the smoothest.
- **Lightroom stays disconnected.** Restart Lightroom.
- **After updating these files**, restart Lightroom, and choose **Stop panel bridge** first.

## Limits

- Lightroom Classic only. The cloud-based Lightroom has no plug-in SDK for this.
- Sliders respond in the Develop module only; that is an SDK rule.
- Paste leaves crop, transform, healing, masks and lens blur alone.
- The SDK cannot report the current before/after view, so if you change it with the
  mouse the before/after keys may need a second press.
- MIDI2LR can stay installed; it uses other ports.

## Development

`python tests/demo.py` runs the editor against a simulated Lightroom, no hardware needed.
Tests (`pip install pytest lupa hidapi`, then `python -m pytest tests`) run the real plug-in
code in Lua 5.1 and replay `data/davinci_interaction_capture.pcapng` through the whole chain.
See [PROTOCOL.md](PROTOCOL.md) for the panel's reports.
