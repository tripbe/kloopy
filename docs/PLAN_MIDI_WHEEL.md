# MIDI controls (from a user request)

**Status: built, in 0.9.5 (2027-01-01), experimental.** In the ready-made firmware "MIDI controls" and as a build option, off
by default. How to use it: the "?" on the page "MIDI controls". The messages are in [ARCHITECTURE.md](ARCHITECTURE.md), the
decision in [DECISIONS.md](DECISIONS.md) (27). This file keeps the request, what we found, and [what was tested and is
open](#tests).

| Asked for | In 0.9.5 |
|---|---|
| A wheel sends relative CC, on chosen layers | ✅ |
| Controller, channel, amount per step | ✅ on the page; how far to turn for one step is the wheel's own setting |
| Invert | ✅ per wheel, as for scrolling |
| Buttons that send notes | ✅ and a fixed value, like a switch; gestures, too |
| A+ and Adept | ✅ and the Nano 2. Without a wheel, the ball turns the knobs |
| Opt-in, normal scrolling stays the default | ✅ |
| A ready-made file | ✅ for all three |
| Restored after a flash, warning if it can't be | ✅ |

## The ball turns one knob (0.9.7, in work)

A button picks the knob, the ball turns it: "Ball ↕: Volume" or "Ball ↔: Pan". Pressed, it stays on until the same button
comes again or the layer is left; held and rolled, it ends with the release. Only one is on at a time, the other direction
does nothing (so that Volume can't slip into Pan), and other buttons, such as Mute, go on working. "Ball: Scroll" does the
same for scrolling. The gesture guide says which one is on. It needs no settings memory, and it is part of the option
"MIDI controls". The view "MIDI layer" on the page "MIDI controls" shows a whole layer. LED colours per knob: later.

## The request

A wheel that sends relative MIDI CC on chosen layers, for REAPER with vim-style key sequences, where keys sent by the
trackball can trigger commands or end up in a text field. Opt-in per build, normal scrolling stays the default. Wanted:
controller, channel, steps per notch, invert. Nice to have: buttons that send notes. A+ and Adept.

## Assessment (before it was built)

**Worth doing, as an opt-in build for the A+.** The reasoning in the request holds: a MIDI binding in the host is apart
from its keyboard shortcuts, and turning scroll into CC outside the trackball is a workaround. It also serves other audio
and video programs with MIDI learn. Most of it fits what is there; the risk is the changed USB device, not the code.

| Point in the request | What we found |
|---|---|
| QMK has MIDI | Yes. The A+ firmware builds with `MIDI_ENABLE = yes` beside VIA, about 1.9 KB larger. Not run on a trackball |
| USB room | Fine: MIDI needs two more endpoints, and the RP2040 has enough (the build checks it) |
| VIA keeps working | Expected: Kloopy finds its interface by usage page, not by number. Needs the hand test |
| A+ **and Adept** | The Adept has **no wheel**. There buttons and gestures can send MIDI |
| "Steps per notch" | The A+'s wheels have no notches: they are magnetic and measured finely. The setting is "how far to turn per step", as for the arrow keys today, and can be finer than a notch |
| Invert | Exists per wheel, for all layers |
| Stored with the layer settings | The assignments are, like all keys. The controls themselves need 64 bytes, which only builds with "More settings memory" have |
| Restored across a flash | The assignments are in the backup already, the controls must be added. Kloopy must name them as settings that other firmware can't hold |
| Greyed out without support | Needs something new: all 32 bytes of `VAL_INFO` are taken. A small value for further capabilities (`VAL_CAPS`) is due for the next feature anyway |
| A ready-made `-midi.uf2` | Yes, as a variant of its own. Each variant is built, checked and explained for every release |

### Risks

1. **The USB device changes.** Windows remembers devices by their ids and version, so the MIDI build needs its own device
   version. To test: Windows, macOS and Linux, a KVM switch or dock, waking from sleep, and the way back to normal firmware.
2. **Nobody listens.** If no program has the MIDI port open, the first messages wait in the trackball. QMK gives up after
   100 ms, once, then drops them at once. The pointer could hang for that moment, and a few old steps could arrive when
   the port is opened. To measure; if it can be felt, send without waiting.
3. **Relative isn't one standard.** REAPER's three modes are two's complement (1), offset 64 (2) and sign and magnitude (3).
   Kloopy should offer all three and name them as REAPER does. Its wiki gives slightly different values for modes 1 and 3
   than the usual ones, so test in REAPER.
4. **Upkeep.** One more kind of firmware to test, three files more per release. The other kinds stay as they are.
5. **Incoming MIDI** is not wanted: the trackball should ignore it.

### Other ways

- **Today, without new firmware:** the wheel mode "Custom QMK Keycodes" with F13 to F24, or with Ctrl+Alt+Shift and one of
  them. They type nothing into a text field. Bound to REAPER actions such as "nudge up / down" they may already be enough.
  Not tried: whether REAPER takes F13 to F24 on each system, and reaper-keys leaves them alone.
- **The guide sends the MIDI** from a virtual port on the computer: no USB change, but it must run, it needs new wheel reports
  from the firmware, and Windows is the hard case. Not recommended.
- **The whole trackball as a MIDI device** isn't cheaper for the wheel. Notes on buttons come almost for free with QMK's MIDI
  keycodes, but need names and a place in the Assign pane: a later step.

## How it is built

- **Firmware:** `pk_midi.c`, build option `PK_OPT_MIDI`, which needs "More settings memory". 16 controls of 4 bytes at the end of
  `pk_more_t`; all zero = empty. 32 keycodes, "up" and "down" for each control, work wherever a key does. `VAL_MIDI` reads,
  writes and tests a control, `VAL_CAPS` says that there are any. The USB device has a version of its own (0x0180).
- **Kloopy:** `midi_controls.py`, `panel_midi.py`, `midi_window.py`. The controls are in backups, profiles and the preview; their
  names are only on the computer.
- **The wheels go along (A+):** while a button lets the ball turn a knob, each wheel can turn another one. Stored in the bits
  that a knob's 4 bytes leave unused, so the last 12 free bytes of `pk_more_t` stay free; 0, which older firmware left, means
  that the wheel does what the layer says. `VAL_MIDI` carries them apart from the controls, so an older Kloopy, which
  doesn't know them, can change a knob without losing them.
- **Ready-made firmware:** the variant `midi`, everything in "All features" plus MIDI. The other variants stay without it.
- **The ball** turns knobs through the Drag Action, which is called "MIDI ball" while it does. Turning the ball like a knob
  isn't possible with one sensor ([EXPERIMENTS.md](EXPERIMENTS.md#the-ball-as-a-knob)).

## The page (agreed 2027-01-01)

MIDI gets a page of its own instead of a wheel mode: controls are set up once and then assigned like any other action, per
layer. So the Adept and the Nano 2 can use it too, on buttons and gestures.

- Up to 16 controls. Each has a name (kept by Kloopy), a type, a channel (1 to 16) and a number (0 to 127).
- **Knob:** the encoding, named as in REAPER (Relative 1, 2, 3), or Position (added 2027-01-01 for programs such as LMMS and
  Ardour's MIDI learn, which take a value as the knob's position: the trackball counts 0 to 127), and the amount per step. Gives two actions,
  "Volume ▲" and "Volume ▼"; a wheel shows "Volume ▲▼".
- **Note:** the strength. On while the button is held. One action.
- **Fixed value:** the values for press and release. One action. With both values the 4 bytes are full.
- **Test** sends a control once, so that MIDI learn can catch it.
- Sets for REAPER, Ardour, Qtractor and LMMS add knobs such as Volume and Pan in the form that program reads: REAPER
  Relative 1, Ardour and LMMS Position, Qtractor Relative 2 and no Volume, which would only go up there.
- Limits to tell the user: the trackball only sends and doesn't know where a fader stands.

Screen design (2027-01-01):

- The list of controls, the selected one's details beside it, and the trackball's picture, like the Tap / Hold page. A
  control can be dragged onto the picture; a knob fills both directions of a wheel, and on a button Kloopy asks which one.
- "Save Controls" and "Cancel" of its own, like Tap / Hold. "Save Controls" also writes what waits for "Save on trackball"
  (decided 2027-01-01): wheels, ball and buttons belong to the controls, and one click must do.
- "Amount per step", not "per click": the A+'s wheels have no clicks.
- "Turn it with" always shows what each wheel and each way of the ball turns, and which button starts the ball. The first
  version had only a menu there, which was confusing.
- Two Test buttons, up and down.
- Without MIDI in the firmware the page stays visible, with a hint and a button to the Firmware page.

The wheel mode of the first draft (controller and encoding in the wheel's two key fields) is dropped.

## Tests

All on 2027-01-01. The first four are from a trial build: an A+ on Linux, firmware 0.9 with MIDI switched on, where F13 to F19 on a
wheel sent fixed controllers.

- ✅ The system sees a MIDI device, next to mouse and keyboard; Kloopy still connects and reads the button map.
- ✅ Each wheel step arrives, 65 one way and 63 the other (controller 21, "Relative 2", seen with `aseqdump`).
- ✅ Qtractor 1.7: track panning follows the wheel both ways, with "Delta" ticked. Its steps are fixed at 0.1, and by its
  source the volume would only go up in this mode, so it says nothing about how fine the steps feel.
- ✅ By hand: the pointer stays smooth while nobody reads the MIDI messages; scrolling, drag scroll, gestures and the
  guide work as before; the wheel still sends after plugging in again and after sleep.
- ✅ LMMS 1.2.2, with the real firmware of 2027-01-01 and "Position": its knob follows the wheel both ways to each end. The
  jump on the first turn feels strange; it stays, as the trackball can't know where the knob stands.
- ✅ Windows 11 26H2 (build 26300) with the Adept, built there from 42f3d6d: a PC that knew the trackball without MIDI sets it
  up without an error (device version 0x0180), Kloopy connects, the button map survived the flash. The page's Test and the
  ball (Drag Action, 80 steps both ways) arrive at a MIDI listener. Two programs can have the input open at once there; older
  Windows versions may differ. All tests pass, also at 7b73dae.
- ✅ The same, by hand: rolling up sends 1 and rolling down 127; two programs both get every message; after plugging in again
  the MIDI input is back, Kloopy reconnects in about 8 s and the ball sends again. After a short sleep (9 s, the trackball
  kept its power) an open program goes on receiving.
- ✅ macOS 26.7 on an M1 with an A+, app built there from 7b73dae: after the flash the system lists the trackball as a MIDI
  device and Kloopy connects. 99 steps of "Volume" by hand arrived at a MIDI listener, 1 one way and 127 the other, with no
  stray values. All tests pass.
- ✅ REAPER, tried by hand on Windows 11 with the Adept and on the M1 with the A+ (there the volume, with a wheel). No details
  noted on how fine the steps feel.
- The test on Windows also showed the trap of "Drag Action 2": buttons with it send no MIDI, as the knob is on the first one. Since then
  the ball's keys are called "MIDI ball", and the page says when no button starts it.

- ✅ The MIDI layer, by hand on 2027-01-02 on Linux with the A+: buttons that let the ball turn a knob work well so far.

**Open:**

- The wheels that go along with the ball's knob, on a real A+.
- With two knobs on the ball, a single Pan step slips into Volume at times ([issue 46](https://github.com/tripbe/kloopy/issues/46)).
- Ardour. Its set follows the documentation. In REAPER, other controls than the volume.
- A note and a fixed value, from a button.
- The Nano 2 with MIDI.
- Windows: a longer sleep, a program that stays open while the trackball is unplugged, going back to firmware without MIDI.

## To ask the one who wrote

1. Which trackball and which system?
2. Does the set for REAPER (Relative 1) work, and are the steps fine enough for what the wheel controls?
3. Does it leave reaper-keys alone, as hoped?
