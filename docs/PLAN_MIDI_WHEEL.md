# Plan: the wheel sends MIDI (user request)

**Status: assessed, not decided.** Noted 2027-01-01. Nothing is built into Kloopy; a trial build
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
| A+ **and Adept** | The Adept has **no wheel**. There only buttons (notes) or the ball (drag scroll as CC) could send MIDI |
| "Steps per notch" | The A+'s wheels have no notches: they are magnetic and measured finely. The setting is "how far to turn per step", as for the arrow keys today, and can be finer than a notch |
| Invert | Exists per wheel, for all layers |
| Stored with the layer settings | **Needs no new settings memory.** Each wheel has 4 bytes per layer for its two custom keys, which a MIDI wheel doesn't use: controller, channel, encoding and step size fit in |
| Restored across a flash | Mostly given: the wheel settings are in the backup already. Older firmware reads the new mode as "Inherit" (it keeps only 3 bits), which is harmless, but Kloopy must name it as a setting that gets lost |
| Greyed out without support | Needs something new: all 32 bytes of `VAL_INFO` are taken. A small value for further capabilities (`VAL_CAPS`) is due for the next feature anyway |
| A ready-made `-midi.uf2` | Possible as a variant, later. Each variant is built, checked and explained for every release |

### Risks

1. **The USB device changes.** Windows remembers devices by their ids and version, so the MIDI build needs its own device
   version. To test: Windows, macOS and Linux, a KVM switch or dock, waking from sleep, and the way back to normal firmware.
2. **Nobody listens.** If no program has the MIDI port open, the first messages wait in the trackball. QMK gives up after
   100 ms, once, then drops them at once. The pointer could hang for that moment, and a few old steps could arrive when
   the port is opened. To measure; if it can be felt, send without waiting.
3. **Relative isn't one standard.** REAPER's three modes are two's complement (1), offset 64 (2) and sign and magnitude (3).
   Kloopy should offer all three and name them as REAPER does. Its wiki gives slightly different values for modes 1 and 3
   than the usual ones, so test in REAPER.
4. **Upkeep.** One more kind of firmware to test. Hence off by default and only built by those who want it at first.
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

**1. Firmware (medium).** Build option `PK_OPT_MIDI` (off). Wheel mode 8 "MIDI control"; `pk_clamp_config` must let it
through and turn it into "Disabled" in builds without MIDI. Layout in the two key fields: first = channel (bits 8–11) and
controller (0–6); second = encoding (bits 14–15) and step size. `VAL_CAPS` with the capability bit. Own device version.
Host tests for the step counting, the three encodings, an invalid layout and both builds.

**2. Kloopy (medium).** The mode in the wheel box and on the wheel page, shown only with such firmware; controller,
channel (shown as 1 to 16), encoding, step size. Everything that reads the two fields as keys must know the mode: profiles,
converting to another system, left-handed mirroring, button menu, previews, the list of settings a firmware can't hold.
Simulated trackball and tests. Help text with the REAPER steps (MIDI learn, which relative mode).

**3. Ready-made firmware (small).** A variant "MIDI (experimental)" for the A+, if people ask for it.

**4. Perhaps later.** Notes on buttons (also Adept and Nano 2), the ball as CC while a key is held
([The ball as a knob](EXPERIMENTS.md#the-ball-as-a-knob)).

## The trial (2027-01-01)

A+ on Linux, firmware 0.9 with MIDI switched on. F13 to F18 on a wheel send controllers 20 to 22 in the three relative
encodings, F19 a note. It is on a local branch, not in any release.

- ✅ The system sees a MIDI device, next to mouse and keyboard; Kloopy still connects and reads the button map.
- ✅ Each wheel step arrives, 65 one way and 63 the other (controller 21, "Relative 2", seen with `aseqdump`).
- ✅ Qtractor 1.7: track panning follows the wheel both ways, with "Delta" ticked. Its steps are fixed at 0.1, and by its
  source the volume would only go up in this mode, so it says nothing about how fine the steps feel.
- ✅ By hand: the pointer stays smooth while nobody reads the MIDI messages; scrolling, drag scroll, gestures and the
  guide work as before; the wheel still sends after plugging in again and after sleep.
- Open: controllers 20 and 22, the note, REAPER, Windows, macOS.

## When

Not in 0.9: its firmware is finished and waits for the hand tests. 1.0 beta takes only bug fixes. So step 0 can happen any
time, and the feature comes after 1.0 if the trial is good. It goes well with "Layers for programs": REAPER in front, MIDI
layer on.

## To ask the one who wrote

1. Which trackball: A+ or Adept? (The Adept has no wheel.)
2. Which system, and is REAPER's relative mode 1, 2 or 3 in use already?
3. What should the wheel control (a fader, a plug-in parameter, zoom, scrubbing)? That decides how fine the steps must be.
4. Would F13 to F24 do for now?
5. Would they test a trial build, with the button map and macros backed up first?
