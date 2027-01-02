# Kloopy tour

Kloopy is a desktop configurator for Ploopy trackballs, made for KDE Plasma and also
running on other Linux desktops, Windows and macOS (A+, Nano 2, Adept), with
custom QMK firmware for all three. These screenshots come from the app's offline
preview (`kloopy --offline`), so they show a simulated trackball.

## Basic and expert mode

![Basic mode: the Overview page](screenshots/basic-overview.png)

**Overview** is the first page in Basic: what every button, wheel and gesture does now, in plain words. Click a line, the
picture or a gesture to change it. The tabs above show only the layers in use, **Add a layer…** brings an empty one, and
on the other pages a line under the tabs says how to get to the layer and back.

![Buttons in basic mode](screenshots/basic-buttons.png)

![The tour window: the buttons of a step are lit](screenshots/tour.png)

**Take the tour** on that page, or **Tour of Your Trackball** in the Help menu, explains your trackball step by step in
a window of its own: its buttons, scrolling, wheels, gestures and the Control layer, as they are set up now. In the step
about the buttons, click in the window with each one, and it says which click arrived. The tour changes nothing, and
**Skip tour** is there at every step.

In Basic, a page can start with a hint, such as how to make a gesture. **Got it** puts it away for good.

The list on the left holds the pages. **Basic** shows Overview, Buttons, Gestures, Pointer & Scrolling, LED ring
(A+), Layers for programs, Profiles, Trackball Info, Firmware and Settings, with common actions as tiles, a search and
sliders. **Expert** adds Macros
and Tap / Hold, and every other setting and key code. The switch is at the top right and in
Settings. It only changes what you see: nothing on the trackball changes, and basic mode names expert
settings that are in use. The pictures below show expert mode.

![Pointer & Scrolling in basic mode](screenshots/basic-pointer.png)

**Try it here**, beside the settings, is for feeling a change at once: click the dot, which gets smaller, and scroll in the
page below it.

## Button map and the Assign pane

![Main window: A+ button map with the Assign pane](screenshots/main-assign.png)

It works with the keyboard, too: Tab goes to the picture, the arrow keys to a button, Enter chooses it, and Shift+F10
opens its menu. The gesture wheel and the on-screen keyboard work the same way.

Click a button on the picture, then pick its action on the right. The Assign pane holds
every action in one tree: KDE Plasma 6 shortcuts, mouse and Ploopy keys, editing,
browsing, media, layers, macros and plain keys. A ★ Recent list keeps your last picks.

| Search across all categories | Layer keys as a small form |
|---|---|
| ![Search](screenshots/assign-search.png) | ![Layers](screenshots/assign-layers.png) |

Search matches names, shortcuts (`ctrl+c`), QMK names (`KC_MPLY`) and hex codes. The
"Shortcut…" page builds any key combination, including KDE global shortcuts. On macOS the
editing and browser shortcuts use Cmd.

![Mod-Tap page](screenshots/assign-modtap.png)

**Mod-Tap…** makes one button do two things: tap for a key, hold for modifiers (for example
tap = A, hold = Ctrl). For mouse buttons or Kloopy functions on tap, use a Tap / Hold slot.

![Keyboard page](screenshots/assign-keyboard.png)

**Keyboard Keys → ⌨ Keyboard** shows a US keyboard like usevia.app: click a key to assign it.
Switch on Ctrl, Shift, Alt or Win (Cmd and Option on macOS) first for a combination. The key
on the selected button is highlighted; "Numpad" adds the number pad.

### Your own names for actions

![Own names on the buttons and in the Assign pane](screenshots/assign-names.png)

Drag an action onto any button in the picture, or click the button and then the action. Macros and Tap / Hold slots can
be dragged from their lists in the same way. Drag one button onto another to swap them. **Show gestures** under the
picture adds the gesture wheel: drag actions and macros onto it, or one direction onto another to swap. Gestures are set
the same way on the Gestures page: drag an action onto the wheel, or click a direction and then the action. With the
"All features" firmware, a long flick can have its own action: switch it on there and choose "Long flicks" above the wheel.

Give a shortcut a name, for example Shift+Meta+S → "Screenshot": select the button or gesture
and type it into the **Name** field below the list, or right-click an action in the list. The name
belongs to the shortcut, so it shows wherever that shortcut is assigned: on buttons, gestures and
wheels (for "Turn", select the wheel and then ↻ or ↺), on every layer and every trackball, and in the gesture guide.
Tick **only on layer n** to give the key another name on just that layer of this trackball:
Space can be "Play / Pause" on a VLC layer and stay Space elsewhere. It wins over the general name.
**My names** in the tree lists them, to assign, rename or remove. An empty name brings the
built-in one back. Names are stored in Kloopy, not on the trackball; a saved profile or layer file
carries the ones it uses. Importing never replaces a general name you gave yourself; an imported
layer brings its own layer names and replaces the ones that layer had. Macros,
layer keys and tap/hold slots already show their own name or contents.

Macros show by name on the buttons, and hovering over a button shows everything it does. On
the A+, a click on the ball opens the colour of the shown layer's LED ring; OK saves it.

### Layers

![Layer tabs and the All layers table](screenshots/layers-overview.png)

The tabs above the picture switch layers; on the A+ each shows its LED colour. Double-click a
tab to name it ("Browser", "Video"); right-click to copy a layer to another one or clear it
(both ask first and can be undone). **▦ All layers** shows every button on every layer in one
table, and on the A+ also what turning each wheel does. Click a cell to edit it: Kloopy selects
that button and layer and opens where its action is set up (keyboard, Layers page, the macro,
the tap/hold slot, or the wheel's turn settings). Actions can also be dragged from the Assign pane (lists
or keyboard) onto a button in the picture.

**Restore this layer's defaults…** in the same menu puts a layer back to how the firmware ships it: buttons, wheel
turning, LED colour and name, or only some of these.

**Left-handed** (A+, on the Pointer & Scrolling page) mirrors your own layout: the buttons and both wheels change
sides on every layer, while Back and Forward keep their order. Click it again to change back. Layer 1 is a normal
layer; older firmware kept it for a fixed left-handed layout, and Kloopy offers to convert or clear that.

The line under a tab marks the layer the trackball itself is on. With **Follow trackball** beside the tabs, the
window goes to that layer whenever it changes on the trackball. It waits while a window or menu is open or you
are typing, and it only changes what you see. It needs the Kloopy firmware.

**Saving is your choice**, on the **Settings** page. *At once* (the default): every change is on the trackball
right away, sliders and numbers a moment after you let go, and Undo takes back any of them. *When I
click Save*: changes wait in Kloopy, and a bar lists them, with Discard and Save on trackball.
In both cases macros and tap/hold slots have a Save button of their own (**Save Macros**, **Save Slots**), so half a macro never lands on
the trackball, and closing Kloopy or switching the trackball asks about anything still waiting.

### Scroll wheels (A+)

![Wheel selected: assign targets and one-click uses](screenshots/wheel-card.png)

Select a wheel to choose what the Assign pane changes: **Press**, **Turn ↻** or **Turn ↺**.
One click sets a ready-made use for both directions (scroll, volume, arrows, zoom, tabs,
undo/redo, virtual desktops on KDE, layers, brightness, off). The picture shows both directions, and
the change is saved like any other. With a right-click, **Swap with** exchanges the two wheels, and **Copy turning**
and **Paste turning** take what turning does to the other wheel or another layer. Speed sliders are on the Pointer & Scrolling page, under Scroll
Wheels.

### MIDI layer (firmware "MIDI controls")

![A MIDI layer: each button chooses what the ball does](screenshots/midi-layer.png)

On one layer every button chooses what the ball does: press "Ball: Volume" and rolling it turns the volume in your music
program, press it again and it moves the pointer. Hold and roll, and it ends when you let go. Each knob goes up and down or
left and right. **Suggest…** fills the layer for a start, and **Test** sends a control for your program's "MIDI learn". The
knobs, notes and values themselves are under **Controls**; the "?" explains them.

![The MIDI monitor: each control with its last value, and the list of events](screenshots/midi-monitor.png)

**MIDI monitor…** opens a window that shows what the trackball sends, as it happens. Here the ball turns Master while the
A+'s wheels turn Gain and Attack.

## Macros

![Macros page](screenshots/macros.png)

Select a button, a gesture or a wheel and choose "Type a text…" or "Open a program…" (basic mode: under "More"; expert
mode: "New Macro"). "Several steps…" opens the full editor with keys, waits and recording. Kloopy stores the macro and
gives it to the button in one go, and Undo takes both back. For a button that runs a macro, "Edit Macro…" changes it.
With "Save and Try It" you press the button and see whether the text arrives as you wrote it. Macros can be read from
the trackball and from backups, so don't put passwords in them.

For "Open a program…", choose one of the programs installed on this computer, or type any name that opens the program
after Alt+F2 (Linux), Win+R (Windows) or Cmd+Space (macOS). The list is only read, and it stays on your computer. The
macro itself, with the program's name, is on the trackball and in backups.

The Macros page in expert mode shows all slots, and what runs each one. There are 16 macro slots stored on the trackball. A macro is a list of steps: keys,
shortcuts, text, waits and mouse buttons. "+ Key / Shortcut…" opens
the same picker as on the Buttons page, and "Edit Step…" or a double click changes a step. Drag
steps to reorder them, and assign the macro to a button when it is done. Kloopy keeps macro names,
and profiles and backups include macros.

"+ Start a Program…" adds all the steps that open a program by its name: Alt+F2 on Linux, Win+R on
Windows, Cmd+Space on macOS, then the name and Enter. If the program doesn't start, make the waits longer.

**Scripts, or programs without a launcher:** use a shortcut of your own. Put any free shortcut on a button, a gesture or a
wheel, for example Shift+F12, and give the same shortcut to the program or script in your system's settings:

- KDE Plasma: System Settings, Shortcuts, add an application or a command.
- Windows: Properties of a shortcut on the desktop or in the Start menu, "Shortcut key". It takes Ctrl+Alt with a letter,
  or function keys.
- macOS 12 or later: the Shortcuts app, in the details of a shortcut, "Add Keyboard Shortcut".

This needs no macro and works without Kloopy running.

**Keyboard layout of the computer** makes text come out as you wrote it. There are 17 layouts for Linux and Windows, from
Belgian to US International, and 13 for Macs, such as "German (Mac)". The list starts with those for your system. A macro's text is right only on a computer with that layout.

"Record Keys" records what you type while Kloopy's window is in front, and turns typed words into one
text step. When a shortcut opens another window, recording stops and the page says so.

## Custom firmware settings

With the Kloopy firmware, these settings change over USB, without flashing.

| Scroll wheels (A+) | Flick gestures |
|---|---|
| ![Wheels](screenshots/fw-wheels.png) | ![Gestures](screenshots/fw-gestures.png) |

| LED ring (A+) | Sensor, DPI and drag-scroll tuning |
|---|---|
| ![LEDs](screenshots/fw-leds.png) | ![Sensor](screenshots/fw-sensor.png) |

![Drag scroll and keys](screenshots/fw-dragscroll.png)

- **Drag scroll** can be straightened, switched on by Caps / Num / Scroll Lock or by a
  layer, locked by double-tap, and toggled by wiggling the ball (handy on the
  one-button Nano 2).
- **Pointer acceleration on the trackball** (Pointer & Scrolling page): slow movements get slower and more
  precise, fast ones keep the full DPI, the same on every computer. It is off at first and well worth
  trying. Use only one acceleration: Kloopy can set KDE's to Flat for the trackball. Made by drashna,
  burkfers and Wimads. The **?** beside it explains the values and draws the curve they make, live. Other settings whose
  name doesn't say enough have a **?** too.
- **Averaging** (firmware 0.8.9): the acceleration goes by the average speed of the last moments, so it changes less
  abruptly. The movement itself isn't delayed. Off by default; try 5 to 20 ms.
- **Vertical speed** (firmware 0.8.9): how fast the pointer moves up and down compared with sideways, 25 to 250 %.
  Sideways follows the DPI alone: to change only that, change the DPI and make up for it here (from 1000 to 800 DPI: 125 %).
- **Drag action** turns ball movement into keys, by default volume and desktop switching.
- **Task switcher** gives Alt+Tab on a button.

### Tap / Hold slots

![Tap / Hold page with the demo set loaded](screenshots/fw-taphold.png)

Eight slots stored on the trackball, each with up to four actions: tap, hold, double tap and
tap + hold. Each row shows its press pattern. Any action from the Assign list fits, including
mouse buttons, macros and gestures. **Hold means: use** starts the hold action at once and
sends the tap only if nothing happened while it was held, so middle click on tap and Ctrl on
hold (Ctrl + wheel to zoom) don't delay each other. Assign "Tap / Hold → Slot n" to a button;
clicking that button opens its slot here. Presets and a demo set fill the slots.

### Trackball Info

![Trackball Info page](screenshots/fw-device.png)

What a trackball is and what it runs: model, sensor, USB port, firmware with its features, active layer, DPI and how
full its memory is. With more than one connected, choose one under **Show**; the rest of the window stays with its
trackball. **Copy for a Report** copies it as text without the serial number, your names or your own file names.
Expert mode adds RAM and stacks.

**Speed Test…** measures how fast the firmware answers, at rest and while you roll the ball, so you can compare
firmwares. The results stay on this computer.

### Firmware

![Firmware page](screenshots/fw-firmware.png)

The top shows what the trackball runs now. "Update…" appears when Kloopy has a newer build of the same firmware,
"Go Back to …" when the firmware flashed before is still on this computer. Below is all firmware on this computer in
one list. Select an entry and click "Flash…": Kloopy first shows what would change, and nothing is flashed before you
confirm.

"Add File…" keeps a copy of a .uf2 file in the list. With "More" or a right click you can rename, pin or delete what
Kloopy keeps. Without a pin, the last 10 builds, 10 files and 3 ready-made copies per model stay; backups and the
firmware you may go back to are never deleted automatically. Expert mode adds a filter, notes, export, technical
details, "Build New…", backups of the trackball and the bootloader button.

## Import and export

**Import…** (top bar, File menu, Ctrl+O) opens one window for everything. "Show" chooses the list:

- **Kloopy collection**: layers for apps (VLC, Kdenlive), other layers, whole profiles, and macros
  with tap/hold slots. You see one entry per name; Kloopy takes the file for your system, trackball
  and firmware. The list comes with Kloopy, and the installed app looks on GitHub for a newer one.
- **My profiles** and **Backups**: what you saved, and the backups Kloopy made before each import,
  flash or Undo, newest first. Open one to look at it or to go back to it.
- **GitHub folder…**: the JSON files of any public repository.

"Open File…" takes a file on this computer, or drop the file onto Kloopy's window. Every file shows what is in it, with every macro
step and warnings for macros that type text or press system shortcuts. Presets can be applied
to the empty slots right away or kept under "My Presets"; layouts open as a preview in the main
window (button or double-click), or go to the Profiles page with "Add to My Profiles…". A dropped layout
opens as a preview at once, and dropped firmware (`.uf2`) opens the check page of the firmware window. **Export…** (Ctrl+S) saves the layout as Kloopy JSON or a VIA `.layout.json`.

Both can work with single layers. Export asks which layers to save: all of them make a full
profile, some of them a *layer file* with those layers, their wheel turning and the macros they
use. Importing a profile or layer file, or opening one on the Profiles page, shows it as a **preview**.

### Profiles and backups

The **Profiles** page lists what you saved, newest first, with what is in each file. Double-click one
to see it as a preview. **More** (or a right-click) renames, duplicates, exports or removes it, replaces it with the current setup, and
keeps notes; removed files go to the trash.

**Backups** shows the ones Kloopy makes before every import, profile switch and flash, and why. A
backup opens as a preview too, so you see what you get before restoring it. **Tidy Up…** moves all but
the newest 30 of each trackball to the trash, after asking.

**Export…** asks for the layers and the format first: a Kloopy file, or a VIA layout for usevia.app
(the button map and the macros). You can leave the macros out; Kloopy names the ones that type text.

A file or profile **for another model** can be carried over: Kloopy asks which button becomes which, starting with the
ones that do the same job, and shows the result as a preview. Gestures, macros, Tap / Hold slots and settings come along;
scroll wheels, LEDs and the sensor's angle stay as they are on your trackball.

### This computer's shortcuts

Copy is Ctrl+C on Windows and Linux but Cmd+C on a Mac, and moving windows differs even more. When a trackball's shortcuts
are for another system, Kloopy offers **Switch to …** above the picture. It asks about shortcuts it isn't sure of, in a
preview, and remembers your answers on that computer. A backup is saved first, and Undo brings the old ones back.

A trackball presses keys by their position, like a keyboard. On a computer with a German or French layout, for example, choose it
under **Settings → Keyboard layout for shortcuts**, so that Ctrl+Z on a button really is Ctrl+Z. Kloopy lists the
shortcuts this affects and asks first. The on-screen keyboard, the buttons and the search then show your keyboard's signs,
such as Ö or <; the line below the on-screen keyboard says which layout is used. Text in macros has a layout of its own, on
the Macros page.

### Right-click a button

In the picture, on the gesture wheel, or in the "All layers" table:

- **Same on the layers above (transparent)**: the button does the same everywhere. You tick the
  layers; one where the button changes layers starts unticked, as it may be your way back.
- **Copy to other layers**: puts the action itself on the layers you tick.
- **Copy action**, **Paste action**, **Swap with** another button on this layer.
- **Transparent** and **No action**; **Show layer n** for a button that leads to a layer.

Buttons in grey with a small ▽ are transparent: the picture and the table show what they really do.
Transparent means: what the next layer below *that is switched on* does, usually layer 0. A
transparent gesture always takes layer 0's action.

### Stuck in a layer?

If a layer has no button that leads back, use **Back to layer 0 (drag scroll off)** in Kloopy's or
the gesture guide's tray menu. **Go to layer** beside it switches to any layer, as does a
right-click on a layer tab. `kloopy --layer 0` does the same from a keyboard shortcut. Switching
layers needs firmware that has it (Build & Flash); older Kloopy firmware only gets drag scroll and
sniper turned off. Unplugging the trackball always brings it back to layer 0.

Kloopy also warns before it happens: a layer that something switches on, with nothing there that
switches it off again, has a ⚠ on its tab and a line below the tabs. **Add a way back…** lets you
pick the gesture or button that becomes "Switch to layer 0". With "on every layer that doesn't use
it otherwise", one gesture on layer 0 is the way out of all of them, as unused gestures take layer
0's action. A gesture only counts where a button starts gestures, and only with the "Gestures per
layer" firmware: older gesture tables can't switch layers.

### One layer at a time

Right-click a layer tab:

- **Move this layer to** (an empty one) or **Swap this layer with** (one in use): buttons, gestures,
  wheel turning, LED colour and names go along, and every button, gesture or slot that switches to
  the layer gets its new number. The layers the trackball starts on (0, on the A+ also 1) stay.
- **Copy this layer to**: a second copy; what led to the first one still does.
- **Save layer to My Profiles** / **Export layer to a file**: a layer file with only this layer.
- **Load a layer into this one**: pick anything in the import window; from a file with several
  layers Kloopy asks which one. It opens as a preview.

### Preview

The main window shows a copy of your trackball with the file on top, under an orange bar. Nothing
is on the trackball yet. Changed buttons, gestures and wheels have a dashed orange frame, changed
layers a dot on their tab; "Now" shows what is on the trackball, "Preview" what it would become.

- **put it into**: the layer a single layer goes to. Kloopy suggests the layer with the same name,
  else an empty one. "Choose & map layers…" takes only some
  layers of a file with several, each into the layer you say.
- **Keep single things of yours**: right-click a button, gesture or wheel and choose "Keep mine", or tick it under "What
  changes". "Use the file's" takes it back. If the button needs a macro or slot that holds something else in the file, Kloopy
  says so and leaves it.
- **Get there with**: puts "Toggle layer" for it on a button or gesture of layer 0.
- Everything else works as usual, so you can change buttons, names, macros and settings first.
- **Put on trackball…** lists what changes, asks once, backs everything up and writes; Undo brings
  it back. **Save Preview as Profile…** keeps it for later, also without a
  trackball; switched to "Now", the button saves what is on the trackball instead. **Discard** forgets it.

Flashing, the live test and switching the trackball wait until the preview is closed.

![A layer file in the preview](screenshots/preview.png)

![Import window previewing a presets file](screenshots/import.png)

## Build & Flash

![Step 1 for the Nano 2: which firmware](screenshots/build-flash.png)

New firmware takes three steps:

1. **Choose** it: ready-made by Kloopy (Standard, Gestures per layer, All features, and on the Nano 2 Click / hold for
   gestures), a `.uf2` file from this computer, an earlier build, file or backup, or, in expert mode, your own
   build or Ploopy's original firmware.
2. **Check** it: what the trackball runs now, what the new firmware is, and anything to know first. Kloopy
   refuses damaged files and files for another chip or another Ploopy. If a file doesn't say which trackball
   it is for, you have to confirm it. These checks catch mistakes; they can't show that a file is safe.
3. **Flash** it: Kloopy backs up your buttons, macros and settings, restarts the trackball into its bootloader,
   copies the firmware, checks that the right firmware came back and puts back what was reset.

**Set Up Building…** (expert mode) shows what is missing for building your own firmware, one step at a time. You
don't need it for the ready-made firmware.

**Back up this trackball…** (Firmware page, expert mode, Linux and macOS) reads everything the trackball holds into a
file: the firmware, settings, buttons and macros. Flash that file later to get exactly this state back. Macros are
readable in it, so think before you share one.

**Copy to Another Trackball…** (File menu and Profiles page, while two of the same model are connected) puts one
trackball's buttons, gestures, macros, Tap / Hold and settings on the other. Press a button on the one to copy from,
then one on the one to overwrite. Every press lights up in its picture, so you can check the direction before you
confirm. Kloopy shows what differs, asks, backs up the one to overwrite, and can undo the copy. The firmware isn't
copied.

**Button test** (View menu, in expert mode also a button) opens a small window that stays beside every page. It shows each
connected trackball with the buttons you press, the gestures you make, and what they do. They also do it: keep the
pointer over an empty place.

**Name This Trackball…** (File menu, or the pencil beside the list) tells several trackballs apart. The name belongs to
the trackball and stays on this computer.

![Step 2: what the trackball runs now, and what it gets](screenshots/flash-check.png)

![Confirming the bootloader jump on the trackball](screenshots/flash-confirm.png)

Before the trackball restarts into flashing mode, it waits for you: hold any of its buttons
for 2 seconds without moving the ball. No program on the computer can switch it into
flashing mode on its own. If the 10 seconds pass, "Ask the Trackball Again" starts over;
a build option switches the jump off entirely (then: hold a button while plugging in).

### Training

**Training…** (Help menu, and a button on the Gestures page) leads you through six short exercises, each with
five steps at most:

1. **Directions:** flick the ball the way the wheel shows.
2. **Your gestures:** "Copy": which way? It asks for the gestures you have set on layer 0.
3. **Scrolling:** scroll with the ball to a mark and stop on it. Drag Scroll is switched on for this.
4. **Sniper:** click small targets, first at your normal speed, then with Sniper. Change either speed while you play.
5. **Acceleration:** click the same targets with pointer acceleration on and off, and try other values for all of its
   settings (with firmware 0.8.9 also the averaging), or the defaults. A dot on the curve shows how fast the ball rolls (KDE with the flat profile, Windows
   without “Enhance pointer precision”).
6. **Short and long:** flick into the inner or the outer ring, as long flicks with their own action need it. It shows whether
   your hand can tell the two apart. Choose 5 to 40 flicks for a round; the rounds add up. From 40 flicks on it says whether this
   can work for you, or how many more are needed. The flick distance is raised for it and put back.

**Finding your settings:** in most exercises you can change the setting that matters while you practise. After a round, say
how it felt; with your results, that leads to a suggestion. “Keep” stores a setting on the trackball, and without it
everything goes back to what it was.

There are also three **games**. The exercises and games are listed at the top: click one, or press its number, to go
straight to it.

- **Blind test:** two settings as A and B, without knowing which is which: pointer acceleration on and off, or two speeds for
  the pointer or for Sniper. Say which felt better, then see what it was.
- **Find your speed:** five targets, each with another pointer speed. After three rounds Kloopy suggests one.
- **Maze:** follow a path that gets narrower and narrower: a zigzag, stairs, waves, a snake or a spiral. Good for practising Sniper.

Before each exercise, a page shows with a moving picture what it is for and how to set it up, and tells you if one of your
buttons does it already. The last page compares your results with earlier rounds: your best, what still goes wrong (it is
asked more often next time), and how long you took. These statistics stay on your computer, and you can delete them there.

![Training: flick the ball the way the wheel shows](screenshots/training.png)

Kloopy saves a backup first. In the first two exercises the pointer stands still and no action is carried out. You don't
need to hold a button, but holding one works too. Space or Enter skips the whole exercise and Esc ends the training. To get the
pointer back, press P, or any trackball button twice quickly. Each button shows its key. Nothing is stored unless you choose to keep a setting
that you tried. If you press a button
that changes a setting itself, such as Cycle DPI, the last page says so. The gesture guide keeps quiet meanwhile. If the
acceleration or the short and long exercise, or a game, is cut off, Kloopy offers to put your settings back the next time the trackball connects.

### Settings memory: what "All features" changes

The trackball keeps settings, button map and macros in one small memory. The experimental "All features"
firmware (build option **More settings memory**) takes 224 bytes from the macros for more settings. The button
map and macros move, so the firmware starts with empty ones and Kloopy puts yours back. Going back to other
firmware loses the extra settings: export a profile first. Help (F1) has the details.

## Gestures per layer and the gesture guide

![A+ with the gestures-per-layer firmware: the Gestures page](screenshots/gesture-layers-aplus.png)

With the experimental build option **Gestures per layer** (Nano 2, A+, Adept), every layer
has its own 8 gestures. They are cells in the button map, set on the Gestures page: choose the
layer at the top. The page says which button starts gestures on that layer, and a right-click on a
direction copies, swaps or clears it. A gesture taps its action, so
actions that need a held button are greyed out there. A *Switch to Layer*
gesture makes layer 0 a menu: flick up for browsing, right for desktops, and so on, with a
gesture on each layer that goes back (`presets/layers/gesture-layers-nano2.json`).

Two keys make gestures without holding a button: **Gestures on / off** (the ball makes one gesture after the
other until you press it again, or don't move the ball for 3 seconds; the time can be set) and **Next flick is a
gesture**. A third, **Zoom with the ball**, sends Ctrl + scroll while held. They need Kloopy's firmware from 0.6 or later.

**Layer up** and **Layer down** go to the next or previous layer that has something on it, and round through the
normal layer. They work on buttons, gestures and, with the choice **Layers**, on the A+'s scroll wheels (firmware
from 0.6 or later).

| Nano 2: the gesture wheel | The gesture guide (`kloopy --hud`) |
|---|---|
| ![Nano 2 gesture wheel](screenshots/gesture-layers-nano2.png) | ![Gesture guide ring](screenshots/hud-ring.png) |

The **gesture guide** shows the gestures at the pointer while the gesture button is held a
moment: the direction the ball is rolling lights up, its full name shows in the middle of the
ring, and the one that fired flashes. It
names the active layer and your macros. It runs on its own (`kloopy --hud`), next to Kloopy
or without it, never takes the keyboard focus and lets clicks through. It needs firmware
with gesture events (on by default; a build option leaves them out); on KDE Wayland it uses layer-shell and a
one-shot KWin script for the pointer position, on X11, Windows and macOS an always-on-top
window. Its settings are in Kloopy under **View → Gesture guide…** (on/off, start at
login, delay, size, placement, opacity, and an optional panel of the layer's button actions
beside the ring). While it runs, a tray icon (menu bar on macOS) pauses it, opens those
settings or quits it; its tooltip says how many trackballs send gesture events. On Windows 11
new tray icons start in the hidden area (^), and on GNOME without the AppIndicator extension
there is no tray: the settings in Kloopy still work there. More screenshots, why it exists
and how its background process works: [GESTURE_GUIDE.md](GESTURE_GUIDE.md).

**The guide is optional.** Kloopy asks before it starts for the first time. You can change your answer at any time in
Settings, under "Gesture guide"; there, "In the background" also decides whether it starts when you log in and what
happens when you quit Kloopy.

**Layers for programs** (experimental, KDE Plasma on Wayland, macOS and Windows): the page **Layers for programs** gives a program its
own layer, for example Media for VLC. The trackball switches when the program comes to the front, and back when you
leave it. A layer you chose with a button stays until the next program from the list. A short delay keeps Alt+Tab from
switching on the way past a program. Programs on the ignore list, such as Kloopy itself, leave the layer as it is. Kloopy can also ask first, or show the layer's name briefly. This works with or
without the ring, and nothing is stored on the trackball.

**Copy and paste in a terminal:** Ctrl+C ends the running program there. The actions "Copy in a terminal" and "Paste in a
terminal" (Ctrl+Shift+C and Ctrl+Shift+V) are under Editing. Put them on a layer of their own and choose that layer for your
terminal in "Layers for programs"; then the same button copies everywhere.

Or without a layer, with firmware you build yourself (0.9, option **Safe shortcuts in a terminal**): tick **Send safe shortcuts while a terminal is in front** on the same page. The
trackball then sends Ctrl+Shift+C and Ctrl+Shift+V there by itself and holds back Ctrl+X, Z, D, S and W.

**Messages for buttons** (firmware 0.8.9): tick "Show a message" below the actions on the Buttons page and type a text, for
example "Screenshot". The guide shows it when you press the button. A Tap / Hold slot has one for each action. It says that
the button was pressed, not that it worked.

**Learn gestures** in the tray menu keeps the guide open while you try your gestures; any trackball button ends it. A
setting decides whether their actions are carried out meanwhile. The guide can also show the name of the action after a
quick gesture, and the layer's name when a wheel switches layers, each for a moment; both are in its settings.

**Several trackballs:** the guide listens to all of them, each with its own gestures and layers. There is one ring; it
shows the trackball whose gesture started last. The tray menu then has a submenu for each, by the name you gave it (or its model), with its own Go to layer,
Back to layer 0 and Learn gestures. Names of layers and macros belong to one trackball, so two of the same model can
have different ones.

With two or more trackballs, choose at the top of the guide's settings which one they are for. A trackball keeps only
what you change for it (shown in bold): whether the guide shows for it, the delay, size and placement, the panel, the
messages and learning. "Use the settings for all trackballs" forgets its own.

Kloopy and the gesture guide share one tray icon, the guide's. **Open Kloopy** and **Switch Profile** are in its menu;
switching backs up the trackball first and shows the result in Kloopy, where Undo takes it back. Kloopy has an icon of
its own while the guide isn't running or its icon is switched off, and always with **Keep running in the system tray
when closed** (Settings).

## Convert for another system

**Convert for Another System…** (File menu) is for a trackball that moves to a computer with another system. Choose what
the setup was made for and what it is for now, and whether to convert the whole setup or one layer into another. The
preview then shows three lists:

- **Please check** has the shortcuts without a single clear match. Take one of the suggestions with a click, change the
  action yourself, or tick it off. A key that is held for Ctrl or Cmd is here too, because only you know which one you
  mean. These buttons have a "?" in the picture.
- **Converted** shows the old and the new shortcut.
- **Unchanged** is what works the same everywhere.

Nothing is on the trackball until you click "Put on trackball…". Kloopy knows the usual shortcuts of each system, not
the ones you changed there.

## Log and live watch

![Nano 2 with the log pane](screenshots/nano2-log.png)

The log keeps every change Kloopy makes, along with warnings and errors. With **Watch
trackball** on, it also shows what happens on the trackball itself: button presses with the
action they trigger, drag scroll on and off, sniper, layer and DPI. Everything is also
written to `~/.config/kloopy/kloopy.log`.

## Platforms

Screenshots show Kloopy on KDE Plasma. On other desktops and on Windows and macOS the
KDE-only parts (this computer's mouse settings, the KDE layer Quick Setup) are hidden; see
[PLATFORMS.md](PLATFORMS.md) for what works where.

## Credits

Kloopy stands on the work of others:

- **[Ploopy](https://ploopy.co/)**: the open-hardware trackballs, and the
  [Ploopy QMK fork](https://github.com/ploopyco/qmk_firmware) with the A+, Nano 2 and
  Adept keyboard definitions and the A+ magnetic wheel driver. Kloopy is an independent
  project, not affiliated with or endorsed by Ploopy Corporation.
- **[QMK Firmware](https://qmk.fm/)** and its contributors: the firmware this project
  builds on (GPL-2.0-or-later).
- **[VIA](https://www.caniusevia.com/)**: the USB protocol Kloopy uses to read and write
  button maps and macros.
- **[drashna/qmk_modules](https://github.com/drashna/qmk_modules)** by Christopher
  Courtney (drashna), with burkfers and Wimads: the pointer acceleration module
  (`pointing_device_accel`), and the mouse gesture module (`pointing_device_gestures`, with
  tzarc) that Kloopy's gesture code is adapted from.
- **[plodah](https://github.com/plodah)**:
  [ploopy_viamenus](https://github.com/plodah/ploopy_viamenus) inspired several
  features, including lock-key and layer triggers for drag scroll, drag actions and the
  task switcher. The drag-scroll straightening and task-switch code is adapted from
  [plodah/qmk_modules](https://github.com/plodah/qmk_modules) (GPL-2.0).
- **[Obosob](https://github.com/obosob)**: the
  [Adept keymap](https://github.com/obosob/qmk_firmware/blob/2b1d6e6c31ac3ddf1e023143d46acafaac1103e5/keyboards/ploopyco/madromys/keymaps/obosob/keymap.c)
  that plodah's drag-scroll straightening is adapted from.
- **[Qt](https://www.qt.io/)** and **[PyQt6](https://www.riverbankcomputing.com/software/pyqt/)**
  (Riverbank Computing): the desktop UI.
- **[KDE Plasma](https://kde.org/plasma-desktop/)**: the desktop Kloopy is made for. Its
  per-device mouse settings come from KWin and libinput.
- **Raspberry Pi**: the RP2040 and its UF2 bootloader, which make flashing a file copy.

The project started as a prototype built with Google's Gemini agent. It was then developed
further with [Claude Code](https://claude.com/claude-code) (Anthropic); commits it helped
write carry a `Co-Authored-By` line.
