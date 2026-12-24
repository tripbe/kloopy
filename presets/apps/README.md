# App layers

One layer per program (VLC, Kdenlive, …) for each system and trackball. In Kloopy: **Import…**,
pick the file under "Apps", choose the layer it should go to. Only that layer changes, and the
button map is backed up first. Then put "Switch to layer" or "Toggle layer" on a base-layer button,
gesture or tap/hold slot to get there.

| App | Linux | Windows | macOS | Trackballs |
|---|---|---|---|---|
| VLC | `vlc-linux-aplus.json` | `vlc-windows-aplus.json` | `vlc-macos-aplus.json` | A+; Adept, Nano 2 to do |
| Kdenlive | `kdenlive-linux-aplus.json` | `kdenlive-windows-aplus.json` | `kdenlive-macos-aplus.json` | A+; Adept, Nano 2 to do |

VLC: keys checked against VLC 3.0.23 (vlcrc on Linux, the source defaults for Windows and macOS); none
of the three tried on a trackball yet.

Kdenlive: keys read from the 26.12.0 source (Ctrl there is Command on macOS), not tried in the program
or on a trackball. Undo is Ctrl+Z (Command+Z): on a German (QWERTZ) layout the trackball sends
Ctrl+Y instead, so put Y on that button there.

## Adding an app

The JSON files are generated. Edit the `APPS` table in `make_apps.py`, then from the repository root:

```bash
python3 presets/apps/make_apps.py
cd kloopy && QT_QPA_PLATFORM=offscreen python3 -m unittest tests/test_app_presets.py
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

- **Names:** Kloopy's own action names belong to the shortcut, not to the layer. Calling Space
  "Play / Pause" or N "Next" would show that in every other app layer too, so these files carry no
  `action_names`; the picture and the gesture guide show the keys. Names per layer would solve it
  (idea in `docs/TODO.md`).
- **Switching by itself** when the program gets the focus doesn't exist in Kloopy.
