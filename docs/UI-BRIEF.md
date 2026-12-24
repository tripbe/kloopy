# UI brief: simple and expert mode

For the session that designs this. Agreed with the user on 2026-12-24. Read this first, then
[TOUR.md](TOUR.md) (what the app does) and [ARCHITECTURE.md](ARCHITECTURE.md) (how it is built).

## Goal

A new owner changes a button in the first minute on stock firmware, understands what Kloopy's
firmware would add, and can unlock it without knowing what flashing is. Experts keep every setting.

**The casual user** bought a finished Ploopy and has never heard of QMK, VIA, keycodes or EEPROM.

**The problem today:** too much at once. On the A+ the window holds about 217 controls, 113 of them
in the "Custom Firmware" tab (counted in the offline preview, hidden ones included).

## Decided

1. **Two modes, simple and expert**, in one app. No third level.
2. **The user chooses** on the first start (existing users once after the update): two cards with a
   sentence and a small picture each.
3. **Switching is always possible, both ways**, from a visible place in the main window:
   - at once, without a restart, and remembered;
   - it changes only what is shown, never the trackball, a profile or a setting;
   - the trackball, layer and button stay selected, and unsaved edits, an open preview and Undo survive.
4. **Kloopy's firmware is presented as an unlock** (below), not as a requirement.
5. **Layers are in simple mode too**: stock firmware has them. They keep the name "layer".

## Mode and firmware are two things

| | Stock firmware | Kloopy firmware |
|---|---|---|
| **Simple** | Buttons, layers, app presets that only need buttons | + choosing gestures, scrolling, pointer speed and lights |
| **Expert** | + macros, keycodes, matrix test | Everything |

Design all four, plus: no trackball connected, and a trackball Kloopy only supports experimentally.
What each trackball can do also differs (wheels and LED ring only on the A+; the Nano 2 has one
button).

The stock A+ firmware already has eight fixed gestures, drag scroll, DPI steps, LED brightness and
arrow keys on the wheels. What the unlock adds there is choosing them, not having them.

**The unlock:**

- Locked features are shown in their place, with a picture, one sentence and one button.
- One page explains the step honestly: what you gain, that the button map and macros are backed up
  and restored, how long it takes, and how to go back to stock.
- No pop-ups at every start.
- Simple mode picks the ready-made firmware itself; variants, build options and methods are expert.
- Going back to stock must work without build tools. Today Build & Flash can build "Ploopy stock
  firmware", and CI builds it for all products, but the ready-made files (`firmware/prebuilt/`) don't
  include it. That has to change before the unlock is offered.
- The safety rules in CLAUDE.md ("Do not break": bootloader hold, drive check, backup first) stay.

## Rules

1. **Organise by task, not by technology.** Starting point: Buttons, Pointer & Scrolling, Gestures,
   Lights, Profiles. "Custom Firmware" is not a task.
2. **Expert is simple plus more in the same places**, so nobody relearns the app after switching.
3. **Never hide something that is active.** If a button uses a macro, or an expert setting is not at
   its default, simple mode says so and offers to show it in expert mode.
4. **Plain words in simple mode**: no keycodes, `PKC_…`, QMK, EEPROM, HID or matrix numbers.
5. **Layers in simple mode:** tabs with name and colour, empty ones behind a "+". Adding one asks which
   button or gesture leads there and always makes a way back (`way_out.py`). "All layers", moving,
   mapping and transparent are expert.
6. **Every write can be undone**, or is asked about first.

## Consistency check of the existing UI

This applies to both modes and is worth fixing even without them. Go through every window, menu,
tooltip and message. Already found:

| What | Found |
|---|---|
| **When a change is written** | A button or KDE Mouse setting: at once. A macro: "Save to Trackball". Settings: "Apply & Save to Trackball EEPROM". The most important one: agree on one behaviour. |
| Names for our firmware | "custom firmware", "Custom Firmware", "KDE custom firmware", "Kloopy firmware", "Kloopy's custom firmware", "Custom FW" |
| Verbs for the same thing | Apply, Assign to Selected Button, Save to Trackball, Put on Trackball, Apply & Save |
| Reading again | "Rescan / Read", "Refresh", "Refresh from KDE" |
| Resetting | "Restore Factory Defaults", "Reset Custom Firmware Defaults", "Reset KDE Mouse Defaults", "Clear …" |
| Profiles | "My profiles" and "My Profiles"; "Preview on My Trackball" and "Preview on my trackball" |
| Capitals | Buttons in Title Case, context menus in sentence case |
| Menus on buttons | "Presets ▾" has an arrow, "More" has none; "Advanced ▸" opens a section |
| Technical names | "Enable Mouse Gestures (PKC_GESTURE)", "QMK drashna/pointing_device_accel" |
| Spelling | "Colour" and "color" side by side |
| Same thing in several places | Wheels: Assign pane, Custom Firmware page 1. Gestures: picture and compass. Macros: Macros tab and picker |
| KDE only in name | "KDE" in labels of things that also work elsewhere |

Also check: the "…" on actions that ask first; what a double-click does; empty and error states;
keyboard use and focus; contrast in light and dark; small windows and long names; differences on
Windows and macOS; the gesture guide's settings and tray menu, which should use the same words.

The result is a word list (one name per thing) that both modes, the docs and new code follow.

## Tasks to walk through

On the sketches, then in the app; for the A+ and the Nano 2, each on stock and Kloopy firmware:

1. Plug in for the first time and change one button.
2. Make the pointer slower and scroll with the ball.
3. Set a gesture and use it.
4. Set the trackball up for VLC or Kdenlive, and get back to the normal layer.
5. Undo a mistake, and get back last week's state.
6. Unlock Kloopy's firmware, and go back to stock.
7. Switch to expert, change an advanced setting, switch back: is it clear that it's active?

## How to work

1. **Inventory:** every control in one table: page, what it does, needs Kloopy firmware or not, and a
   proposal: simple, expert, merge or remove.
2. **Consistency findings**, ranked, with a screenshot each, and the word list.
3. **Sketches** of the first start, simple mode, the switch, locked features and the unlock page.
4. **Talk it through with the user.** No app code before that.
5. **Build in small steps** that each leave the app working. The word list and one way of saving come
   first, because both modes build on them.

Results of 1 and 2 go to `docs/UI-REVIEW.md`, sketches to `docs/ui/`.

Practical: use your own worktree and branch, based on `action-names` until that is merged. Screenshots
come from the offline preview (`docs/make_screenshots.py` shows how) and hold no personal data. Don't
write to a real trackball or push without asking. Another session may be editing `main_window.py`:
agree before changing code there.

## Open questions

- Saving: write every change at once with Undo, or collect changes and write them with one button?
- What does simple mode show for a layer that came with a preset and uses macros?
- Where do KDE's own mouse settings (KDE Mouse tab) belong, and what stands there on other systems?
- Should the gesture guide be offered in simple mode when gestures are unlocked?
