# Plan: small circles with the ball turn something up and down

**Status: planned for 0.9.5, first as a trial.** Noted 2027-01-01. Step 1, the recognition, is done (`firmware/common/pk_circle.c`);
the trial firmware is built, and not tried by hand yet. Why twisting the ball can't work, and the first thoughts:
[The ball as a knob](EXPERIMENTS.md#the-ball-as-a-knob).

## What it does

While a button is held, the ball is rolled in small circles: clockwise is up, anticlockwise is down, as on the wheel of an
old iPod. The pointer stays where it is. Each step taps one of two keys: volume, zoom, undo and redo, or a MIDI control
("Volume ▲▼"). So the Adept and the Nano 2, which have no wheel, get a knob.

## How it recognises a circle

1. Add up the movement until it is long enough to have a direction (a few dozen counts, so that noise and slow starts don't
   count).
2. Compare that direction with the one before, as an angle from -180 to +180 degrees. Add it to a sum.
3. Every so many degrees of the sum is a step up or down. The rest stays for the next one.
4. A straight roll adds nothing. A turn near 180 degrees is a change of direction and not part of a circle: it is left out.
5. Resting for a moment, or letting the button go, sets the sum back to zero.

Integers are enough for this, on the trackball itself. Nothing is stored for it in the trial.

## To find out with the trial

- How many degrees make a good step: 30, 45 or 60? Should faster circles make bigger steps?
- How small can the circles be, at 400 and at 3200 DPI? The length in point 1 may have to follow the DPI.
- Does a first step come soon enough, and do wrong steps happen at the start, at the end or when changing direction?
- Is it pleasant for longer than a minute, for the thumb (Nano 2) and for the fingers (Adept, A+)?
- Is it better than simply rolling up and down while a button is held? That would be much simpler.

## Steps

1. **Recognition with tests (small).** A file of its own in `firmware/common/`, tested on the computer with made-up paths:
   circles of several sizes and speeds, ovals, straight rolls, zigzag, shaking, and noise at rest.
2. **Trial firmware (small).** One new key, "Circles", that sends volume up and down. Tried by hand on all three trackballs.
   Goes on only if it feels right.
3. **Settings (medium).** Which two keys it sends, and the degrees per step. They need 5 bytes; after the MIDI controls 12 are
   left in "More settings memory". Or it uses the drag action's keys and needs none.
4. **Kloopy (medium).** The key in the Assign pane, the settings on the Pointer & Scrolling page, help, backup and profiles.

## To decide after the trial

- One pair of keys for all layers, or one for each?
- Also without holding a button, as "Circles on / off"?
- Does the gesture guide show a small dial while it is on?
