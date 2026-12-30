# Keyboard layouts

One file per layout, for Linux and Windows; the ones ending in `-mac` are for macOS. Kloopy reads all of them at the start, so a new layout needs no code: copy a
file, change it, and run `test_keyboard_files.py`, which compares it with the tables of your Linux computer. The file's
name is kept in profiles and backups, so don't rename one.

| Field | Meaning |
|---|---|
| `name` | What the list in Kloopy shows |
| `plain`, `shift` | What each key types, alone and with Shift: the number row from the key below Esc, then the three letter rows. The key left of Enter on the middle row is the last one of row 3 |
| `iso` | The key beside the left Shift that US keyboards don't have: alone, then with Shift. Empty if it isn't used |
| `altgr`, `altgr_shift` | Characters with AltGr: the character, then the key as named on a US keyboard, or `iso` |
| `dead` | Characters above that wait for the next key. Kloopy types a space after them |
| `printed` | What is printed on a key that has a space in `plain`, only for showing it: the key as named on a US keyboard, then its sign |
| `xkb` | Names on Linux, with the variant in brackets: `de(nodeadkeys)` |
| `windows` | Numbers on Windows, as in the registry: `0407` |
| `mac` | Names on macOS, as in its settings: `German`. On a Mac, AltGr is the right Option key |
| `based_on` | Take everything else from this layout |
| `note` | For readers of the file |

On macOS the key below Esc and the extra key are the other way round for a trackball, as macOS takes it for a US-style
keyboard: the first character of `plain` is the one beside the left Shift of a German Mac (`<`), and `iso` has the one
below Esc (`^`). The test compares the files with `tests/keyboards-mac.txt`, read from macOS itself.

A space in a row means "no character". Leave out a character if

- Linux and Windows have it on different keys, or it is a dead key on only one of them;
- it is a dead ´ or ¨: with a space after it, Linux types ' or " instead. German and French still have them, because
  macros made with Kloopy 0.7 may use them.
