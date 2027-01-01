# The on-screen gesture guide

![The gesture guide: the ring at the pointer, the minimal style, and labels with the trackball's buttons beside them](images/hud-demo.gif)

*Rendered from the guide's own drawing code with a simulated A+ (`docs/make_hud_video.py`).*

## Why it exists

With several layers, eight gestures per layer and a few buttons that change meaning per layer,
nobody remembers every mapping. Kloopy's author kept forgetting which flick on which layer
did what, and which shortcut sat behind it. The gesture guide answers that at the moment it
matters: hold the gesture button a moment and a ring at the pointer shows what each
direction does on the layer you're on, and optionally what each button does there.

You don't have to look anything up or open Kloopy. Once the mappings are learned, quick
gestures never show the ring at all (see the delay below).

## What it shows

| Default gestures, rolling East | Layer 0 as a menu | A layer with its buttons |
|---|---|---|
| ![Ring with the default gestures](screenshots/hud-ring.png) | ![Ring where each direction switches to a layer](screenshots/hud-ring-menu.png) | ![Ring for a Browsing layer with the button panel](screenshots/hud-ring-buttons.png) |

- **The ring** has eight labels around the pointer. Each shows the action's name (for example
  "Next Tab") and its keys ("Ctrl+Tab"), or a macro's name. The direction the ball is rolling
  lights up; the one that fired flashes before the ring disappears.
- **The middle** names the active layer, with the names you gave the layers in Kloopy.
- **A button's own text:** give a button a text in Kloopy's Assign pane ("Screenshot", "Copy URL"), and the guide
  shows it for a moment when you press that button, for as long as "Copied" stays. A button with Tap / Hold
  actions can have a text for each. The trackball only says which button it was; the texts stay on this computer
  and are never written to the guide's log.
- **"Copied"** appears for a moment when a gesture or a button really copied something. In the guide's settings you can have it after
  every copy or never, and choose how long it stays. The guide only learns that the clipboard changed, never what is in it.
  It works on KDE Plasma, X11 and Windows; macOS and GNOME on Wayland don't tell programs about a copy.
- **Layer menus:** with the *Gestures per layer* firmware, layer 0 can be a menu: each
  direction switches to a layer ("Browsing", "Desktops", …), and that layer's ring then shows
  its own gestures (`presets/layers/gesture-layers-nano2.json` is an example).
- **The button panel** is optional (View › On-screen Gesture Guide… › button actions). It lists
  what each button does on the active layer, next to the ring. A transparent button shows
  layer 0's action.

It never takes the keyboard focus, lets clicks through, and stays above full-screen windows on
KDE.

On Windows 11 with the A+ (*Gestures per layer* firmware, layer 6 "Media"): the ring while a
gesture is held, with the button panel on its right, above Kloopy and the guide's settings window:

![The gesture guide on Windows 11: ring for the Media layer with the button panel, over Kloopy and the On-screen Gesture Guide settings](images/windows-11-gesture-guide.png)

*Real-hardware screenshot (Windows 11, A+), unlike the offline-preview images in `screenshots/`;
checked for personal data before adding.*

## Using it

- It needs firmware that sends gesture events. They're on by default in Kloopy's firmware;
  ready-made firmware has them in every variant.
- Kloopy starts the guide when it connects to such a trackball, unless you've switched it off.
  You can also run it on its own with `kloopy --hud`, and have it start at login.
- Settings are in Kloopy under **View › On-screen Gesture Guide…**: on/off, start at login,
  **delay** (how long the gesture button must be held before the ring shows; default 250 ms),
  size, placement (at the pointer or in the middle of the screen, and above, below or beside the
  pointer), opacity, the style (a disc behind the labels, pie slices like the wheel on the Gestures
  page, labels only without circles, or minimal: only the action you're flicking towards, big, once the
  ball has moved far enough), the **name in the middle** (the action's full name in the middle of the
  ring: off, so the layer stays there; once the gesture would fire; or, the default, already fainter
  while the ball rolls towards a direction, solid once letting go would carry it out; only the
  middle announces it, the action itself lights up only then), what the boxes **show** (names, icons and names, or icons
  only; see [Icons](#icons)), **long flicks** (the outer ring
  for long flicks always, or only when you get close: the lit direction's field, with its piece of
  the dashed line, fades in once the ball has gone far enough for the short flick; learning and the
  training always show the whole ring), the theme (dark, light, like the desktop, high contrast, the highlight in
  the layer's colour, or your own three colours; Nord, Solarized Dark and Light, Dracula, Breeze
  Dark and Light; and your own theme files, see [Theme files](#theme-files); the window shows a
  preview),
  text size, the shortcut keys under each action on or off, the ring's edge in the layer's colour
  (the A+'s LED colour for that layer; Kloopy's layer colour on the Nano 2 and Adept), and the
  button panel: a list of the layer's buttons (on the A+ with the two wheels' turning too), or a
  picture of the trackball as Kloopy draws it, with that layer's actions and colour.
- While it runs, a tray icon (menu bar on macOS) pauses it, opens its settings or quits it.
  **Pause** lasts until you resume it or the guide starts again: it isn't saved, and the icon
  stays so you can resume it. To switch the guide off for good, untick **Show the guide** in
  its settings. The tray icon
  shows the active layer ("L1" in the layer's colour, the name in its tooltip), read with each
  lease renewal, so up to 4 seconds after a layer switch, and at once when a gesture starts.
- If the ring didn't show, switch on **Write a debug log** in its settings (or start it with
  `KLOOPY_DEBUG=1`): `hud.log` in Kloopy's settings folder then has one line per gesture saying
  why, for example "Gesture of 180 ms, direction 2: ring not shown (ended before the 250 ms
  delay)". Otherwise the guide logs nothing but warnings.

How the window is placed depends on the system:

| System | How |
|---|---|
| KDE Plasma, Wayland | layer-shell overlay; a KWin script (kept loaded) reports the pointer position. In the AppImage, whose Qt lacks layer-shell, the guide runs through XWayland instead. |
| X11, other Wayland desktops | an always-on-top tool window |
| Windows | an always-on-top tool window that doesn't activate |
| macOS | an accessory app (no Dock icon, never takes focus) with a window that stays visible while other apps are active |

## Icons

With **Show: Icons and names** or **Icons only** the ring has an icon for each action that has
one; an action without an icon keeps its name, and the full name in the middle works with all
three (with icons only, the settings window recommends it when it is off). The long flicks in
the outer ring get their icons the same way, upright in the band. A layer switch shows only an
icon you chose for it; without one it keeps the layer's name.

- **Actions:** Kloopy's own one-colour icons for common actions (copy, paste, undo, desktops,
  tabs, windows, tiling, media, volume, zoom, search, lock, screenshot, arrow and page keys), in the
  theme's text colour, in the lit text colour when lit. There are 172 to choose from, with a search
  field; the words they are found by are in `icon_words.py`. They come from Tabler Icons (MIT).
- **Programs:** a macro made with "Open a program" shows the program's own icon from this
  computer (Linux: the icon theme, KDE's or GTK's, else Breeze, hicolor and Adwaita; Windows and
  macOS: the icon the system shows for the program). Kloopy ships no program logos.
- **Your own choice:** a click on the icon beside a direction on the Gestures page, or **Icon…** next to the action's
  name in the Assign pane, picks one of
  Kloopy's icons, a program on this computer or a picture of your own, for every layer or only this one, like the name.
  The icon of a macro, a Tap / Hold slot or a layer switch counts on every layer, but only on its own trackball.
  It is kept in `action_icons.json` in Kloopy's settings folder, as an id (`kloopy:copy`, or
  `app:` and the program's name in the system's list), never as a path. A program that isn't
  installed any more counts as no choice. The file says which programs are installed, so it
  isn't in profiles, backups or logs.

- **Pictures of your own:** **Icon… › Add Picture…** takes a PNG, JPEG, ICO or SVG file. Kloopy
  reads it once and keeps a square PNG of at most 192 pixels in `icons/` in its settings
  folder, without anything else that was in the file (such as where a photo was taken). The
  guide reads only that copy. Pictures keep their colours, so a black one is hard to see on a
  dark ring. SVG files that refer to other files are refused. **Delete Picture…** removes one;
  actions that used it are automatic again. Pictures aren't in profiles or backups.

Icons are read in the background and kept in memory, so the ring never waits for them; until
an icon is there, and for one that is damaged or larger than 512 KB, the name shows. The
settings window's preview shows "Example: Launcher" with programs found on this computer.

## Theme files

A theme is a small JSON file with values only: a name, colours and a few numbers. It can't
hold code, pictures, paths or links, so a theme from anyone is safe to import. **Edit a Copy…**
under the theme makes one from any theme (Kloopy's own ones can't be changed, only copied),
**Import…** and **Export…** read and write the files, **Delete** removes one of yours after
asking. Your themes are in Kloopy's settings folder under `themes/`.

```json
{
  "kloopy_theme": 1,
  "name": "Nord",
  "colors": {
    "back": "#2e3440",
    "text": "#eceff4",
    "accent": "#88c0d0",
    "box": "#434c5e",
    "lit_text": "#2e3440"
  },
  "corner": 33,
  "font": "Noto Sans"
}
```

| Key | What | Values |
|---|---|---|
| `kloopy_theme` | the format, required | `1` (a higher number: "made for a newer Kloopy") |
| `name` | shown in the list, required | 1–40 characters of plain text |
| `colors.back`, `.text`, `.accent` | the background, the text, the highlight; required | `#rrggbb` |
| `colors.box` | boxes and slices | `#rrggbb` |
| `colors.edge` | edge lines | `#rrggbb` |
| `colors.line` | the ball's line and dot | `#rrggbb` |
| `colors.lit_text` | the text on the lit box | `#rrggbb` |
| `back_alpha` | how solid the disc is; 0 leaves only the edge and the lines, boxes keep a background of their own | 0–100 (percent) |
| `box_alpha` | how solid the boxes and slices are (also without `box`); on a disc under half solid they are otherwise as solid as the button panel | 30–100 (percent) |
| `corner` | the boxes' corner radius | 0–50 (percent of their height) |
| `line_width` | the ball's line | 1–8 (pixels) |
| `edge_width` | every edge line; 0 for none | 0–6 (pixels) |
| `font` | a font family; one that isn't installed gives the system's font | up to 64 characters |

Everything but the three required colours may be left out; it is then worked out from them
as for the built-in themes, so three colours make a complete theme. Numbers outside their range
are moved to its edge. A file is refused as a whole, with a message saying why, if a known key
has a wrong value, the file is larger than 8 KB, isn't UTF-8 (or starts with a byte order mark),
has a key twice, or holds NaN or infinity. Keys this Kloopy doesn't know are left out, so a
theme made for a later Kloopy still loads. The editor warns when text is hard to read on its
background (below 4.5:1, lit text below 3:1) and offers to fix it; with a disc under half solid
it says instead that the desktop behind the ring decides.

In `hud.json` a theme file is stored as `"theme_file": "<id>"` next to `"theme": "dark"`, so a
Kloopy without theme files shows Dark and keeps the choice. A theme file that was deleted or is
damaged shows Dark too, and works again once it is back.

## Esc closes the ring held open (KDE Plasma on Wayland, macOS, Windows)

With gestures without a held button (Gestures on / off, or Learn gestures from the tray), the
ring stays open. **Esc** then switches those gestures off on the trackball and closes the ring;
hiding the ring alone wouldn't stop the ball from making gestures. If the trackball doesn't
take it, the ring says so and stays, and other programs get Esc back. Setting: **Esc closes the ring held open**, on by default.

The ring held open stays fully visible for as long as it is on, and with Esc taken it says
"Esc to end" under the layer. Any trackball button ends learning and practice; it ends Gestures
on / off only with that setting in Kloopy, and not on a layer that makes the gestures itself (its
buttons keep working). With the setting the line says "Any button to end" (Esc works too). **Fade the ring held open while the ball
rests** (off by default) turns it see-through after 2 seconds without movement, to 55 %, so it
is still plainly on; the next movement brings it back at once.

- Esc is taken only while that ring is on the screen, never while the gesture button is held,
  and only plain Esc. While it is taken, other programs don't get Esc.
- The ring never takes the keyboard. On KDE, a small KWin script holds Esc as a session shortcut, which
  is never written to the shortcut settings (kglobalshortcutsrc). The guide unloads the script
  when the ring closes, the trackball is unplugged, the guide is paused (also by Kloopy's
  training, which uses Esc itself) or quits.
- If the guide crashes, the script notices within half a second (it asks D-Bus whether the
  guide is still there) and gives Esc back; in any case after 90 seconds unless the guide
  renews it. A KWin restart drops it too; if the ring is still open then, the guide takes
  Esc again as soon as KWin is back.
- On macOS and Windows it is a hot key, which needs no permission. The system gives Esc back when the guide
  ends, also after a crash. If another program has reserved Esc, the ring doesn't offer it.
- It needs firmware that can switch the gestures off from the computer. Elsewhere (X11,
  GNOME) the setting isn't offered yet.

### Number keys choose the layer

**Number keys choose the layer while the ring is held open** (off by default, next to the Esc
setting, and independent of it): while a ring held open is on the screen, the keys 0 to 7 switch
that trackball to layer 0 to 7, at runtime like a switch by program (nothing is stored on the
trackball). Only the layers that trackball has get a key; the other digits stay with the other
programs, and so do Ctrl+1, Alt+1 and every other digit with a modifier. While that ring is open,
other programs don't get these numbers.

- The ring then closes and the ball moves the pointer again: the trackball ends gestures without
  a held button whenever the computer switches its layer. It stays open, with the new layer's
  gestures, when that layer makes the gestures itself (a layer with ball gestures).
- A layer chosen with a key counts as chosen by hand: switching by program doesn't take it back;
  the next program that has a rule applies as usual.
- The keys are taken and given back exactly like Esc (when the ring closes, on pause, when another
  trackball's gesture takes the ring, when the guide quits or crashes). When the ring of a
  trackball with fewer layers takes over, fewer keys are taken.
- Which keys: on Windows and macOS the top row's keys by position (on a French keyboard the key
  with 1 on it, pressed without Shift) and the number pad's (on Windows with Num Lock on). On KDE
  the keys are the ones that type 0 to 7 without Shift; on keyboards where digits need Shift
  (French) and on the number pad this isn't tried yet.

## A layer for the app in front (experimental, KDE Plasma on Wayland, macOS and Windows)

The guide can switch the trackball to a layer when another app comes to the front: for
example the Media layer for VLC and a layer with copy and paste for Konsole. The rules are in
`app_layers.json` in Kloopy's settings folder; without that file nothing changes:

```json
{
  "apps": {"vlc": "Media", "org.kde.konsole": 2},
  "otherwise": 0
}
```

- **apps:** the app's id and its layer: a number (0–31), or the layer's name as given in
  Kloopy, which each trackball looks up in its own names (Media can be layer 3 on a Nano 2
  and layer 6 on an A+; a trackball without a layer of that name is left alone). The id is the window's *desktop file name*
  (`org.kde.konsole`) or its *window class* (`vlc`), in any case. System Settings › Window
  Management › Window Rules › Add New… › Detect Window Properties shows both for a window you
  click. On macOS it is the app's bundle id (`com.apple.Safari`) or its file name (`safari`).
  On Windows it is the name of the program's file without `.exe` (`vlc`), with `_` for spaces and brackets. The Task
  Manager shows it (right-click the program › Go to details).
- **otherwise:** the layer for an app without a rule, `null` to leave the layer as it is. The
  guide only goes back if it had switched the layer itself: a layer you chose with a button
  stays until the next app that has a rule.
- **delay_ms** (300, 0–3000): a program must stay in front this long before the guide
  switches, going back included, so passing it with Alt+Tab switches nothing.
- **message** (on): the layer's name briefly, like a layer message, after the guide switched
  by itself (only one message, also with layer messages on).
- **ask** (off): ask first, "Switch to Media?" with a **Switch** button just above the pointer.
  It never takes the keyboard from the program in front. Ignoring it for 4 seconds, or a
  click beside the button, means no, and that program isn't asked about again until it comes
  to the front anew. Another program takes the question away. Going back to *otherwise* is
  never asked, since the guide made the switch. Several trackballs get one question.
- It never switches during a gesture (it waits until the gesture is over), nor to a layer
  the trackball doesn't have. It needs firmware that can switch layers from the computer.
  The switch is not stored on the trackball.
- A small KWin script tells the guide which app is in front. It sends only the window's
  class and desktop file name, never its title, and the guide never logs them. The script
  is loaded only while there are rules, and removed when the guide quits. Windows calls the guide when another
  program comes to the front; the taskbar, the Start menu and Alt+Tab don't count as programs.

The guide reads the file again when it changes, also when it is edited in place. On KDE, if
KWin is restarted, the guide loads its script again as soon as KWin is back; if KWin doesn't
take it (or the guide couldn't start watching), it tries again every few seconds. Kloopy's page
"Layers for programs" can show whether it works: the guide writes "on", "retrying" or "off" to a
small file in its private run folder (`hud_status.json`, no program names).

### Safe shortcuts in a terminal

**Send safe shortcuts while a terminal is in front** (`safe_keys`, off by default; needs firmware 0.9
built with the option "Safe shortcuts in a terminal", which the ready-made firmware doesn't have) changes what the trackball
sends then, on every layer: Ctrl+C and Ctrl+V become Ctrl+Shift+C and Ctrl+Shift+V (Cmd+C and Cmd+V on macOS), and
Ctrl+X, Z, D, S and W aren't sent. The guide says so briefly ("Ctrl+X isn't sent in a terminal").

- It counts for buttons, gestures, long flicks, Tap / Hold slots, wheels and drag actions; not for macros, and never for
  the keyboard, which Kloopy doesn't see.
- It starts as soon as the guide hears that a terminal came to the front, without `delay_ms`. A key pressed in that very
  moment can still get through.
- Kloopy knows the usual terminals; `terminals` holds the ids of others. A terminal inside an editor can't be told from
  the editor. Some terminals have other keys for copying (xterm, older Windows consoles): there nothing is copied, but
  nothing is stopped either.
- The guide gives the trackball the list of keys, as they are on this computer's keyboard layout, for 10 seconds at a time.
  Nothing is stored. If the guide ends or crashes, every key is itself again.

**Without the guide:** the background process also runs when the guide itself is switched off
but switching layers by program is on. It then shows no ring and no "Copied", asks the
trackballs for no gesture events, and reads the active layer when it needs it. The message after
a switch and the question before one still show if they are on, because they belong to the
switching. The tray texts then say "switching layers by program". With both off, the process
releases the trackballs and quits, tray icon included; at login it doesn't start.

## The background process

The guide is a separate, small process. It talks to each trackball over the same USB raw HID
channel Kloopy uses, and spends almost all of its time asleep.

1. **Event lease.** The trackball sends gesture events only while a program holds a *lease*.
   The guide asks for a 10-second lease and renews it every 4 seconds. If the guide crashes or
   is closed, the lease runs out and the trackball stops sending within 10 seconds. Nothing is
   stored on the trackball.
2. **One reader thread per trackball.** Each thread owns its trackball and blocks until a
   report arrives (on Linux it waits on the hidraw device; on Windows and macOS hidapi reads
   with a 2-second cap, 0.2 seconds while switching by program is on or a ring is held open).
   It also renews the lease, and it runs the guide's commands for that trackball (a switch by
   program, gestures off with Esc, the tray's layer and learn entries) on its own connection:
   one connection per trackball. The window's thread never talks to the trackball itself, so
   a slow USB reply can't make the ring stutter.
3. **Events.** The firmware sends START (with the layer and the flick distance), MOVE while
   the ball rolls (with the direction it would fire), and END with the direction that fired. The reader passes them on to the
   window's thread, which shows the ring after the delay, moves the highlight and flashes the
   result.
4. **Labels.** The labels come from the trackball's button map, gestures and macro names.
   They're read at a gesture's start when Kloopy has said it wrote to the trackball (a
   "refresh" message to the guide) or when they are older than a minute (changes made by other
   programs), after START is passed on so the ring isn't held up, and again after a trackball
   is reconnected.
5. **Hot-plugging.** Every 5 seconds the guide looks for newly connected trackballs and starts
   a reader for each. An unplugged one is noticed right away by its reader, whose read fails.
6. **Quitting.** Signals (Ctrl+C, logout) wake the main thread through a wake-up socket
   instead of a timer.

### What it costs

Idle, with the trackballs untouched. Before: the earlier version, which checked every 50 ms.
After: the reader threads.

| System | CPU before → after | Wakeups per second before → after | Memory before → after |
|---|---|---|---|
| Linux, KDE (A+ and Nano 2) | 1.5% → 0.03% | 338 → 1.9 | 90 → 76 MB |
| macOS 11, Intel 2014 (Adept) | 0.6–0.9% → 0.13% | 27 → 0.8 | 75 → 57 MB* |
| Windows 11 (A+) | 0.34–0.57% → 0.10% | 76 → 4.5–7.9 | 66 → 48 MB |

\* After was measured from source, not the installed app.

The remaining wakeups are the lease renewals, about one per second per trackball. Most of the
memory is Qt and Python. Measuring method and details: [hud-performance.md](hud-performance.md).
