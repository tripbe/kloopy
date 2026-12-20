# Demo profiles

Ready-made profiles that show what Kloopy's firmware can do, for each system and product.
Import one in Kloopy (**Import…**); the preview shows what it changes before anything is
written, and Kloopy backs up your button map first.

| | KDE Plasma 6 | Linux (GNOME) | Windows 11 | macOS |
|---|---|---|---|---|
| A+ | `kde-aplus.json` | `linux-aplus.json` | `windows-aplus.json` | `macos-aplus.json` |
| Adept | `kde-adept.json` | `linux-adept.json` | `windows-adept.json` | `macos-adept.json` |
| Nano 2 | `kde-nano2.json` | `linux-nano2.json` | `windows-nano2.json` | `macos-nano2.json` |

Each also has a `…-per-layer.json` tech demo.

## Everyday profiles (Standard firmware)

A full profile: it replaces the button map, gestures, tap/hold slots, macros and the wheel,
LED and DPI settings.

- **Gestures** (hold the gesture button and flick): → / ← next / previous desktop, ↑
  overview, ↓ show desktop, ↗ new tab, ↖ reopen closed tab, ↘ close tab, ↙ copy the page
  address (a macro). Gesture button: Left Wheel Press (A+), button 3 Top Mid-Left (Adept),
  the button itself on the Nano 2 (click = left click, hold = gestures).
- **Layers** (A+, Adept): 0 Base, 1 Editing (copy, paste, cut, undo, redo), 2 Media. Tap/hold
  slot 2 switches: tap = Editing on/off, double tap = Media on/off, tap then hold = back to
  Base.
- **Tap/hold slots** (A+, Adept): 1 = middle click, hold for Ctrl (Ctrl+click opens a link
  in a new tab, Ctrl+wheel zooms); 2 = the layer switch; 3 = Back, hold for Shift
  (Shift+click selects a range).
- **A+ wheels:** on Editing the right wheel does undo / redo; on Media the left wheel sets
  the volume and the right wheel skips tracks.
- **Macros:** select all + copy; copy the page address.

## Tech demo: gestures per layer

For the firmware with the experimental build option "Gestures per layer". A layer file: it
writes only layers 0 and 4–7. Layer 0 includes its buttons, set to the usual defaults; to
keep your own, untick layer 0 in the import window (then set its gesture cells by hand).
Layer 0 is a layer picker: hold the gesture button and flick
↑ Browsing, → Desktops, ← Media, ↘ Editing (↗ / ↖ go to layers 1 / 2). On layers 4–7 every
direction has its own action, and ↓ goes back to layer 0. The on-screen gesture guide
(`kloopy --hud`) shows each layer's set and name.

## Keyboard layout

Shortcuts are sent as key positions on a US keyboard. On a German or Austrian (QWERTZ)
layout Z and Y are swapped, so Undo and Redo trade places; AZERTY moves more letters.

## Changing them

The files are generated: edit `make_demos.py` and run `python3 examples/demo/make_demos.py`
from the repository root. A test (`kloopy/tests/test_demo_profiles.py`) checks that the
files match the generator, load in Kloopy, fit each system (Cmd on macOS, Ctrl+Y for redo
on Windows) and put no lock screen or close-window action on a gesture.
