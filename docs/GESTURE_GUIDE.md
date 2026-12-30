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
- **"Copied"** appears for a moment when a gesture really copied something. In the guide's settings you can have it after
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
  middle announces it, the action itself lights up only then), the theme (dark, light, like the desktop, high contrast, the highlight in
  the layer's colour, or your own three colours; the window shows a preview),
  text size, the shortcut keys under each action on or off, the ring's edge in the layer's colour
  (the A+'s LED colour for that layer; Kloopy's layer colour on the Nano 2 and Adept), and the
  button panel: a list of the layer's buttons (on the A+ with the two wheels' turning too), or a
  picture of the trackball as Kloopy draws it, with that layer's actions and colour.
- While it runs, a tray icon (menu bar on macOS) pauses it, opens its settings or quits it. It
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

## The background process

The guide is a separate, small process. It talks to each trackball over the same USB raw HID
channel Kloopy uses, and spends almost all of its time asleep.

1. **Event lease.** The trackball sends gesture events only while a program holds a *lease*.
   The guide asks for a 10-second lease and renews it every 4 seconds. If the guide crashes or
   is closed, the lease runs out and the trackball stops sending within 10 seconds. Nothing is
   stored on the trackball.
2. **One reader thread per trackball.** Each thread owns its trackball and blocks until a
   report arrives (on Linux it waits on the hidraw device; on Windows and macOS hidapi reads
   with a 2-second cap). It also renews the lease. The window's thread never talks to the
   trackball itself, so a slow USB reply can't make the ring stutter.
3. **Events.** The firmware sends START (with the layer and the flick distance), MOVE while
   the ball rolls (with the direction it would fire), and END with the direction that fired. The reader passes them on to the
   window's thread, which shows the ring after the delay, moves the highlight and flashes the
   result.
4. **Labels.** The labels come from the trackball's button map, gestures and macro names.
   They're read when a gesture starts (if older than 2 seconds), after START is passed on so
   the ring isn't held up, and again after a trackball is reconnected.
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
