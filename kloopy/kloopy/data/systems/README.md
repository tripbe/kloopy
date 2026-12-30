# System files

One file per system: which keys do what there. Kloopy uses them to convert a setup to another system and to start
programs. They are checked by `system_files.py`; a file with a mistake is refused as a whole.

| Field | Meaning |
|---|---|
| `kloopy_system` | The format, `1` |
| `name` | What Kloopy shows. It is also stored in presets, so don't change it in Kloopy's own files |
| `launcher` | How the system starts a program by name: `label` (shown), `keys`, and `wait_ms`, how long it takes to open |
| `shortcuts` | An action and its keys. With several, separated by spaces, the first is used and the others are recognised. Leave out what the system doesn't have |
| `instead` | For an action the system doesn't have: what to offer. It is never used without asking |

The names of the actions are in `ACTION_NAMES` in `convert_system.py`. Keys are written as in QMK: `LCTL(KC_C)`. Only
plain keys with Ctrl, Shift, Alt or Meta are allowed: no macros, no layers, nothing that restarts the trackball.

Good to know: Win+Alt+Up and Win+Alt+Down (top and bottom half) don't exist on Windows 10. Win+Down first restores a
maximized window and minimizes it the second time.
