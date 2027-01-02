# Changelog

All releases are pre-releases. Downloads and full notes: [Releases page](https://github.com/tripbe/kloopy/releases).
"Firmware" means the trackball needs a flash to get the change; everything else is the app.

## 0.9.7 (not released yet)

- **MIDI: a button lets the ball turn a knob.** Press it, and rolling the ball turns that knob until you press it again or
  leave the layer; hold it and roll, and it ends when you let go. For each button you choose rolling up and down or left
  and right, and the other direction does nothing. Another button switches straight to its own knob, or to scrolling.
  Needs the "MIDI controls" firmware of this version.
- **MIDI: the A+'s wheels can go along with the ball's knob.** For each knob, choose what the left and the right wheel turn
  while the ball turns it, such as Gain and Attack while the ball turns Master. Afterwards the wheels do again what the
  layer says. The gesture guide names all three. Needs the same firmware.
- **New view "MIDI layer" on the page MIDI controls:** one list for each button of a layer, with **Suggest…** for a start,
  **Test** for your program's MIDI learn, and how to get to the layer and back.
- **New window "MIDI monitor":** shows what the trackball sends, as it happens, by the names of your controls. Keep it beside
  your music program to see whether a knob reaches the computer. In the View menu and on the page MIDI controls; works with
  any firmware that has MIDI controls.
- **Basic mode starts with an Overview page:** what every button, wheel and gesture does now, in plain words. A click leads
  to where it is changed.
- **A tour of your trackball:** a window that goes through it step by step, with the buttons in question lit in the
  picture: buttons, scrolling with the ball, wheels, gestures, the Control layer, and what to do when nothing works. It
  describes your trackball as it is set up and changes nothing. Offered once on the Overview page, and always in the Help
  menu.
- Basic mode gives a hint at the top of some pages, one at a time, until you click **Got it**.
- Basic mode's Pointer & Scrolling page has a field to try the speeds in: a dot to click, and a page to scroll.
- Basic mode asks before you replace the only left click, or the only way back from a layer.
- Basic mode shows only the layers in use, with **Add a layer…** for an empty one, and says how to get to a layer and back.
  Layers go by their names, and the A+'s setting buttons say what they do. Expert mode shows everything as before.
- The names you give MIDI controls no longer end up in Kloopy's log when you put one on a button.

## 0.9.6 (2027-01-02)

No new firmware: nothing to flash after 0.9.5.

- **Fixed: the window for choosing an icon froze for a long time on macOS and Windows** when many programs are installed
  ([issue 45](https://github.com/tripbe/kloopy/issues/45)). Kloopy read the same program icons many times over. Now it reads
  each one once, those in view first, and keeps them, so the window opens faster the next time.
- After a search in that window, the list of programs starts at the top again.

## 0.9.5 (2027-01-01)

- **MIDI controls**, in a ready-made firmware of their own: with "MIDI controls" flashed, the trackball is a MIDI
  device too and can turn knobs, play notes and press switches in music programs such as REAPER. Set up to 16 controls on
  the new page "MIDI controls", or start with a set for your program, and put them on wheels, buttons and gestures like any action. The ball
  turns knobs, too, while you hold a button or switched on and off. It types no keys. In firmware you build yourself it is
  an option, off by default.

## 0.9.0 (2027-01-01)

- **Fixed: copying one trackball's setup to another** could leave out the settings without a word when the trackball
  didn't answer for a moment. Kloopy now stops before it writes anything and says so.
- **Fixed: "Reset button map" on the Adept and the Nano 2** wrote Ploopy's drag scroll key instead of the one Kloopy's
  firmware comes with.
- **Fixed: profiles from another version of Kloopy.** A key whose name this version doesn't know is taken over by its
  number, and the preview says so. A damaged file gives a message instead of an error report.
- **Fixed: a macro with an empty key** could make a backup that Kloopy refused to load.
- **LED colours come back exactly** from profiles and backups; some were a step off before.
- **LED ring:** choosing a pulse now ticks Drag scroll and Sniper if no place was ticked, so that you see it. Until then no
  place is ticked, as on the trackball itself.
- **Fixed: a training that was cut off** always offers your settings from before, also on a trackball without a serial number.
- **Gesture guide:** a damaged settings file now means off, and the old file is kept. Unexpected errors are written to its
  log instead of ending it. If its settings can't be saved, it says so.
- **Layers for programs** come back after KWin was restarted. A trackball you just plugged in gets the program's layer; the
  others keep the layer you chose.
- **Use it with the keyboard:** Tab reaches the trackball picture, the gesture wheel and the on-screen keyboard; the arrow
  keys move over their parts, Enter chooses, and the menu key or Shift+F10 opens the menu. They have names for screen
  readers, too.
- **Layers for programs** says on its page whether switching works at the moment. New is a list of programs to ignore: while
  one of them is in front, the layer stays as it is. Kloopy itself is on it, so setting up a layer no longer switches it.
- **Building with GitHub Actions** no longer sends the name you gave the firmware options; it was visible in the public
  build log. Firmware that doesn't say which options it was built with is refused.
- **Saving files is safer** when Kloopy and the gesture guide save at the same moment.
- **Gesture guide: quicker and lighter.** It reads the trackball's gestures again when Kloopy changed something, not at
  nearly every gesture. On Windows and macOS it uses one connection for each trackball instead of two at times. On KDE its
  helper shortcut no longer shows up in System Settings; the old entry is removed once.
- **Gesture guide: number keys choose the layer.** While a ring is held open, the keys 0 to 7 switch that trackball to layer
  0 to 7, and the ring closes. Off by default, in the guide's settings; other programs don't get these numbers while the
  ring is open.
- **Fixed: "Layers for programs" got stuck on a layer with ball gestures.** Once the ball had moved there, leaving the
  program didn't switch back.
- **Safe shortcuts in a terminal** (a build option, off by default): while a terminal is in front, the trackball sends Ctrl+Shift+C and
  Ctrl+Shift+V instead of Ctrl+C and Ctrl+V (Cmd+C and Cmd+V on a Mac), and holds back Ctrl+X, Z, D, S and W, with a short
  message. Only in firmware you build yourself with the option "Safe shortcuts in a terminal"; then switch it on under
  "Layers for programs". Macros and the keyboard stay as they are.
- **Icons on the Gestures page**: every direction shows the icon the gesture guide shows for it, next to the ring. A click on it
  (or the key I) chooses another one; an action without an icon offers a plus.
- **172 icons instead of 36** for the gesture ring, arrows up and down among them, and a search field that finds icons and
  programs ("arrow", "sound"). Arrow keys, Page Up and Down, Delete, Save, Find, brightness and more now have an icon by themselves.
- **Your own pictures as icons** in the gesture ring: **Icon…** in the Assign pane, then **Add Picture…** (PNG, JPEG, ICO or
  SVG). Kloopy keeps a small copy on this computer; it isn't in profiles or backups.
- **The gesture guide's settings fit small screens.** They scroll, and the preview and Save stay in view. On Windows and
  macOS, scrolling there no longer changes the values under the pointer.
- **Layers for programs:** when you rename a layer that programs switch to, Kloopy asks whether they should use the new name.
  Before, they stopped switching without a word.
- **Gesture guide with two trackballs.** A ring held open on one no longer hides the other's gestures. When "Layers for
  programs" switches several trackballs at once, a gesture ring opens only on the one you use, and there is one message.
- **Windows: helper programs come from the usual places only.** Kloopy starts programs such as git or Docker for building
  firmware; Windows no longer looks for them in the current folder first.
- **Fixed: a key could stay pressed (firmware)** when the same Tap / Hold slot was on two buttons and both were held.
- **Damaged settings on the trackball (firmware)** can no longer freeze the pointer: every value is checked at the start.

## 0.8.9 (2026-12-30)

- **Fixed: some shortcuts were changed after switching to another system and back.** Win+Down could come back as
  Ctrl+End, Win+S as Ctrl+S and Win+Left as Home, after "Convert for Another System…" and also with "Switch to …". Kloopy
  now remembers what this computer had before you convert, and puts exactly that back.
- **Gesture guide: the full name in the middle of the ring.** Roll towards a gesture, and its name shows there in full,
  also for long flicks. The layer moves to a small line above it. The Minimal style now shows the long flick's action, too.
  The name already shows, fainter, while you roll towards a gesture, and turns solid when it would fire. In the guide's
  settings, "Name in the middle" changes that or switches it off.
- **Gesture guide: long names are cut less often.** A name that is too wide for its box gets a little smaller first. On
  Windows, "Prev Desktop" was shown as "Prev D…".
- **Gesture guide: themes.** Choose Nord, Solarized, Dracula or Breeze, or make your own: colours, how solid the background
  and the buttons are (the background down to nothing), line widths, corners and font. Kloopy warns when text is hard to
  read. Themes are small files you can export and share.
- **Gesture guide: icons.** Show icons, names or both. Actions such as Copy or Undo have built-in icons, a macro that
  opens a program shows that program's icon, and with "Icon…" next to an action's name you choose your own.
- **A layer for the program in front** (experimental, KDE Plasma on Wayland, macOS and Windows): for example your Media
  layer whenever VLC is in front, and back again afterwards. The guide can say so on the screen or ask first, and waits a moment so that Alt+Tab
  past a program switches nothing. Nothing is stored on the trackball. Set it up on the page "Layers for programs".
- **The gesture guide is optional.** Kloopy asks before it starts for the first time; if you use it already, nothing
  changes. Switched off, it no longer stays in the background or starts at login. The ring and the layers for programs
  can be used without each other.
- **Gesture guide: Esc closes the ring** that stays open for gestures without a held button (KDE Plasma on Wayland, macOS, Windows).
  Esc switches those gestures off on the trackball, also learn and practice. Only while that ring is open do other
  programs not get Esc; it is given back when the ring closes, and also if the guide crashes. Switch it off in the guide's
  settings.
- **Gesture guide: the ring held open no longer greys out** while the ball rests, which made it look switched off. Fading
  it is now a setting ("Fade the ring held open while the ball rests"), and then it stays more visible than before. With
  Esc taken, the ring says "Esc to end".
- **Copy and paste in a terminal** (Ctrl+Shift+C, Ctrl+Shift+V) are ready-made actions. With "Layers for programs" the same
  button can copy in a terminal, too, without ending the running program.
- **GNOME's own shortcuts:** Kloopy can convert a setup to and from GNOME, and on GNOME it offers macros, Tap / Hold actions
  and system switching that fit. GNOME used to be treated like KDE.
- Fixed: on a Mac the wheel's quick choices "Zoom" and "Undo / Redo" used Ctrl instead of Cmd, and on Windows "Redo" was
  the wrong shortcut. In the list of actions, Windows now has "Redo (Ctrl+Y)" first.
- **Separate vertical speed** (firmware): the pointer can move slower or faster up and down than sideways, from 25 % to
  250 %. Slow movements aren't lost. 100 % is as before.
- **Steadier acceleration** (firmware): the acceleration can go by an average of the last few milliseconds instead of each
  single report, so the pointer's speed jumps less. The movement itself isn't delayed. Off by default.
- **Messages for buttons** (firmware): the gesture guide can show a short text of your own when you press a button, such as
  "Copy" or "Screenshot", with Tap / Hold for each action. You type it below the actions on the Buttons page. The trackball
  only tells which button it was, never the key; the texts stay on your computer. "Copied" now also counts a copy with a
  button.
- **Any trackball button can end "Gestures on / off"** (firmware): a setting, off by default. The button that ends it does
  nothing else, as with "Learn gestures". Layers where the ball makes gestures are left out, as you need their buttons.
- **Settings is a page now,** last in the list on the left, instead of a window behind a button. "Layers for programs" is
  a page too. Both also work without a trackball.
- **Preview of a file: keep single buttons of yours.** Right-click a button, gesture or wheel and choose "Keep mine", or tick
  it under "What changes". "Use the file's" brings the file's action back.
- **Basic mode shows every layer,** the empty ones in grey. They replace the "+ Layer" button.
- **Gesture guide: the outer ring only when needed.** "Long flicks: Only when you get close" shows a long flick once you
  have rolled far enough for the short one.
- **Kloopy shows the keys of your keyboard.** With a German layout the on-screen keyboard, buttons and lists show Ö, Ü and <,
  in their real places, and the search finds them. For signs such as @ it offers a macro. A line below the keyboard says
  which layout is used and lets you change it. With a US keyboard nothing else changes, and what is stored stays the same.
- **On a Mac** it says Option and Cmd everywhere.
- **Macros have their name and an icon in the Assign pane:** rename a macro where you assign it, and choose its icon for the
  gesture guide. Tap / Hold slots, layer switches and long flicks can have an icon too. Kloopy says when the ring shows it.
- **Replace a saved profile with the current state** (Profiles page, More). Backups say in plain words why they were made,
  and files that can't be read are named.
- **Carry a profile over to another model,** for example from the A+ to the Adept. Open the file or saved profile; Kloopy asks
  which button becomes which and suggests the ones that do the same job. Gestures, macros, Tap / Hold slots, names and
  settings come along. Wheels, LEDs and the sensor's angle stay as they are. You see it all in a preview first.
- **Layer files take their Tap / Hold slots along,** with the macros those slots run. Importing puts them into free slots.
  The import window also says when a file has long flicks, and when your firmware can't use them.
- **"Update…" says what is new** in the firmware since the one on your trackball.
- **Building the firmware on a Mac** works and is documented (docs/BUILD_MACOS.md). Kloopy finds the compiler from QMK's
  installer by itself, and the build scripts no longer need Linux-only commands.
- **Build the firmware on Windows with Docker:** a step-by-step guide (docs/BUILD_WINDOWS.md). Kloopy now says what to do if
  its folder is a git worktree, which the container can't build from there.
- Fixed: on Windows, "Set Up Building…" in the installed app opened terminal windows again and again.
- Fixed: Cancel during a build on GitHub didn't stop it there, and Cancel showed "Build failed" first.
- "Set Up Building…" in the installed app says that it can only build on GitHub, and how to build on your own computer.
- The first download for a build says that it takes several minutes, and Kloopy names the real disk space a container build
  needs.
- Fixed: with "Layers for programs", the trackball could stay on a program's layer after you left the program.
- **Building on GitHub copes with a lost connection:** Kloopy asks GitHub how the build went instead of calling it failed.
  Cancel also stops the build on GitHub.
- **Backups say which trackball they are from,** by the name you gave it, and "Tidy Up" keeps the newest 30 of each trackball,
  not of each model. The file doesn't hold the serial number. The icons you chose from Kloopy's own set are in it too.
- Profile names in any language keep their letters in the file name, and files saved by Windows editors open.
- **Restoring a backup is exact now.** Macros and names you added later go, and the preview lists them. Before, they stayed
  and the preview said nothing differs. The same goes for your saved profiles. Files you export never delete anything of the
  person who imports them. Backups made by older versions don't say whether there were macros; Kloopy tells you then.
- **Profiles and exports are never saved without your macros silently.** If they can't be read, Kloopy asks.
- **Export:** you can leave the macros out, and see which ones type text that others could read. The text for usevia.app files
  said that they hold the button map only; they hold the macros too.
- **Mouse settings of the computer (KDE) in a file** are listed under "What changes", with a choice. They are off for files
  that aren't your own profiles.
- **Flashing from Ploopy's original firmware:** Kloopy shows before you start that you have to unplug the trackball and hold a
  button. It used to say "Don't unplug it".
- **Build recipes** with similar names no longer replace each other, and a changed recipe isn't shown under the old name.
- **Firmware backups** in the list show when they were made and the trackball's name.
- **Recording a shortcut** works with keys such as ö, ß and < if your layout is chosen in the settings, and with signs that
  need Shift. If a key can't be recorded, Kloopy says so.
- **Preview of a file:** the text of macros made for another keyboard layout is shown as it is typed.
- **Switching systems and Mod-Tap keys:** for a key that holds Ctrl and taps a letter, Kloopy now offers the version with
  Cmd on a Mac, and the other way round. Before, it only listed the key.
- **Credits:** Help → About also names plodah's ploopy_viamenus, which gave ideas for several features, and Obosob, whose
  keymap the drag-scroll straightening goes back to.

## 0.8.0 (2026-12-29)

- **More keyboard layouts for text in macros:** Belgian, Brazilian, Danish, Italian, Norwegian, Polish, Portuguese,
  Spanish, Swedish / Finnish, Swiss German, Swiss French and US International, besides US, UK, German and French. All were
  checked against the tables of Linux and Windows. A new layout is one small file.
- **Keyboard layout for shortcuts** (Settings): tell Kloopy which layout your computer uses, and Ctrl+Z on a button,
  gesture or wheel is Ctrl+Z on a German or French keyboard too. If shortcuts are affected, Kloopy lists them and asks
  first; Undo takes it back. No new firmware needed.
- **Text in macros for Macs:** 13 Mac keyboard layouts, such as German (Mac), where @ is Option+L. Each has nearly all
  of the characters typed with Option, such as … – “ ” ©. Kloopy recognises the Mac's active layout. On KDE it now suggests
  the layout that is switched on instead of the first in the list.
- **The training helps you find your settings:** change the setting during an exercise (Sniper, acceleration, scrolling,
  gestures, maze), say how it felt, and get a suggestion. Nothing is stored unless you choose Keep. For acceleration you
  can change all four values in any combination and try the defaults or your own with one click; Kloopy compares the sets
  you tried, and Keep stores a whole set at once. A dot shows the speed of the ball on the curve, and Kloopy suggests a first Offset from it (KDE with the flat
  profile, Windows without “Enhance pointer precision”).
- **Help for starting scripts:** give a button any free shortcut, and assign the same one in your system's settings.
- **One click to this computer's shortcuts:** plug a trackball set up for KDE into a Windows PC (or the other way round,
  or a Mac) and Kloopy offers to switch its shortcuts. It asks about unclear ones and remembers your answers on that
  computer. A backup is saved first, and Undo brings the old ones back.
- **Fixes in the firmware** (firmware, all from a code review): a Drag Action no longer keeps sending keys the wrong way
  after a fast roll; gestures come back on a gesture layer after a layer switch from the computer or after the training; a tap / hold
  key can't stay pressed when settings are reloaded; a tap / hold button can switch off its own drag scroll; resetting
  the settings no longer makes a later firmware clear the button map without need.
- **Nothing gets lost when an answer from the trackball does:** macros that couldn't be read are never overwritten with
  empty ones, a half-written macro isn't played and can be saved again, a button that couldn't be written isn't shown
  as saved, and a lost answer is no longer taken for "Ploopy's own firmware".
- **Undo, backups and files keep everything:** an exported copy of a saved profile or backup keeps gestures per layer;
  layer files bring along long flicks and the macros a wheel runs; an Undo that failed can be tried again; a preview
  stays open when no backup can be saved; Kloopy says which layers or gestures of a file don't fit; and a full disk no
  longer damages saved profiles or your names for macros, layers and actions.
- **Recording macros on other keyboards:** signs such as ( / @ # are recorded as what you typed, also on German, French,
  Spanish and UK keyboards. A key no longer stays pressed in the recording when Shift was let go first.
- **Training always gives your settings back,** also when a single answer from the trackball gets lost, and it
  doesn't undo what you changed since. "Find your speed", the maze and the acceleration exercise suggest something only
  when the difference is bigger than chance.
- **Dragging in the picture:** a drag that starts on an empty spot no longer moves the button you clicked before.
- **Undo leaves alone what was changed elsewhere,** for example on another computer, and a failed Undo shows what is
  really on the trackball. Kloopy also warns when a long flick leads to a layer without a way back.
- **"Copied" in the gesture guide:** a short message when a gesture really copied something, or after every copy, or
  never. You choose that and how long it stays in the guide's settings. The guide never reads what was copied. Works on
  KDE, X11 and Windows; other systems don't tell programs about a copy.
- **Gesture guide:** the ring no longer stays on screen after two quick gestures; Kloopy opens as a normal window from the
  guide's icon; a lost answer no longer makes the guide ignore a trackball; an open ring follows a layer change; and the
  settings show when a trackball has values of its own.
- **More care when switching systems:** shortcuts you left as they were come back exactly; Kloopy asks for the keyboard
  layout first if it matters, and about keys that mean something else on the other system; long flicks are converted
  with a single layer too.
- **Settings you change on the trackball itself** (DPI step, drag scroll, LED brightness) show in the window: the
  DPI step at once, the rest when you come back to it. They stay when you save something else there.
- **Safer flashing:** a bootloader drive that was there before is never used without asking, also when it wasn't mounted;
  mounting is tried again and says what went wrong; cancelling a container build really ends it. `flash-firmware.sh`
  now saves the settings too, asks before it goes on without a backup, and checks that the trackball comes back.
- **Previews of files from others show more:** long flicks, the second set of drag action keys and gestures that are
  switched off; more kinds of macros are marked to check first; and a name from the file never hides the real key.
- An LED idle time under 10 seconds no longer means "never".
- **City Shield, Marble Run and Meteors are no longer part of Kloopy.** They are to become a separate collection. The
  exercises and games inside the training stay.
- The Windows app is 8 MB smaller.

## 0.7.0 (2026-12-29)

- **Training.** Short exercises show what the ball can do: flick in the eight directions, find your own gestures,
  scroll with the ball and stop on a mark, hit small targets with Sniper, compare pointer acceleration on and off, and
  try short and long flicks. Three games go with it: a blind test of two settings, finding your pointer speed, and a
  maze. It is in the Help menu and on the Gestures page. Before each exercise, a moving picture shows what it is for
  and how to set it up, and the last page compares your results with earlier rounds. A backup is saved first, and
  nothing is stored unless you choose to keep a setting that you tried. Exercises that the trackball's firmware can't
  do are locked and say why.
- **Drag and drop everywhere**: drag macros and Tap / Hold slots onto a button, macros also onto a gesture. Drag one
  button onto another, or one gesture onto another, and they swap; between the picture and the gesture wheel it copies.
- **Show gestures** under the picture: the gesture wheel also on the Buttons, Macros and Tap / Hold pages.
- **City Shield, a game for the pointer** (Help → Games): stop falling rockets by pointing ahead of them. It practises
  moving far and stopping exactly, with your own pointer speed, and works with any firmware.
- **Marble Run, a game for the ball** (Help → Games): roll a marble over slopes, bridges, jumps and vanishing floors
  before the time is up. Five courses; needs Kloopy's firmware.
- **Meteors, a game for the ball** (Help → Games): roll sideways to turn the ship, forwards to fly, and fire with a trackball
  button or a key you choose. With two trackballs, one turns and the other flies. Settings are only changed while you
  play. No new firmware is needed.
- **Long flicks** (firmware, "All features"): a flick that goes further can do something else, so each layer has up to 16
  gestures. Off by default; switch it on and choose the actions on the Gestures page. The training finds out from where
  a flick is long for your hand.
- **Drag Scroll, Drag Action and Zoom on / off, without holding a button** (firmware): new actions, also for gestures.
  Any trackball button ends them, and so do some seconds without movement (adjustable).
- **Gesture guide: long flicks and on / off actions.** Directions with a long action get an outer field, which lights up
  when the flick is long enough. A short message says when Drag Scroll, a Drag Action or Zoom goes on and how to end it,
  and the tray icon has a mark meanwhile.
- **Names belong to one trackball.** With two of the same model, each has its own names for layers, macros and
  actions on a layer. Your names so far stay as the start for both. Copying one trackball to another takes them along.
  The gesture guide shows the names of the trackball you're using.
- **Gesture guide: every trackball in the tray menu.** With more than one connected, each has its own submenu by name,
  with its layers, Back to layer 0 and Learn gestures. Before, the entries were only for the one used last.
- **One tray icon instead of two.** While the gesture guide shows its icon, Kloopy no longer adds its own. The guide's
  menu can open Kloopy and switch the profile (Kloopy does it, with its backup and Undo). With "Keep running in the
  system tray when closed", Kloopy keeps its icon.
- **Gesture guide: settings per trackball.** With several trackballs, each can have its own delay, size, placement,
  panel, messages and learning, or have the guide off. The look, tray icon and pausing stay the same for all.
- **Firmware page: one list.** Ready-made firmware, files, your own builds and backups are now in one list, which shows
  what is on the trackball and what is newer.
- **Go back to the firmware before.** Kloopy keeps the ready-made firmware you flash (the last three per model) and
  offers the one before it with one button. This works for firmware flashed with 0.7 or later.
- **See what changes before flashing.** The check step lists the build options that differ and warns if you lose layers
  or your macros no longer fit.
- **Add firmware without flashing it**, with "Add File…" or by dropping a .uf2 file on the window. Kept firmware can be
  renamed, pinned so it is never tidied away, and deleted; expert mode also has notes, export and a filter.
- **See what a layer really changes.** Buttons, gestures and wheels that are transparent on a layer show what they do
  there, in grey with a small ▽, in the picture and in the All layers table. The layer's own ones stay in strong text.
- **Fixed:** the log and the button test could name the action of a layer that isn't switched on.
- **Trackball Info.** The Memory page now shows everything about a trackball: model, sensor, USB, firmware and its
  features, active layer, DPI and memory. It is in basic mode too and also works with Ploopy's own firmware. With several
  trackballs connected you can look at each one. "Copy for a Report" copies it without serial number or names.
- **Speed test.** On the Trackball Info page: how fast the firmware answers at rest and while the ball rolls, to compare
  firmwares. Results are kept on this computer. It also works with Ploopy's own firmware.
- **Convert a setup for another system.** Kloopy changes the shortcuts of your buttons, gestures, wheels, Tap / Hold
  slots and macros from KDE / Linux, Windows or macOS to one of the others: the whole setup, or one layer into another
  for a trackball you use on two computers. You see the result first, with a list of what to check.
- **Macros right at the button.** "Type a text…", "Open a program…" and "Several steps…" make a macro for the selected
  button, gesture or wheel, in basic mode too. Undo takes back the macro and the button together.
- **Open a program: choose from the programs installed** on this computer, or type a name as before.
- **Saving macros is easier to find.** The Macros page has a blue **Save Macros** button instead of "Done", and says when
  something isn't saved yet. On the Tap / Hold page it is **Save Slots**.
- **Edit a macro where it is used.** "Edit Macro…" opens just that macro, and asks first if other buttons run it too.
  The Macros page shows what runs each macro.
- **Try a macro after saving it.** Press the button, and Kloopy checks whether the text arrives as you wrote it. If your
  computer uses another keyboard layout, it offers to change the macro. For macros that open programs, "Wait Longer"
  gives slow computers more time.
- **Text in macros comes out right on German, UK and French keyboards**, with @, brackets and umlauts. Choose the
  computer's keyboard layout for each macro on the Macros page; Kloopy suggests one. Macros you have stay as they are
  until you choose. No new firmware is needed. Not on Macs yet, where some characters are on other keys.
- **Shortcuts in macros follow the keyboard layout too:** a recorded Ctrl+Z is Ctrl+Z on a German keyboard, no longer
  Ctrl+Y. This doesn't change shortcuts directly on a button.
- **Macros:** "Set on selected button" also writes the macro to the trackball. When another window interrupts a
  recording (Win+R, Alt+Tab), no lone Win or Alt key stays in the macro.
- **Fixed: Kloopy crashed when it quit**, after its window had closed. Your settings were not affected.

Good to know:

- "Open a program…" waits a moment for the launcher (Alt+F2, Win+R or Cmd+Space). If it opens too slowly on your computer,
  click "Wait Longer" in the Try It window.
- A macro is only on the trackball after you click "Save Macros".

## 0.6.0 (2026-12-28)

- **A "?" beside eleven settings**, from pointer acceleration to the LED ring, opens a small window that says what the setting
  is for and what to try first. It stays open while you change things. The one for acceleration draws a curve that
  follows your values; drag scroll and gestures have a short animation.
- **Help → Kloopy Help** (F1): what to do when the trackball isn't found, flashing stops, buttons are gone, or
  the pointer doesn't move. It works offline, and a Help button opens the right topic when no trackball is
  found, a flash fails, or your buttons couldn't be put back. **Copy Details for a Report** collects the
  versions for a bug report, without personal data, and shows them first.
- **Drop a file onto the window**: a profile, layer file or VIA layout opens as a preview, macro presets open
  the import window, and firmware (`.uf2`) opens the check page. Nothing is written or flashed by the drop.
- **Add to My Profiles** in the import window keeps a layout for later without previewing it first.
- A backup or profile from older firmware no longer changes settings that firmware didn't have, such as the soft
  colour changes of the LED ring. Yours stay as they are.
- What reading a file left out is listed in the import window and in the preview.
- **Importing a profile with gestures per layer** says so when the firmware has no room for them, instead of dropping
  them silently. `--import-json` keeps them when it does have room, and refuses files that hold single layers.
- **Gestures without holding a button** (firmware): the key "Gestures on / off" lets the ball make gestures, one
  after the other, until you press it again. "Next flick is a gesture" does it for one flick. The gesture
  guide stays open meanwhile, and turns faint when the ball rests.
  It switches itself off after 3 seconds without movement; the time can be set, or "never".
- **Layer up / Layer down** (firmware): two keys for buttons, gestures and scroll wheels that go to the next or
  previous layer. They skip empty layers and go round through the normal one, so there is always a way back.
- **Scroll wheels can do more** (firmware): switch layers, play macros and use Kloopy's own keys, not only send keys.
- **Learn gestures** (firmware): a new entry in the gesture guide's tray menu keeps the guide open while you try
  your gestures. A setting decides whether their actions are carried out. Any trackball button ends it.
- **The action's name after a quick gesture**: the gesture guide can show it for a moment when the ring didn't
  appear. Off by default; switch it on in the guide's settings.
- **Left-handed** on the A+ now mirrors your own layout, buttons and both wheels, on every layer. It used to switch to a
  fixed layout on layer 1. If you use that older setting, Kloopy offers to convert it; until then it keeps working.
- **Layer 1 of the A+ is a normal layer** (firmware): you can move, swap and clear it, and it is empty by default. If it
  still has the old left-handed layout and you don't use it, Kloopy offers to clear it. The key on layer 2 that
  changed the hand is no longer there by default.
- **Restore this layer's defaults…** in the right-click menu of every layer tab.
- **Moving and swapping layers** takes the LED effect and "the ball makes gestures here" along.
- **Which firmware file is on the trackball**: the Firmware page says when Kloopy flashed it and from which file, and
  whether it was flashed some other way since. New firmware also reports the time it was built, so two builds from
  one day can be told apart (firmware). Files from disk that you flash are kept, so you can go back to them.
- **Unplugging the trackball or putting the computer to sleep** no longer blocks saving: Kloopy reconnects by itself
  when the same trackball is back, and changes that wait for Save are kept.
- **The window fits small and enlarged screens**, for example Full HD at 175 %. Buttons at the top that don't fit move
  into a "More" menu, and the trackball's picture gives way to the page beside it.
- **Windows**: Kloopy no longer starts a second gesture guide, or waits about 5 seconds at the start, when the guide
  of 0.5.0 is still running. Best quit the old guide before you update.
- **Flashing keeps your settings, too**: holding a button while plugging the trackball in resets everything on it.
  Kloopy used to put back only buttons and macros after such a flash; now it also restores the settings. Before you
  flash, it names the settings and the gestures per layer that the new firmware has no place for.
- **Several trackballs and the gesture guide**: the tray menu says which trackball its entries are for. When one ends
  "Gestures on / off" and another still has it on, the ring opens for that one.
- **Set up building** (Expert mode): shows step by step what is missing to build your own firmware, with the commands.
  The installed app can now build in your own copy of Kloopy on GitHub; before, only the project's owner could.
- **Copy one trackball to another** of the same model (File menu, Profiles page): buttons, gestures, macros, Tap / Hold
  and settings. A button press on each says which is which, you see what differs, and the one to overwrite is backed
  up first. The copy can be undone.
- **Name your trackballs**, for example “Desk” and “Travel”. The gesture guide's tray menu
  uses it, too. The name stays on this computer.
- **Button test in its own window**: it stays open beside every page and shows all connected trackballs, the
  buttons you press, the gestures you make, and what they do. Before, it showed nothing on most pages.
- **Two trackballs of the same model**: Kloopy knows them apart by their serial numbers, also while
  flashing, and never reconnects to the other one by itself.
- **Back up a trackball's firmware** (Expert mode, Linux and macOS): Kloopy reads all of it, together with its settings,
  buttons and macros, into a file in the firmware list, and can flash it again. On Linux it needs the new udev rule.
- **Scrolling a page changes nothing on it**: the wheel used to turn number fields, lists and sliders it passed over,
  and with saving at once the change went straight to the trackball.
- **Flashing waits until you let go** (firmware): the trackball restarts for flashing only once every button is
  released. If one was still held when the new firmware started, all settings could be erased, above all on the Nano 2.
- **Your gestures move along** when you change between firmware with one set of gestures and with gestures per layer.
  Until now the factory gestures took their place, after a flash and when importing a profile.
- **One flash window at a time**: asking again brings the open one to the front. While a trackball is flashed, the main
  window waits, so nothing else can write to it, and a bar at its top says so.
- **Follow trackball**: a switch beside the layer tabs. When the layer changes on the trackball, the window goes to
  it, too. Off by default. A line under a tab always marks the layer the trackball is on.
- **The layer's name when a wheel switches layers** (firmware): the gesture guide shows it for a moment, in the
  layer's colour. In the guide's settings, choose Off, wheels only or every layer change, and for how long.
- **Zoom with the ball** (firmware): hold the key and roll. It sends Ctrl + scroll; there is one with Cmd for macOS.
- **More settings memory** (firmware, experimental): a build option that takes 224 bytes from the macros for a second
  Drag action set, a pause after each Drag action, and layers where the ball makes gestures. The new
  ready-made variant "All features (experimental)" has it together with gestures per layer. Going back to other
  firmware loses these extra settings, so export a profile first; Help (F1) explains what changes.
- **Macros page**: "+ Start a Program…" adds the steps that open a program by its name. Keys are chosen from the
  same picker as on the Buttons page, "Edit Step…" changes the selected step, and the texts are clearer.
- **Recording macros**: recording stops and says so when another window takes the keyboard (for example after
  Alt+F2), instead of silently missing the rest. Typed words become one text step. Characters a macro can't
  hold, such as ü, are named instead of dropped.
- **Fixed in macros**: typing 5 as a key added B, and editing a text step lost its line ends. On macOS, recorded
  shortcuts had Cmd and Control swapped.
- **Shortcuts on the drawn keyboard**: click Ctrl, Shift, Alt or Meta, then a key, for example Alt and F2. To choose
  such a key by itself, click it and then "Only Alt"; one click used to be enough.
- **Fixed on the Buttons page**: Enter in the empty search field could assign an action you didn't choose.
  A scroll wheel's settings are now on the right, above the actions, so nothing covers the picture any more.
- **Copy to other layers…** on a scroll wheel now copies what turning it does, too, not only pressing it.
  Layers whose turning changes layers start unticked, as that may be your way back.
- **Swapping and copying a wheel's turning**: "Swap with" between the two wheels swaps pressing and turning, and a
  wheel's right-click menu has **Copy turning** and **Paste turning**, for the other wheel or another layer.
- **usevia.app files work both ways**: layouts exported by Kloopy open in usevia.app, with your macros, and its
  files are read with theirs.
- **Presets for media playback**: a layer for the A+, the Adept and the Nano 2.
- **Fixed: the Calculator action** sent the key for the file manager. Assign it again if you use it.
- **Quitting Kloopy** asks whether the gesture guide should keep running or quit too, and can remember the answer
  (Settings). Quitting from the menu or tray during a flash now asks first, as closing the window did.
- **Starting Kloopy again** brings the open window to the front, also from the tray, instead of opening a second one.
- **Flashing** only takes the drive of a board with the trackball's chip (RP2040), not that of other boards.
- **Windows**: the gesture guide can't start twice any more and comes back after an update. Only when you update from
  0.5.0 it doesn't yet: start Kloopy once, or sign in again. An update no longer
  switches start at sign-in on again, and the uninstaller asks you to quit Kloopy first.
- **macOS**: start at login says so when Kloopy hasn't been moved to the Applications folder yet; it couldn't work.
- "Read again" next to the trackball list is now called **Find trackballs**, because it also looks for them.
- **After flashing**, Kloopy also compares the build date, so "Done" isn't shown when the trackball still runs
  an older build of the same firmware.
- **Security:** on computers with several users, only you can reach Kloopy's windows and gesture guide now.
  Names and notes from imported files are always shown as plain text, so they can't change how a
  question looks before something is written to the trackball. Only actions dragged inside Kloopy can be
  dropped on a button.
  A damaged or malicious layout file can no longer freeze Kloopy with its macros, and the settings folder is readable
  only by you from the start.
- **Start at login** works from folders with special characters in their name (`%`, `$`), and always starts
  Kloopy itself, also when it was opened from another program's AppImage.
- Kloopy no longer flashes its ready-made firmware when the checksum list is missing.
- Reading the button map ignores answers meant for another program.

## 0.5.0 (2026-12-25)

- **Basic and expert mode**, with one switch at the top right and in Settings. Basic mode has common
  actions as tiles with a search, sliders in place of numbers, only the layers you use ("+ Layer" adds
  one), and no key codes. Expert mode shows every setting. Switching changes nothing on the trackball, and
  basic mode says when an expert setting is in use. Kloopy asks once which one you want.
- **What Kloopy's firmware adds**: on stock firmware, basic mode's locked pages lead to a window that explains
  what you gain, what happens and what to know, before the installer opens.
- **LED ring in both modes**: blinking, soft changes, pulsing, the colours for scrolling, gestures and blinks,
  and switching off when unused are in basic mode too. Switches that need another one say so.
- **Firmware page** in both modes: what the trackball runs (variant or own build, and when it was built),
  flashing ready-made firmware, and loading a firmware file of your own. Building and Ploopy's original
  firmware are there in expert mode. The memory report has its own page, Memory.
- **Flashing in three steps**: choose the firmware, check it, flash it, each on its own page. The check page
  says what the trackball runs now and what the file is. Cancel works at any point; while the trackball
  waits for you to hold a button, it stops waiting too.
- **Gestures have one place**: the Gestures page. The picture on the Buttons page shows only the buttons, and is
  bigger. In expert mode the full list of actions is next to the gesture wheel; a right-click on the wheel
  copies, swaps or clears a gesture, when each layer has its own.
- **Gesture guide: pie slices and themes**: a new style draws the gestures as slices, like the wheel on the
  Gestures page. Every style comes dark, light, like the desktop, in high contrast, with the highlight in the
  layer's colour, or in your own colours. The guide's settings show a preview.
- **No trackball plugged in**: Kloopy says so, looks for one by itself, and offers to try it without one. If Linux
  doesn't give access to a trackball, the page shows what to do.
- **What changes**: a preview lists in plain words what it would change, and how to get back from a new layer.
- **Settings side by side**: Pointer & Scrolling in expert mode uses two or three columns when there is room.
- **Models not tested yet** (Classic, Thumb, Mouse) say so; basic mode doesn't offer Kloopy's firmware for them.
- **Firmware files have new names**: `kloopy-aplus-standard.uf2` for ready-made ones, `kloopy-aplus-own.uf2` for your
  own builds, `stock-aplus.uf2` for Ploopy's original. Files with old names still work.
- **Safer flashing**: the backup is taken from the trackball right before flashing, and without one nothing is
  flashed. Kloopy refuses incomplete files and firmware for another Ploopy, asks before it uses a bootloader
  drive that may belong to another board, and says "Done" only when the trackball is back with the kind of firmware that is in the file.
- **More for the LED ring** (A+, needs the new firmware): own colours while Sniper or Caps Lock is on,
  dimming instead of switching off when unused, and the pulse speed. The ring wakes up at once.
- **Firmware reports its build date**, so Kloopy can say when a ready-made file is newer or older.
- **An LED effect for each layer** (A+, new firmware): breathing, flash, rainbow, steady or "Follows the ball"
  (brighter the faster you roll) for every layer, the base layer too, or the same one for all of them.
- **A colour for each direction of the ball** (A+, new firmware): with "Follows the ball", choose what the ring
  shows while you roll up, right, down or left. Diagonals mix two colours; at rest it shows the layer's.
- **LED themes**: Work, Calm, Party and Follows the ball set the whole LED ring page in one go; your colours
  and the brightness stay.
- **Drag and drop**: drag an action from basic mode's tiles onto any button or gesture in the picture (the
  list in expert mode could do this already). The Gestures page has its own tiles, in both modes: drag one
  onto a direction of the wheel, or click the direction and then the action.
- **Pages by task instead of tabs**, in a list on the left: Buttons, Gestures, Pointer & Scrolling, LED ring,
  Profiles, in expert mode Macros, Tap / Hold and Memory, and set apart at the end Firmware. DPI, drag scroll, acceleration, the
  wheels and this computer's mouse settings are now together on Pointer & Scrolling.
- **A number field next to every slider** in expert mode, now also for scroll speed and drag scroll
  straightening, and in the gesture guide's settings.
- **You choose how changes are saved** (new Settings window). At once, the default: every change is on the
  trackball right away, and Undo now also takes back wheel, gesture, LED, DPI, drag scroll, tap/hold and
  macro changes. Or when you click Save: changes wait, and a bar lists them with Save and Discard.
  "Apply & Save to Trackball EEPROM" is gone; macros and tap/hold slots have a Done button.
- **Quitting asks about unfinished macros and slots** instead of dropping them, also from the menu and the
  tray icon. "Keep running in the system tray" moved to Settings and is remembered.
- **Pointer acceleration is easy to find.** The trackball's own acceleration (by drashna, burkfers and
  Wimads) now says what it does, each number has an explanation, the mouse settings page points to it, and
  when it's on Kloopy offers to switch off KDE's own acceleration, so the two don't add up.
- Fixed rare crashes at the start and after copying a layer or renaming an action.
- **One word for one thing** in the main window: "Kloopy firmware", "Button test", "Read again", "Nothing".
- **Your own names for actions.** Call Shift+Meta+S "Screenshot" once, in the new Name field of the
  Assign pane or with a right-click on an action, and the name shows on every button, gesture and
  wheel that uses it, and in the gesture guide; or only on one layer (Space = "Play / Pause" on a
  VLC layer). "My names" lists them. Profiles and layer files
  carry the names they use. Stored in Kloopy; nothing changes on the trackball.
- **Gesture guide: every layer has a name.** Layers you didn't name in Kloopy show the same
  default name as Kloopy's layer list (e.g. A+ "Base (Left)", "Control"), in the ring and on
  the layer-switch gestures, instead of "Layer 2".
- **See a file in Kloopy before it is on the trackball.** Importing a profile or layer file now opens
  it as a preview in the main window, under an orange bar: every button, gesture, wheel and layer
  as usual, with what changes marked. Switch between "Now" and "Preview", pick the layer it goes to
  and the button that leads there, change what you like, then "Put on Trackball…", save it as a
  profile, or discard it. Nothing is written before you confirm.
  Saved profiles open the same way; the tray icon's Switch Profile still writes at once.
- **A new import window.** It opens with the Kloopy collection, by name instead of by file: pick "VLC"
  and Kloopy takes the version for your system, trackball and firmware. With a search field, and a
  list for your own profiles and one for the automatic backups ("2026-12-24 13:49 · before importing
  …"), so a backup can be looked at and restored. Any GitHub folder still works.
- **A new Profiles tab.** Your profiles with date and contents ("8 layers · 2 macros · settings"),
  newest first, with search; rename, duplicate, notes, export, and delete to the trash. **Backups**
  shows every automatic backup and why it was made, to look at, restore or keep as a profile. "Tidy
  Up…" keeps the newest 30 of each trackball.
- **One Export window:** choose the layers and the format (Kloopy file, or VIA layout for
  usevia.app) first, then the place. Saved profiles and backups can be exported too.
- **Right-click a button or gesture**, in the picture or in "All layers". "Same on the layers above"
  makes it transparent there, for a button that always does the same; "Copy to other layers"; copy
  and paste an action; swap two buttons; and jump to the layer a button leads to. Buttons that may
  be your way back from a layer start unticked.
- **Stuck in a layer? (Firmware)** Kloopy's and the gesture guide's tray menus have "Back to layer 0
  (drag scroll off)" and "Go to layer"; also with a right-click on a layer tab and as
  `kloopy --layer 0` for a keyboard shortcut. With older firmware it turns drag scroll and sniper
  off, but can't switch the layer.
- **Warns about layers without a way back.** When a button or gesture switches a layer on and nothing
  there switches it off again, its tab shows ⚠ and a line under the tabs says why; the preview says
  so too before writing. "Add a way back…" makes a gesture or button "Switch to layer 0", or one
  gesture for every layer.
- **Gesture guide on KDE:** clicking the tray icon again brings the open settings window to the front
  instead of opening another one.
- **Single layers: move, save, load.** Right-click a layer tab. "Move this layer to" takes everything
  along (gestures, wheel turning, LED colour, names) and changes every key that leads to the layer;
  "Swap this layer with" exchanges two layers in use. "Save layer to My Profiles", "Export layer to
  a file" and "Load a layer into this one" (also one layer out of a whole profile). "Copy this layer
  to" now copies wheel turning and names too. In the preview, "Choose & map layers…" gives every
  layer its own target, and a layer's keys for its own number follow it.
- **App layers for VLC and Kdenlive**, for Linux, Windows and macOS and all three trackballs.
- **LED changes you haven't saved stay unsaved.** Choosing a wheel preset used to store them along with
  the wheel, and "Discard" left them on the ring until the trackball was unplugged.
- **File windows remember the last folder**, for each kind of file, and start in Kloopy's own.
- **Importing and applying whole profiles, fixed.** Importing all layers of a profile left out its
  macros, and layer names were lost at the next start. "Apply to Trackball" in the Profiles tab
  overwrote everything without asking; it is a preview now. The automatic backup before it, and Undo after it, now
  cover the macros, custom firmware settings and names too, not only the button map.
- **macOS: a native Apple silicon app** (`Kloopy-<version>-macos-arm64.dmg`), next to the Intel
  one. It doesn't need Rosetta, which Apple is phasing out after macOS 27. Both run on macOS 11+.

## 0.4.0 (2026-12-23)

- **On-screen gesture guide: new looks.** The tray icon shows the active layer ("L1" in the layer's
  colour, its name in the tooltip), and so does the middle of the ring. New styles: *labels only*
  (no circles) and *minimal* (only the action you're flicking towards). The ring's edge can take
  the layer's colour (on the A+ its LED colour). The panel beside the ring can be a picture of the
  trackball as Kloopy draws it; on the A+ it also shows what the wheels do on that layer. Text size,
  the shortcut keys on or off, and the ring above, below or beside the pointer.
- **Gesture guide debug log** also records per gesture how many moves came and how long the ring
  took to show them.
- **Build & Flash from a git worktree** (developers): the QMK container build works there now.
- **Gestures follow your latest movement** (firmware): the movement since you pressed the gesture
  button is capped at twice the flick distance. Rolling in circles no longer makes the gesture (and
  the on-screen guide's line) slower and slower to turn; a plain flick fires as before.
- **Cloud build:** before starting, Kloopy checks that the branch you're on exists in your GitHub
  repo. If it doesn't (for example a local branch in a fork), it says to push it or switch to
  `main`, instead of a build GitHub refuses. If your checkout has commits that aren't pushed yet,
  it notes that the cloud builds what's on GitHub.

## 0.3.3 (2026-12-22)

- **LED ring fade** (A+, firmware): colour changes fade over about 0.2 s instead of jumping, and the
  confirmation blinks become soft pulses. On by default; switch it off on the LED Ring tab.
- **LED ring pulse** (A+, firmware): the ring can pulse while you're in a chosen state: drag scroll,
  a gesture, a layer other than the base, or sniper mode. Two styles: *Breathing* (a slow fade in
  and out) or *Laser flash* (a sharp flash that falls back slowly). Off by default. Older settings
  stay as they were.
- **Sniper mode** now updates the LED ring straight away.
- **macOS:** after a flash, Kloopy reconnects to the trackball and restores the button map. It used
  to stop with "the app could not reconnect to the trackball", because macOS gives the trackball a
  new address every time it reconnects ([#20](https://github.com/tripbe/kloopy/issues/20)).
- **Cloud build:** if GitHub refuses to start the build (you cloned the repo instead of forking
  it), Kloopy says how to fork it and turn on Actions, instead of a bare "HTTP 403".
- New: this changelog.

## 0.3.2 (2026-12-20)

- The installed apps include the list of firmware variants again, so **Flash Ready-Made
  Firmware** and its variant choice are back (missing since 0.3.0; running from source wasn't
  affected).
- Gesture guide on KDE Wayland: **Settings…** opens as a normal window instead of full screen.
- The gesture guide is quiet by default; **Write a debug log** (or `KLOOPY_DEBUG=1`) gives `hud.log`.
- Windows: `kloopy-cli --check` works when its output is piped or redirected.

## 0.3.1 (2026-12-20)

- The gesture guide starts with Kloopy when the firmware sends gesture events. It works in the
  AppImage on KDE Wayland, and it's much lighter in the background: it waits for the trackball
  instead of checking it every 50 ms ([docs/hud-performance.md](docs/hud-performance.md)).
- **Flash Ready-Made Firmware** offers each variant; the Custom Firmware tab shows which one the
  trackball runs.
- Example and demo profiles moved to `presets/`.

## 0.3.0 (2026-12-20)

- **On-screen gesture guide** (`kloopy --hud`): a ring around the pointer shows what each gesture
  does while the gesture button is held. It has a tray icon and can start at login.
- **Gestures per layer** (experimental firmware variant): 8 gesture cells per layer in the button map.
- **Ready-made firmware variants**: Standard, Gestures per layer, Click / hold for gestures (Nano 2).
- **Demo profiles** for KDE Plasma, GNOME, Windows 11 and macOS; **layer import and export**.
- Help › About Kloopy; Windows 11 gesture presets; two programs on one trackball work on Windows
  and macOS.

## 0.2.1 (2026-12-19)

- Fixed a rare crash while a window or menu opens.

## 0.2.0 (2026-12-19)

- Reworked interface: LED colour picked from the ball (A+), a keyboard page in the Assign pane,
  scroll-wheel settings for both directions, layer tabs with colours and names, an **All layers**
  table, macro names on the buttons, drag and drop, and a marker for unsaved settings.

## 0.1.1 (2026-12-19)

- macOS app: importing from GitHub works again (it failed with a certificate error).

## 0.1.0 (2026-12-19)

- First public pre-release: the Kloopy app for Windows, macOS and Linux, plus custom QMK firmware
  for the A+, Nano 2 and Adept. Button map, layers, macros, tap/hold, mouse gestures, drag scroll,
  DPI / sniper, rotation, scroll wheels and LEDs over USB; Import with preview; Build & Flash
  (local, container or GitHub Actions); a 2 s button hold before the trackball enters flashing mode.
