# Experiments

Ideas that are **not planned**: worth keeping with what we already found out, and looked at again
later. Agreed features are in [TODO.md](TODO.md), decisions in [DECISIONS.md](DECISIONS.md).

When an idea is reviewed, it moves to TODO.md, or its status here becomes "dropped" with the
reason, so it isn't worked out twice.

| Idea | Noted | Status |
|---|---|---|
| [Short and long flicks](#short-and-long-flicks) | 2026-12-24 | to review |
| [12 gesture directions](#12-gesture-directions) | 2026-12-24 | to review; short and long flicks look better |
| [Settings in usevia.app](#settings-in-useviaapp) | 2026-12-18 | to review |
| [Ploopy Trackpad (Pavonis)](#ploopy-trackpad-pavonis) | 2026-12-18 | to review |
| [Nano 2: hold still to drag](#nano-2-hold-still-to-drag) | 2026-12-18 | to review |
| [Gesture guide at the pointer on other Linux desktops](#gesture-guide-at-the-pointer-on-other-linux-desktops) | 2026-12-20 | to review |
| [Gesture guide: reduce motion](#gesture-guide-reduce-motion) | 2026-12-20 | to review |
| [8 KB of settings storage](#8-kb-of-settings-storage) | 2026-12-23 | to review |
| [Names for scrolling wheels](#names-for-scrolling-wheels) | 2026-12-24 | to review |
| [Gestures on/off key](#gestures-onoff-key) | 2026-12-26 | to review; first choice of these four |
| [One flick after a tap](#one-flick-after-a-tap) | 2026-12-26 | to review, after the on/off key |
| [Gesture layer: the ball makes gestures](#gesture-layer-the-ball-makes-gestures) | 2026-12-26 | to review, only if the key isn't enough |
| [Flicks without a button](#flicks-without-a-button) | 2026-12-26 | to review; the others look better |
| [Second drag action set, with a pause](#second-drag-action-set-with-a-pause) | 2026-12-26 | to review |

For a new entry, copy this:

```markdown
## Name
**Idea:** one or two sentences.
**Why:** the problem it solves.
**Known so far:** facts and costs, and whether they are measured or estimated.
**Against it:** risks and downsides.
**Cheapest test:** what would settle it with the least work.
**Review when:** the event that makes it worth another look.
```

## Short and long flicks

**Idea:** the same 8 directions, but a long flick does something else than a short one: up to 16
actions per layer.

**Why:** more gestures without narrower angles.

**Known so far** (from the code, nothing built):

- 8 more button-map cells per layer: 8 × 8 layers × 2 bytes = 128 bytes of the macro space (about
  3.5 KB with gestures per layer).
- The firmware caps the measured distance at twice the threshold (`PK_GESTURE_TRAVEL_CAP`), so that
  turning back stays easy. "Long" needs a limit below that, a higher cap, or its own measurement.
- The gesture guide gets the movement while the ball rolls, so it could show when a flick becomes
  long (Kando draws a circle for the flick distance). A direction without a long action should do
  its short one.
- The button map gets wider: flash, backup and restore, and files with 8 gestures must still load.
- Also touched: the picture, the guide's ring, profiles, layer files, presets and their collection.

**Against it:** the distance has to be learned, and a fast short flick can come out long.

**Cheapest test:** no new firmware. Read the gesture events of normal use and see whether short
and long flicks can be told apart; the cap limits what can be seen to twice the threshold.

**Review when:** 8 gestures per layer have been in daily use for a while and aren't enough.

## 12 gesture directions

**Idea:** 12 directions instead of 8.

**Why:** more gestures per layer.

**Known so far** (from the code, nothing built):

- 30° per direction instead of 45°, so 15° of room on each side instead of 22.5°. The diagonals
  move from 45° to 30° and 60°.
- 4 more cells per layer: 4 × 8 layers × 2 bytes = 64 bytes of the macro space.
- The slice count is one number in `pk_gesture_direction`, but "8" is also in the cells, the event
  protocol's directions, the guide's ring, the picture, the 4-way option, profiles and presets.
- The same wider button map as above, and existing files need their directions converted.

**Against it:** more wrong gestures, for fewer extra actions than short and long flicks.

**Cheapest test:** no new firmware. Record the angles of real flicks from the gesture events and
count how many would land in the wrong 30° slice.

**Review when:** short and long flicks are reviewed; take one of the two, not both.

## Settings in usevia.app

**Idea:** change Kloopy's settings in the browser, in VIA's own app.

**Why:** no installation.

**Known so far:** two ways (efforts are estimates).

- **A (preferred): VIA definition files, no fork.** One JSON per trackball (v3
  `menus`) loaded via usevia.app's Design tab; works in Chrome/Edge on any system.
  VIA menu controls send one 1–2 byte value per id, while Kloopy's protocol packs whole
  groups (e.g. all gesture keycodes in `VAL_GESTURES`), so the firmware needs an added
  per-setting value id range on the same custom channel (append only; protocol v1/v2
  unchanged). Only simple controls (sliders, dropdowns, toggles, keycodes, colours);
  no compass, log, build or flash. ~2–3 h. Reference: plodah's `ploopy_viamenus`
  (`via_json/`).
- **B: fork github.com/the-via/app** (TypeScript/React, GPL-3.0) as a separate
  "Kloopy Web" with its own name and look. Days of work, a second UI to maintain,
  upstream merges; still no flashing from the browser.

**Against it:** a second place to keep in step with every new setting, and no flashing there.

**Cheapest test:** check whether current Chrome still runs on macOS 11, then one definition file
with a single slider. In another session: its own branch, and no parallel edits of
`firmware/common/ploopy_kde.c`.

**Review when:** people ask for a way without installing Kloopy.

## Ploopy Trackpad (Pavonis)

**Idea:** build and flash the trackpad's firmware from Build & Flash.

**Why:** one tool for all Ploopy products.

**Known so far** (2026-12-18):

- Its firmware is on Ploopy's QMK branch `multitouch_experiment` (maXTouch "digitizer" driver,
  RP2040, UF2), 1,400+ commits behind `ploopyco/a+`; the stock build has no VIA and a placeholder
  USB ID.
- It could be a product with its own QMK source (`qmk_sources` in `firmware/targets.json`).
- For macOS see grumpyoldman-io/PloopyMcTrack (third party, in testing).

**Against it:** Kloopy's ball features don't apply: in Precision Touchpad mode the pointer and the
gestures are left to the system. A second QMK source has to be kept working.

**Cheapest test:** build the stock firmware from that branch.

**Review when:** its firmware reaches Ploopy's main branch, or someone with a trackpad can test.

## Nano 2: hold still to drag

**Idea:** with "Click / Hold for Gestures" (`PKC_CLICK_GESTURE`), holding the button still for about
0.5 s turns into a held left button.

**Why:** drag and drop works again on a trackball with one button.

**Known so far:** the button itself is done; click and gestures were tested on a Nano 2 on 2026-12-18.

**Against it:** thinking for a moment before a gesture would start a drag instead.

**Cheapest test:** build it behind an option and use it for a week.

**Review when:** drag and drop is missed on the Nano 2.

## Gesture guide at the pointer on other Linux desktops

**Idea:** show the ring at the pointer on GNOME Wayland and on Sway, Hyprland and niri too.

**Why:** GNOME Wayland has no layer-shell, so the window's place there isn't guaranteed.

**Known so far** (from Kando's code, MIT, reviewed 2026-12-20; efforts are estimates):

- GNOME: an optional GNOME Shell extension of our own (pointer position over D-Bus, as Kando's
  `GetWMInfo` with its scaling fix) and a window covering the monitor; 1-2 days.
- Sway / Hyprland / niri: the pointer from a briefly mapped all-edges layer-shell surface (first
  enter event), or `hyprctl -j cursorpos` on Hyprland.

**Against it:** extension APIs change between GNOME versions, so it needs upkeep.

**Cheapest test:** `hyprctl -j cursorpos` on Hyprland; for GNOME a throwaway extension.

**Review when:** someone uses the guide on one of these desktops and can test.

## Gesture guide: reduce motion

**Idea:** a switch that turns the ring's fading off.

**Why:** some people are bothered by motion on the screen.

**Known so far:** the idea is from Kando; small.

**Against it:** one more setting; following the system's own setting may be better.

**Cheapest test:** build it; it's small enough.

**Review when:** someone asks for it, or the guide gets more animation.

## 8 KB of settings storage

**Idea:** make the whole settings storage 8 KB instead of 4 KB (`WEAR_LEVELING_BACKING_SIZE` 16384).

**Why:** more room for macros. More room for our own settings is a separate, agreed plan in
[TODO.md](TODO.md) that stays inside the 4 KB.

**Known so far:** costs 4 KB RAM and 8 KB flash. Macros have about 3.6 KB today (3.5 KB with
gestures per layer).

**Against it:** the storage moves in flash, so everything resets, our settings included. Kloopy
must first learn to back up and restore the custom settings when flashing.

**Cheapest test:** none needed; look at how full the macros of real users are.

**Review when:** macros get tight, or the settings block in TODO.md is enlarged: do both in one
release then, so there is one reset instead of two.

## Names for scrolling wheels

**Idea:** your own names also for A+ wheels that scroll, not only for wheels that use an action.

**Why:** a wheel could say "Timeline" instead of "Scroll ↔".

**Known so far:** names belong to keycodes, and a scrolling wheel has none, so they would need their
own place in the stored names, profiles and layer files.

**Against it:** little gain for a change to the file format.

**Cheapest test:** none.

**Review when:** it is missed in an app preset.

## Gestures on/off key

**Idea:** a key "Gestures on/off". Press it and the ball makes gestures, several in a row, while the
pointer stays still. Press it again and the pointer is back.

**Why:** today each gesture is hold, flick, release. "Volume up" three times takes three rounds.

**Plan** (from the code, nothing built):

- *The key:* one new key, on a button or as an action of the eight tap/hold keys (`pk_taphold.c`),
  for example on a double tap. The other buttons keep their actions.
- *When a gesture fires:* today on release of the gesture button. Here there is no release, so it
  fires when the ball stops briefly after passing the flick distance. This part is new, and the next
  two ideas need it too.
- *Simpler alternative:* fire as soon as the flick distance is reached, then ignore the ball for
  about 300 ms, as [gorlix/my-adept](https://github.com/gorlix/my-adept) does for switching desktops.
  Faster, and the pause may absorb the roll-back, but the direction is decided earlier, so diagonals
  could be less accurate. Compare both with the recording below.
- *Reused:* directions, the 4-way option, the gestures of the layer you're on and the gesture
  guide's events (`pk_gestures.c`, `pk_events.c`).
- *Storage:* none.
- *App:* the key in the action list, shown when a new capability bit says that the firmware has it.
- *Way out:* the same key, and it is always off after plugging in. The LED and the gesture guide show
  that it is on. It could also end by itself after some seconds without a flick.

**Against it:** no pointer while it is on, which is confusing if it was switched on by accident. The
ball often rolls back a little after a flick, and that must not count as a second one; the pause
and the distance have to be tuned on real trackballs.

**Cheapest test:** no new firmware. Record the ball's movement during real flicks and see whether
pauses separate them and how far the ball rolls back.

**Review when:** the next firmware change is planned.

## One flick after a tap

**Idea:** a key "Gesture: next flick". Tap it and let go: the next ball movement is one gesture,
then the pointer is back.

**Why:** a gesture without holding a button, for example on the double tap of a tap/hold key.

**Plan** (nothing built):

- The on/off key, but it ends after one gesture, after about a second without a flick, or when
  another button is pressed. Small once the on/off key exists. No settings storage.

**Against it:** a tap/hold key with a double tap sends its single tap only after the tapping term
(200 ms by default), so it doesn't suit the left click.

**Cheapest test:** the same recording as for the on/off key.

**Review when:** the on/off key is built.

## Gesture layer: the ball makes gestures

**Idea:** mark a layer as "Ball makes gestures": the on/off key's behaviour while that layer is on
top.

**Why:** one press changes the gestures and the other buttons together, for example for a video
editor. With the key alone that is two steps: switch to the layer, then press the key.

**Plan** (from the code, nothing built):

- *Switching on:* like drag scroll on a layer (`pk_update_layer_trigger`), with the usual layer keys,
  held or switched, or a tap/hold key.
- *Storage:* one byte, a bit per layer, appended to `pk_config_t`. That structure has 190 of its 192
  bytes in use, so it fits and leaves one. 0 means off; 0xFF is read as 0.
- *App:* a checkbox per layer in expert mode, with its own capability bit; also in profiles, layer
  files and the preview.
- *Way out:* never on layer 0. Kloopy warns when neither a button nor a gesture leaves the layer,
  and offers "Switch to Layer 0" as a gesture. The tray icon can switch layers too.

**Against it:** its own set of gestures needs the "gestures per layer" firmware; with the others all
layers share one set, and only the buttons differ. It uses up a layer and one of the last two free
settings bytes.

**Cheapest test:** use the on/off key on such a layer for a while.

**Review when:** the key is in daily use and the second step is a nuisance.

## Flicks without a button

**Idea:** a fast flick left or right fires an action at any time, with no button and no layer. From
[michielz/ploopy_adept_mouse_flick](https://github.com/michielz/ploopy_adept_mouse_flick) (Adept,
Back and Forward).

**Why:** the quickest possible gesture.

**Known so far** (that project's code was read, not run):

- It looks for a fast sideways movement of at least 80 counts within 150 ms. While it checks, and for
  500 ms after a flick, the pointer doesn't move; movement that turns out not to be a flick is lost.
- No license was found in the repository on 2026-12-26, so its code can't be copied without the
  author's permission. Kloopy would need its own detection.
- As an option it would be off by default, left and right only, with the gesture actions already
  set, and off during drag scroll and sniper.

**Against it:** a normal quick movement can look like a flick and send you back a page. The three
ideas above avoid that guess.

**Cheapest test:** no new firmware. Record normal pointer movement for a day and count how often it
would have fired; more than once or twice is too much.

**Review when:** the on/off key and the single flick are not enough.

## Second drag action set, with a pause

**Idea:** a second "Drag action" key with its own four keys, and an optional pause after each key.

**Why:** volume on one button and desktops on another. The pause keeps one long roll from skipping
several desktops. gorlix/my-adept has both.

**Known so far** (from the code, nothing built):

- There is one set today: `dragact_keys[4]` and `dragact_step` in `pk_config_t`, 9 bytes. A second set
  doesn't fit into the 2 bytes that are left there; the pause alone (1 byte) would.
- Gestures already switch exactly one desktop per flick.

**Against it:** the second set needs the bigger settings block (TODO.md, "More room for settings"),
and the pause alone would use up half of what is left.

**Cheapest test:** none needed for the set; try a fixed pause in a test build.

**Review when:** the settings block is enlarged.
