# Plan: the wheel sends MIDI (user request)

**Status: being built for 0.9.5, with a page of its own.** Noted 2027-01-01. Nothing is built into Kloopy; a trial build
works on an A+ under Linux ([below](#the-trial-2027-01-01)).

## The request

A wheel that sends relative MIDI CC on chosen layers, for REAPER with vim-style key sequences, where keys sent by the
trackball can trigger commands or end up in a text field. Opt-in per build, normal scrolling stays the default. Wanted:
controller, channel, steps per notch, invert. Nice to have: buttons that send notes. A+ and Adept.

## Assessment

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

## Steps

Each one ends with a decision to go on.

**0. Try it (small).** A private A+ build: MIDI on, one layer whose wheel sends a fixed CC. The one who asked and we try it.
Goes on only if VIA, the pointer, the wheels and the gesture guide work as before on all three systems, REAPER follows
in both directions, and nothing hangs with the port closed.

**1. Firmware (medium).** Build option `PK_OPT_MIDI` (off), which needs "More settings memory". 16 controls of 4 bytes at the
end of `pk_more_t` (64 of its 76 free bytes): type and channel, number, value or step, encoding. All zero = empty. 32 new
keycodes, "up" and "down" for each control; they work wherever a key does (buttons, wheels, gestures, tap / hold). `VAL_MIDI`
to read, write and test one control; `VAL_CAPS` with the capability bit. Own device version. Host tests for the three
encodings, press and release, empty and invalid controls, and both builds.

**2. Kloopy (medium to large).** The page "MIDI controls" (below) and a group of the same name in the Assign pane. The controls belong in backups, profiles, the preview and the list of settings a firmware can't hold. Simulated
trackball and tests. Help text with the REAPER steps (MIDI learn, which relative mode).

**3. Ready-made firmware (small).** A variant "MIDI (experimental)" of its own, next to the existing ones, which stay without
MIDI (decided 2027-01-01). For the A+, the Adept and the Nano 2: everything in "All features", as MIDI needs "More settings
memory" anyway, plus MIDI. So nobody needs a build environment, and whoever has "All features" keeps all settings.

**4. Perhaps later.** The ball as CC while a key is held ([The ball as a knob](EXPERIMENTS.md#the-ball-as-a-knob)).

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
- Sets for REAPER, Ardour and Qtractor add the knobs Volume, Pan and Scrub in the encoding that program reads. Qtractor:
  Relative 2, and no Volume, which would only go up there.
- Limits to tell the user: the trackball only sends and doesn't know where a fader stands.

Screen design (2027-01-01, by mock-up, on the local branch `ui-midi-design`):

- The list of controls, the selected one's details beside it, and the trackball's picture, like the Tap / Hold page. A
  control can be dragged onto the picture; a knob fills both directions of a wheel, and on a button Kloopy asks which one.
- "Save Controls" and "Cancel" of its own, like Tap / Hold. "Save Controls" also writes what waits for "Save on trackball"
  (decided 2027-01-01): wheels, ball and buttons belong to the controls, and one click must do.
- "Amount per step", not "per click": the A+'s wheels have no clicks.
- To confirm: one Test button that sends up and then down, or two buttons.
- Without MIDI in the firmware the page stays visible, with a hint and a button to the Firmware page.

The wheel mode of the first draft (controller and encoding in the wheel's two key fields) is dropped.

## The trial (2027-01-01)

A+ on Linux, firmware 0.9 with MIDI switched on. F13 to F18 on a wheel send controllers 20 to 22 in the three relative
encodings, F19 a note. It is on a local branch, not in any release.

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
- The test on Windows also showed the trap of "Drag Action 2": buttons with it send no MIDI, as the knob is on the first one. Since then
  the ball's keys are called "MIDI ball", and the page says when no button starts it.
- Open: the note, REAPER, the Nano 2, the ball on Linux, a music program on macOS; on Windows also a longer sleep, a
  program that stays open while the trackball is unplugged, and going back to firmware without MIDI.

## When

0.9.5 (decided 2027-01-01), before the 1.0 beta. It goes well with "Layers for programs": REAPER in front, MIDI layer on.

## To ask the one who wrote

1. Which trackball: A+ or Adept? (The Adept has no wheel.)
2. Which system, and is REAPER's relative mode 1, 2 or 3 in use already?
3. What should the wheel control (a fader, a plug-in parameter, zoom, scrubbing)? That decides how fine the steps must be.
4. Would F13 to F24 do for now?
5. Would they test a trial build, with the button map and macros backed up first?
