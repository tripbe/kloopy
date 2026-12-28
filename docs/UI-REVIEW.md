# UI review

Steps 1 to 3 of [UI-BRIEF.md](UI-BRIEF.md): findings, word list, proposed layout and inventory.
Nothing here is built yet. Sketches: [ui/sketches.png](ui/sketches.png) (source `ui/sketches.html`).

**How it was checked:** the offline preview on Linux with the Fusion style: A+ and Nano 2, each with
stock and Kloopy firmware, plus the code. **Not checked:** a real trackball, Windows, macOS, GNOME,
a screen reader, the Adept and the experimental models. Dark mode was only looked at on the main window.

## One correction to the brief

The brief first listed gestures as something stock firmware lacks (corrected since). That was wrong for the A+. Ploopy's own A+
firmware already has eight fixed gestures, drag scroll, DPI steps, LED brightness, a left-handed mode
and a wheel switch between scrolling and arrow keys. On the A+ the unlock is therefore *choose your own*
gestures, wheel actions and colours. The unlock page needs its own text per trackball.

## Findings

Ranked. **Bug** = wrong whatever we decide about the modes. The pictures
show the app before the three fixes (2, 3 and 20), which were tested with the simulated trackball only.

### High

| # | Finding | Proposal | Picture |
|---|---|---|---|
| 1 | **Four ways of saving.** Buttons, wheels and KDE Mouse write at once. Macros wait for "Save to Trackball". Settings wait for "Apply & Save to Trackball EEPROM". Lights show at once but are only kept after saving. | One way for everything, chosen in the settings (see below) | [settings](ui/review/save-settings.png), [macros](ui/review/save-macros.png) |
| 2 | **Fixed. Bug: a wheel preset also saves unsaved light changes.** It sends "save everything", which includes the lights being tried out. Kloopy still shows them as unsaved. | Done on `action-names`: only the wheels are stored | [wheel](ui/review/wheel.png) |
| 3 | **Fixed. Bug: "Discard" doesn't discard light changes.** Brightness 252 → 33 → Discard leaves the trackball at 33. The firmware has a "reload" command for this; the app never sends it. | Done on `action-names`: the saved values are written back | [settings](ui/review/save-settings.png) |
| 4 | **Undo covers only part.** It covers buttons and imports. Wheels, settings and saved macros add no undo step, and nothing says so. | Every write adds a step; the message names it | [wheel](ui/review/wheel.png) |
| 5 | **The task pages are hidden under a technical name.** Pointer speed, gestures and lights are in "Custom Firmware". On the A+, "Tap / Hold" and "Device" are out of sight behind a small arrow. | Pages by task (below) | [sensor](ui/review/sensor.png) |
| 6 | **Stock firmware shows a wall of greyed-out controls**, with sliders at their maximum. It looks broken, not like an offer. | A locked page with one sentence and one button | [stock](ui/review/stock-aplus.png) |
| 7 | **Going back to stock needs build tools.** No stock file is among the ready-made firmware. | Ship stock files before offering the unlock | [Build & Flash](ui/review/build-flash.png) |

### Medium

| # | Finding | Proposal | Picture |
|---|---|---|---|
| 8 | **The Nano 2 is shown with a light ring it doesn't have**, and "Blink LED ring when gesture triggers" is offered for it. | Draw the layer colour differently; hide the option | [Nano 2](ui/review/nano2.png) |
| 9 | The Nano 2's pages are numbered 2, 4, 5, 6, 7. | No numbers | [Nano 2](ui/review/nano2.png) |
| 10 | Key codes are everywhere: on the picture (cut off: `PKC_GESTU…`), in lists, labels and the summary (`matrix 0,2`, `0x00D5`). | Expert only | [actions](ui/review/ploopy-features.png) |
| 11 | "Quick Setup: KDE…" is greyed out on the Nano 2 without a reason. | Merge into Import, as a preset | [Nano 2](ui/review/nano2.png) |
| 12 | The window can't be narrower than 1111 px (A+) or 1137 px (Nano 2). The row of buttons at the top sets that. | Fewer buttons there; aim for 900 px | [small window](ui/review/small-window.png) |
| 13 | Drag Scroll & Keys and Tap / Hold need sideways scrolling at 1300 px. Slot names are cut to "(emp". | Wrap long labels; wider list | [drag scroll](ui/review/dragscroll.png), [tap / hold](ui/review/taphold.png) |
| 14 | **The picture can't be used with the keyboard.** It takes no focus, so buttons can only be chosen with the mouse or through "All layers". No accessible names are set. | Arrow keys, Enter, menu key; names for screen readers | |
| 15 | **Low contrast.** White on the light swatches is 1.5 to 2.2:1, the import warning 1.9:1, grey hints 3.5 to 4.2:1. The usual minimum is 4.5:1. | Dark text on light swatches; theme colours for hints | [lights](ui/review/save-settings.png) |
| 16 | Drag scroll is split over two pages; wheels are set in two places; gestures in two. | One page each; the other place links to it | [sensor](ui/review/sensor.png), [drag scroll](ui/review/dragscroll.png) |
| 17 | "Restore Factory Defaults" resets only the button map. "Reset KDE Mouse Defaults" doesn't ask and can't be undone. | Say what is reset; same question everywhere | [KDE Mouse](ui/review/kde-mouse.png) |
| 18 | The tray's "Switch Profile" writes at once; the same profile in the window opens a preview. | Keep it (it backs up first), but name it "Switch to profile now" | |
| 19 | Build & Flash shows everything at once, and its default button builds from source even where a ready-made file would do. | Basic: the unlock page. Expert: ready-made first, building under "Build your own" | [Build & Flash](ui/review/build-flash.png) |

### Low

| # | Finding | Proposal | Picture |
|---|---|---|---|
| 20 | **Fixed. Bug:** the heading read "Pointer Speed _Acceleration": a single "&" in the title. | Done on `action-names` | [KDE Mouse](ui/review/kde-mouse.png) |
| 21 | "Presets ▾" shows two arrows, "More" depends on the style, "Advanced ▸" opens a section. | Let Qt draw menu arrows; ▸ only for sections | [macros](ui/review/save-macros.png) |
| 22 | "Minimize to KDE tray on close" takes space in the main row and is forgotten at the next start. | Move to a settings window and remember it | [small window](ui/review/small-window.png) |
| 23 | The Assign pane opens on an empty "Recent" list for new users. | Open on common actions | [stock](ui/review/stock-ploopy-features.png) |
| 24 | The gesture guide's window says "Show the guide", its tray menu "Show the gesture guide", the View menu "On-screen Gesture Guide…". It has 15 settings in one list. | One name; basic shows on/off, start at login, size | [guide](ui/review/guide-settings.png) |
| 25 | Title Case on buttons, sentence case in menus; "colour" and "color" side by side. | Sentence case and "colour" everywhere | [lights](ui/review/save-settings.png) |

## Saving: the user chooses

Decided on 2026-12-25: a settings window offers **At once** (the default) and **When I click Save**
(sketches 8 and 9). Both cover every page, so there is still only one way at a time.

At once:

- Sliders and colours act live and are stored about a second after the last movement, so the
  trackball's memory isn't written on every step.
- Every write adds an undo step. The message says what changed and offers Undo.
- Macros and tap / hold slots are the exception while they are being edited: a half-finished macro must
  not land on the trackball. They are written with "Done".
- "Apply & Save", the "•" on the tab and the "Unsaved settings" question go away.

When I click Save: the window works on a copy, as the preview already does, and a bar counts the waiting
changes, with Save and Discard. Closing, switching the trackball and importing ask first. LED changes
still show live and go back on Discard. This is a second path through every write, so each kind of
change needs a test in both.

## Pages

| Page | Basic | Expert adds |
|---|---|---|
| Buttons | Picture, layers, common actions, search, wheel uses | All actions, key codes, "All layers", transparent, moving layers |
| Pointer & Scrolling | Pointer speed, **acceleration on the trackball (on/off, with a hint while it's off)**, Sniper, scroll speed and direction, this computer's mouse settings | DPI steps, divisors, rotation, the acceleration curve, automatic triggers |
| Gestures | On/off, eight directions, gesture guide on/off | Flick distance, 4 directions only, guide details |
| LED ring (A+) | On/off, brightness, layer colours | Blink, fade, pulse, timeout, state colours |
| Profiles | Save, preview, go back to a backup | Notes, tidy up, export by layer |
| Macros, Tap / Hold | Shown by name where used | Own pages |
| Firmware | What runs, ready-made firmware, the unlock page | Own builds, stock firmware, files, bootloader |
| Trackball Info | Memory, trackball, USB, firmware | RAM and stacks |

**Rule (decided on 2026-12-25): expert mode has every option.** "Merge" below means one place instead of
two, and "Remove" only means a button that lost its purpose; no setting disappears. Sketches 6 and 16 to 21
show the expert pages in full.

## Word list

| Use | Instead of |
|---|---|
| Kloopy firmware | custom firmware, KDE custom firmware, Custom FW, Custom QMK Firmware |
| Stock firmware (first time: "the firmware Ploopy ships") | Ploopy's stock firmware, QMK default keymap |
| Trackball | device, mouse, Ploopy |
| Button map | keymap, layout |
| Layout file (VIA only) | layout, for anything else |
| Layer 0, or its name | L0, base layer |
| Same as the layer below | transparent, KC_TRNS, ▽ (basic mode) |
| Nothing | Disabled, No action, KC_NO |
| Set (an action on a button) | Apply, Assign to Selected Button |
| Put on trackball (a preview) | Apply to Trackball, Put on Trackball |
| Done (macro, slot) | Save to Trackball, Apply & Save to Trackball EEPROM |
| Find trackballs (searches, then reads) | Rescan / Read, Read again (until 0.5) |
| Read again (only reads) | Refresh, Refresh from KDE |
| Reset … to defaults | Restore Factory Defaults, Reset … Defaults |
| Clear (a slot or macro) | Delete, for the same thing |
| Preview | Preview on My Trackball, Preview on my trackball |
| Scroll with the ball (basic), Drag scroll (expert) | Ball Scrolling, Drag Scroll Tuning |
| Sniper (both modes; with a short explanation in basic) | Precision, Precision DPI |
| Pointer speed (basic), DPI (expert) | CPI, Sensor DPI |
| LED ring (the page), LED colour | Lights, RGB ring, onboard RGB |
| Gesture; direction | Flick, mouse gesture; N/E/S/W |
| Gesture guide | On-screen Gesture Guide, the guide |
| Button test | Live Matrix Test |
| This computer's mouse settings | KDE Mouse, OS-level |

Rules: sentence case; "colour"; "…" only when another step follows; a question's buttons repeat the
verb ("Reset", not "Yes").

## The app's name

Checked on 2026-12-25; not a trademark search. "Kloopy" is used by a UK software company, Kloopy Ltd
(kloopy.com, the expense app TripSplit). It is also one letter pair away from "Ploopy". The name is still
free on PyPI, npm, Flathub and the AUR.

The user wants a short wordplay on Ploopy that doesn't infringe. All of these end in "loopy" and leave out
"Ploop":

| Name | Idea | .com, .app, PyPI, npm, GitHub user | Same name found |
|---|---|---|---|
| Roloopy | roll + loopy | all free | none |
| Rolloopy | the same, clearer to read, one letter longer | all free | none |
| Orbloopy | orb + loopy | all free | none |
| Balloopy | ball + loopy | all free | none |

Dropped as in use: Swoopy, Bloopy, Loopsy, Hooply, Loopilot, Scroopy, Plooply. "Plooply" is also too close.
Whether "Ploopy" is a registered trademark wasn't found out. A name that plays on it can still be
contested, so ask Ploopy before the rename.

A new name must not touch what is stored: `PK_CONFIG_MAGIC`, the "PA+" protocol, file schemas and old
profiles stay; the settings folder moves once, as it did before.

## Answers proposed for the open questions

- **Saving:** decided, the user chooses (above).
- **A preset layer that uses macros, in basic mode:** the button shows the macro's name. It can be
  replaced or cleared; "Edit macro" leads to expert mode.
- **KDE's mouse settings:** on Pointer & Scrolling, in a group "On this computer". Elsewhere, one line
  with a button that opens the system settings.
- **Gesture guide in basic mode:** yes, as one switch on the Gestures page.

## The seven tasks, on the sketches

| Task | Works? |
|---|---|
| 1. Change one button | Yes: sketch 2, two clicks |
| 2. Slower pointer, scroll with the ball | Yes; on stock firmware pointer speed comes from the computer (sketch 4) |
| 3. Set a gesture | Kloopy firmware: yes. Stock A+: use, not change (3). Stock Nano 2: locked. The Nano 2 also has to choose what its only button does (14) |
| 4. VLC or Kdenlive and back | Yes: Import, then sketch 12 |
| 5. Undo; last week's state | Yes: Undo, and sketch 13 |
| 6. Unlock and back | Sketches 5 and 15; blocked by finding 7. How long it takes still has to be measured before the page can say so |
| 7. Expert setting stays active | Sketch 7 |

No trackball connected is sketch 10, an experimental model sketch 11.

## Inventory

Counted in the code's widgets, not on screen: the A+ window creates 265 controls and lists, hidden ones
and the lists inside drop-downs included. Alike controls share a row. **K** = needs Kloopy firmware.

### Main window

| Control | Does | K | Proposal |
|---|---|---|---|
| Device list | Choose the trackball, or an offline preview | | Basic; offline previews expert |
| Status text (VIA v…, 8L) | Connection and firmware | | Basic: "Connected"; details expert |
| Import… | Collection, profiles, backups, GitHub | | Basic |
| Export… | Save as Kloopy or VIA file | | Expert (basic: on Profiles) |
| Live Matrix Test | Highlights pressed buttons | | Expert |
| Quick Setup: KDE… | Fills a KDE layer | | Merge into Import |
| Undo | Takes back a change | | Basic |
| Rescan / Read | Looks for trackballs, reads again | | Expert; basic only when none is found |
| Layer tabs | Choose, name (double-click) | | Basic: used layers and "+" |
| Layer menu: switch, rename, clear | | | Basic |
| Layer menu: copy, move, swap, save, export, load | | | Expert |
| ▦ All layers | Table of all buttons | | Expert |
| Minimize to tray on close | | | Merge into a settings window |
| "Add a way back…" | Cure for a layer without exit | | Basic |
| Picture: click, drop an action | Choose or set a button | | Basic |
| Picture: click the ball | Layer colour (A+) | K | Basic |
| Button menu: copy, paste, swap, no action | | | Basic |
| Button menu: same above, copy to layers, transparent | | | Expert |
| File, Help menus | | | Basic |
| View: gesture guide | Guide settings | K | Merge into Gestures |
| View: Log, All Layers Overview | | | Expert |
| Tray: open, back to layer 0, quit | | | Basic |
| Tray: switch profile, go to layer | | | Basic |

### Preview bar

| Control | Does | K | Proposal |
|---|---|---|---|
| Put it into; Get there with | Target layer and the way to it | | Basic |
| Choose & map layers… | | | Expert |
| Now / Preview | Compare | | Basic |
| Discard; Put on Trackball… | | | Basic |
| Save Preview as Profile… | | | Expert |

### Assign

| Control | Does | K | Proposal |
|---|---|---|---|
| Search | All actions | | Basic, without codes |
| Recent, KDE, Mouse, Editing, Browsing, Media | Action lists | | Basic |
| Ploopy Features | Drag scroll, gestures, DPI, sniper | partly | Basic, split by task |
| Layers page | Kind of switch, layer, key | | Basic: hold / toggle / switch; rest expert |
| Tap / Hold; Macros | Slots | K; no | Expert; used ones shown by name |
| Keyboard Keys, keyboard, numpad | | | Expert |
| Special | Transparent, disabled | | Basic: "Nothing"; rest expert |
| Mod-Tap… | | | Expert |
| Shortcut…: recorder, builder | | | Basic, merged into one form |
| Shortcut…: typed shortcut | | | Merge into that form |
| Shortcut…: raw key code, Copy | | | Expert |
| Name; only on layer n | Own name for an action | | Basic; "only on layer" expert |

### Wheel card (A+)

| Control | Does | K | Proposal |
|---|---|---|---|
| Press / Turn / Turn | What the actions change | K | Basic |
| Eleven one-click uses | | K | Basic |
| Advanced: mode, invert, two key fields | | K | Expert |
| Speed & All Wheel Settings… | Jumps to the page | K | Merge: a link to Pointer & Scrolling |
| KDE Scroll Speed…; Custom FW Wheel Turning… | Stock firmware only | | Merge: same link; locked card |

### Macros

| Control | Does | K | Proposal |
|---|---|---|---|
| Slot list, name, steps | | | Expert |
| + Key, + Text, + Wait, ↑, ↓, Delete Step | | | Expert |
| Record, pauses, join taps | | | Expert |
| Presets | | | Expert; basic gets them through Import |
| Assign to Selected Button | | | Expert |
| Revert; Save to Trackball | | | Expert: "Cancel" and "Done" |
| Clear Macro | | | Expert |

### Profiles

| Control | Does | K | Proposal |
|---|---|---|---|
| My profiles / Backups, list, Save Current… | | | Basic |
| Preview on My Trackball | | | Basic |
| Search; Only for this trackball | | | Expert |
| More: rename, duplicate, move to trash, keep as profile | | | Basic |
| More: notes, export, open folder; Tidy Up… | | | Expert |
| Restore Factory Defaults | Button map only | | Basic, renamed |

### KDE Mouse (KDE only)

| Control | Does | K | Proposal |
|---|---|---|---|
| Scroll speed, reverse direction, pointer speed | | | Basic, "On this computer" |
| Number fields beside the sliders | | | Expert |
| Acceleration profile, middle-click emulation, left-handed | | | Expert |
| Refresh from KDE | | | Expert, "Read again"; also read when the page opens |
| Reset KDE Mouse Defaults | | | Expert, ask first |

### Custom Firmware

| Control | Does | K | Proposal |
|---|---|---|---|
| Build & Flash Firmware…; Change… | Same window | | Merge; basic gets the unlock page |
| Enter Bootloader to Flash… | | K | Expert |
| Apply & Save | | K | Replaced by the saving setting |
| Reset Custom Firmware Defaults | | K | Expert, per page |
| Wheels: two modes, four keys, four presets | Same as the wheel card | K | Merge into Buttons |
| Wheels: two speeds, two invert boxes | | K | Basic |
| Wheels: resolution, no scroll while pressed, five Advanced numbers | | K | Expert |
| Gestures: directions, preset, on/off | | K | Basic |
| Gestures: key code field, 4-way, flick distance | | K | Expert |
| Gestures: blink | Overlaps the LED page's blink box | K | Merge into LED ring |
| Gestures: Load Recommended KDE… | | K | Basic, per system |
| LED ring: on/off, brightness, eight layer colours | | K | Basic |
| LED ring: drag scroll colour, blink, fade, pulse and its four "while", timeout, three state colours | | K | Basic too since 2026-12-25 (user's wish), in plain words; numbers expert |
| Sensor: five DPI steps, active step | | K | Expert; basic gets one pointer speed |
| Sensor: sniper DPI | | K | Basic |
| Sensor: rotation, left-handed | | K | Expert; left-handed basic |
| Drag scroll: hold or toggle, invert ×2 | | K | Basic |
| Drag scroll: divisors | | K | Basic as one speed; numbers expert |
| Drag scroll: vertical only, straightening, end on button, wiggle, three lock keys, two layers | | K | Expert |
| Acceleration: on/off, four numbers | | K | Expert |
| Drag action: four keys and presets, step size | | K | Expert |
| Task switcher: modifier, key, time | | K | Expert |
| Tap / Hold: slots, four actions, clear, hold means, timing, presets | | K | Expert |
| Tap / Hold: ← Back to Assign | | K | Not needed: own page |
| Device: report, Refresh, every 2 seconds | | K | Expert |

### Import window

| Control | Does | K | Proposal |
|---|---|---|---|
| Show: collection, my profiles, backups | | | Basic |
| Show: GitHub folder, address, Fetch, Open on GitHub | | | Expert |
| System list; Only for this trackball | | | Expert (right by default) |
| Search, Open File…, list, preview text | | | Basic; key codes only in expert |
| Preview on My Trackball; Apply to Trackball… | | | Basic |
| Add to My Presets; My Presets tab | | | Expert |

### Build & Flash

| Control | Does | K | Proposal |
|---|---|---|---|
| Ready-made firmware list, Flash Ready-Made Firmware | | | Expert; the unlock page picks for basic |
| Restore my button map and macros | | | Basic: always on, stated |
| Ask the Trackball Again; I've Replugged It; Cancel; Close | | | Basic |
| Recipe: list, save, delete, import, export | | | Expert |
| Firmware kind, build method, library, build options, Defaults | | | Expert |
| Flash after building, Build & Flash, Choose File… | | | Expert |
| Log text | | | Expert; basic sees the steps |

### Gesture guide and log

| Control | Does | K | Proposal |
|---|---|---|---|
| Show the guide, start at login, size | | K | Basic |
| Tray icon, layer on icon, delay, placement, offset, opacity, style, text size, keys, edge, button actions | | K | Expert |
| Debug log | | K | Expert |
| Guide tray menu: show, settings, back to layer 0, go to layer, quit | | K | Basic, same words as Kloopy's |
| Log: filter, problems only, copy, clear, save | | | Expert |
| Log: Watch trackball | | K | Expert |
