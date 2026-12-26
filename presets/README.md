# Presets

Ready-made macros and tap/hold slots that Kloopy can fetch from here: **Import…** (top bar,
File menu or Ctrl+O; also "Import Presets…" in the Macros and Tap / Hold preset menus). The
window lists this folder by default (the "Kloopy collection") and previews each file.
"Apply to Trackball…" puts a file's presets for your system into the empty macro and
tap/hold slots and saves them (it asks first); "Add to My Presets" keeps the file for the
preset menus ("My Presets"). Nothing is written to a trackball without asking.

| File | What's in it |
|---|---|
| `browser.json` | Reopen closed tab, copy page address; Back/Forward, close-tab and tab-switch slots |
| `editing.json` | Select all + copy, paste as plain text; copy/paste, undo/redo, click-hold-Shift slots |
| `desktop.json` | Region screenshot, clipboard history; overview, virtual desktops, KDE window moving |
| `media-meetings.json` | Mute in Teams, Zoom and Meet; a media remote and a mute slot |

Each preset is marked for the systems it fits (KDE / Linux, Windows, macOS), and the menus
show only the ones for the computer Kloopy runs on. Together a file needs well under 100
bytes of the trackball's ~3.6 KB macro storage. Tap/hold slots need Kloopy's custom
firmware with tap/hold support (the Device page shows whether yours has it).

## Adding a file

Files use the format of the built-in set, `kloopy/kloopy/data/presets.json`; its `about`
list explains every field. In short:

```json
{
  "schema": "kloopy-presets-v1",
  "title": "Shown in the menus",
  "macros": [
    {"name": "Reopen closed tab", "systems": ["KDE / Linux", "Windows"],
     "items": [["key", "LCTL(LSFT(KC_T))"]]}
  ],
  "taphold": [
    {"name": "Middle click, hold for Ctrl", "tap": "MS_BTN3", "hold": "KC_LCTL", "use": true}
  ]
}
```

- Keycodes are QMK expressions as Kloopy shows them (`KC_A`, `LCTL(KC_C)`, `MS_BTN3`,
  `PKC_SNIPER`).
- Prefer key presses over `["text", ...]`: text is typed as on a US keyboard layout, so on
  other layouts some characters come out wrong (German: y and z swap).
- Kloopy profiles (`kloopy-profile-v1`) and VIA `.layout.json` files may go here too; the
  window imports those through the normal profile import.
- After adding or changing a file, run `python -m kloopy.collection build` in `kloopy/`: it writes
  the list the Import window shows (`kloopy/kloopy/data/collection.json`; a test compares it).
  Files with the same name (without the part in brackets) for other systems, trackballs or
  firmware become one entry.
- `kloopy/tests/test_presets_folder.py` checks that every file here loads.

Whole button maps live in the subfolders, which the Import window lists under their own
headings:

- [`layers/`](layers/): `kde-layer-aplus.json` (layer 3 = KDE Plasma shortcuts),
  `windows-layer-aplus.json` (layer 3 = Windows 11 shortcuts), `vim-layer-aplus.json` (a layer
  file, `"scope": "layers"`, made with Export → some layers: importing it changes only layer 4
  and brings its wheel turning and macro along), `media-layer-{aplus,adept,nano2}.json` (layer 5 =
  play, pause and jump; the Nano 2's needs gestures per layer), and the layer pickers for the experimental
  "gestures per layer" firmware (`gesture-layers-nano2.json`, `gesture-layers-windows-aplus.json`).
- [`demo/`](demo/): demo profiles for KDE Plasma, Linux (GNOME), Windows 11 and macOS, for
  each trackball (see its README).

The window previews them and asks which layers to take.
