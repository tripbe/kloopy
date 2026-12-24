# App layers

One layer per program (VLC, Kdenlive, …) for each system and trackball. In Kloopy: **Import…**,
pick the file under "Apps", choose the layer it should go to. Only that layer changes, and the
button map is backed up first. Then put "Switch to layer" or "Toggle layer" on a base-layer button,
gesture or tap/hold slot to get there.

| App | Linux | Windows | macOS | Trackballs |
|---|---|---|---|---|
| VLC | `vlc-linux-*.json` | `vlc-windows-*.json` | `vlc-macos-*.json` | A+, Adept, Nano 2 |
| Kdenlive | `kdenlive-linux-*.json` | `kdenlive-windows-*.json` | `kdenlive-macos-*.json` | A+, Adept, Nano 2 |

VLC: keys checked against VLC 3.0.23 (vlcrc on Linux, the source defaults for Windows and macOS); nothing
tried on a trackball yet.

Kdenlive: keys read from the 26.12.0 source (Ctrl there is Command on macOS), not tried in the program
or on a trackball. Undo is Ctrl+Z (Command+Z): on a German (QWERTZ) layout the trackball sends
Ctrl+Y instead, so put Y on that button there.

No shortcut was read from a manual. `checked` in `make_apps.py` says per app and system whether it
came from the program or its source code.

On the Adept (no wheels) button 2 goes back to layer 0, so "previous" is left out, and Kdenlive has
Undo on button 6. On the Nano 2 the actions are on the gestures: hold the button and flick (↓ = back to
layer 0). That needs the experimental build option "Gestures per layer".

VLC also has `vlc-<system>-aplus-gestures.json` and `…-adept-gestures.json` for the "Gestures per
layer" build: buttons and wheels as above plus the Nano 2's flicks. The gesture button stays free (#7 on
the A+, #3 on the Adept, where play / pause is flick ↑) and flick ↓ goes back to layer 0.

## Adding an app

The JSON files are generated. Edit the `APPS` table in `make_apps.py`, then from the repository root:

```bash
python3 presets/apps/make_apps.py
cd kloopy && python3 -m kloopy.collection build   # the list in the Import window
QT_QPA_PLATFORM=offscreen python3 -m unittest tests/test_app_presets.py
bin/kloopy --offline --device aplus      # Import… → the file, without a trackball
```

An app has its shortcuts per system (action → keys) and a placement per trackball (button →
action). `vlc-linux-aplus.json` is the sample; all files are named `<app>-<system>-<trackball>.json`.

Rules:

1. **Default shortcuts only, and checked.** Read them from the program itself (its shortcut
   settings or config file), its source code or its official manual, not from memory, and write the version and
   source into `checked`. A system nobody has checked stays "to do". Never copy the Linux keys to macOS.
2. **Same action in the same place** on every system, and across similar apps (play / pause is
   button 3 in every media and video app).
3. **Keep left and right click**, and always leave a way back to layer 0 (`BACK`; the test checks it).
4. **No risky keys** on a single press: quit, delete, close without saving, render, lock screen.
5. **Keyboard layout:** keys are sent as on a US keyboard. Avoid Y, Z and punctuation where there is a
   choice (German QWERTZ swaps Y and Z); otherwise say so in the notes.
6. Wheels turn quickly: only actions that can repeat (seek, volume, zoom, frame step, timeline).
7. A shortcut that is unset by default (common in Kdenlive) can't be used without telling
   the user to set it. Prefer another action.
8. The Nano 2 has one button, so it needs a gestures-per-layer file (see `../demo/make_demos.py`).

Update the table above with what was checked and what was tried on a real trackball. Ask before
writing to a trackball and before pushing. No personal data or local paths in the files.

## Open points

- **Names:** each file names its keys for its own layer (`action_names` inside the layer entry, at
  most 24 characters). Importing a layer replaces that layer's own names.
- **Switching by itself** when the program gets the focus doesn't exist in Kloopy.
