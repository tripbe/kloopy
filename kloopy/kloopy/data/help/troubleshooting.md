# Troubleshooting

Two things help surprisingly often: unplug the trackball and plug it back in, then start Kloopy again. Unplugging deletes nothing; your settings are stored on the trackball.

If nothing here helps, please [report it on GitHub](https://github.com/tripbe/kloopy/issues). Say what you did and what you saw. In Kloopy, click **Copy Details for a Report…** below and paste the text into the report.

<!-- id: not-found -->
## Kloopy doesn't find my trackball

**Nothing is found**

1. Plug the trackball straight into the computer, without a hub, and try another USB port.
2. Try another cable. Some cables only charge and carry no data.
3. Does the ball move the pointer? If not, the problem is the cable, the port or the trackball, not Kloopy.
4. Close other programs that talk to the trackball, such as VIA or a browser tab with usevia.app.

**"Kloopy can't open your trackball"**

- **Linux:** the system has to give you access once. The message shows the command to run in a terminal. Afterwards, unplug the trackball and plug it back in.
- **macOS:** open System Settings, then Privacy & Security, then Input Monitoring, and allow Kloopy. On older versions it is in System Preferences under Security & Privacy. Then quit Kloopy and start it again.
- **Windows:** no permission is needed. Close other programs that use the trackball and plug it in again.

Right after flashing, the message can appear for a moment. Kloopy tries again by itself.

<!-- id: flash-stuck -->
## Flashing doesn't work or stops halfway

Your trackball isn't broken. The part that receives new firmware can't be overwritten by flashing, so you can always start again.

**The trackball waits for you**

Before flashing, Kloopy asks you to hold any button of the trackball for 2 seconds without moving the ball, and then to let go. You have 10 seconds. If they are over, click **Ask the Trackball Again**.

**No drive named RPI-RP2 appears**

Start flashing mode by hand: unplug the trackball, hold the button below, and plug it back in while you hold it. Then let go.

- **A+:** Button #1, at the lower left (not a wheel)
- **Nano 2:** its only button
- **Adept:** the bottom-left button (left click)
- **Classic:** the back button, at the lower left
- **Thumb:** the middle button
- **Mouse:** the rear side button (back)

**This resets the trackball:** buttons, macros and all settings go back to their defaults, even if you flash nothing. If Kloopy started the flash with the trackball connected, it puts them back afterwards. If the flash was cancelled or failed, import the newest backup from before it: open the **Profiles** page and choose **Backups**. The 2-second hold resets nothing.

On Linux the drive may have to be opened once in the file manager.

**Kloopy says that more than one drive is connected**

Another device is in flashing mode too. Unplug it and start again. Never copy trackball firmware to another device: it can damage it.

**It goes back into flashing mode after the flash**

The button was still held when the new firmware started. That starts flashing mode again and resets the settings. Let go of the button, unplug the trackball and plug it in again without holding a button. The new firmware is already on it, and if the window is still open, Kloopy puts your buttons, macros and settings back.

**The trackball doesn't come back**

1. Wait. Windows can take more than a minute to set it up again.
2. Unplug it, plug it back in and click **I've Replugged It — Check Again**.
3. If it still doesn't move the pointer, start flashing mode by hand as described above and flash again.

Windows may say that a device was removed, or offer to scan and fix the drive. Both are harmless; close the messages.

**The old firmware is still running**

Kloopy says so when the trackball reports an older build than the file. Unplug it and plug it back in. If nothing changes, flash again and start flashing mode by hand.

<!-- id: map-gone -->
## My buttons, macros or settings are gone after flashing

New firmware can empty the button map and the macros, and holding a button while plugging the trackball in resets everything. Kloopy saves all of it before every flash and puts them back afterwards, if **Put my buttons, macros and settings back after flashing** is ticked.

If they are still missing:

1. Open the **Profiles** page and choose **Backups**.
2. Select the newest backup from before the flash.
3. Click **Preview**, check it, and click **Put on trackball…**.

Kloopy also makes a backup before every import and before every profile switch. If you flashed with another program, there is no backup from that moment, but an older one may help.

**Only the macros are missing:** firmware with more settings memory has a little less room for macros. If they no longer fit, Kloopy says so and leaves them in the backup. Shorten or delete some, then try again.

<!-- id: settings-memory -->
## What changes with the "All features" firmware

The trackball has one small memory for everything: settings, button map and macros. "All features (experimental)" makes the part for settings bigger, by 224 bytes, and takes that from the macros. The extra gestures for each layer need a little of that room too.

- **While flashing:** the button map and macros move to another place, so the firmware starts with empty ones. Kloopy saves them before and puts them back afterwards. Leave **Put my buttons, macros and settings back after flashing** ticked.
- **Macros:** there is less room. If yours no longer fit, Kloopy says so and leaves them in the backup.
- **Your other settings** stay: pointer speed, scrolling, LEDs and Tap / Hold.
- **Going back** to "Standard" or "Gestures per layer" loses the extra settings: the second Drag action set, the pauses, and the layers where the ball makes gestures. Export a profile first. When you flash "All features" again, import it to get them back.

Flash it with Kloopy. Other programs don't save and restore your buttons.

<!-- id: stuck-mode -->
## The pointer doesn't move, or the buttons do something else

The trackball is probably in another layer, in drag scroll, or making gestures.

1. Unplug the trackball and plug it back in. It then starts in its normal state.
2. If you have another mouse or a touchpad, you don't need to unplug it: right-click the icon of Kloopy or of the gesture guide next to the clock (macOS: in the menu bar) and choose **Back to layer 0 (drag scroll off)**.
3. If it still scrolls, check whether Caps Lock, Num Lock or Scroll Lock is on. They can switch drag scroll on.

So that it doesn't happen again:

- **Layers:** a layer that you switch to needs a button or a gesture that leads back, for example "Switch to Layer 0". Kloopy warns you when there is none.
- **Drag scroll:** it can be locked with a double tap, by shaking the ball, by a layer, or by Caps Lock, Num Lock or Scroll Lock. Look at the drag scroll settings on the **Pointer & Scrolling** page.
- **Gestures on / off:** press the same button again to get the pointer back, or don't touch the ball for 3 seconds.

<!-- id: gesture-wrong -->
## A gesture does nothing, or the wrong thing

Gestures need Kloopy's firmware. The **Firmware** page shows what your trackball runs.

- **Nothing happens:** hold the gesture button, roll the ball, and let go of the button. Without the roll, nothing is sent. If it needs too much movement, lower **Flick distance** on the **Gestures** page.
- **The wrong direction:** switch on **Four directions only** on the **Gestures** page. The diagonals are then left out.
- **The action does nothing in one program:** the shortcut may not exist there. Try the same shortcut on the keyboard.
- **The action works on one computer only:** shortcuts for desktops, windows and screenshots differ between Linux, Windows and macOS. Choose the action for your system.
- **It depends on the layer:** with the "Gestures per layer" firmware every layer has its own gestures. Choose the layer at the top of the page.

<!-- id: guide-missing -->
## The gesture guide doesn't appear

The guide is the ring that shows your gestures while you hold the gesture button.

1. Open **View**, then **Gesture guide…**, and check that **Show the guide** is on.
2. Look for the guide's icon next to the clock. It may be paused. Its tooltip says whether a trackball reports gestures.
3. Hold the gesture button a little longer. The guide waits a moment, so that it doesn't get in the way of quick gestures.
4. If no trackball reports gestures, the firmware is too old or was built without them. Flash the ready-made **Standard** firmware on the **Firmware** page.

On some Linux desktops, such as GNOME with Wayland, the ring can appear in another place than the pointer. Programs aren't allowed to choose the place there.

<!-- id: macro-wrong -->
## A macro misses keys or types the wrong text

- **The recording stopped early:** Kloopy can only record what you type while its own window is in front. Alt+F2, for example, opens another window. To open a program, use **Open a program…** when you choose an action for the button. Add other missing parts with **+ Text…** and **+ Key / Shortcut…**.
- **The program doesn't start, or letters are missing:** the macro is faster than the computer. Select the button, click **Edit Macro…**, select the wait before the text, click **Edit Step…** and make it longer. **Wait Longer** in the window that tries the macro does the same.
- **You want to start a script, or no launcher should open:** put a free shortcut on the button, for example Shift+F12, and give the same shortcut to the script or program in your system's settings. That needs no macro.
- **Some characters are wrong:** a macro's text is made for one keyboard layout. If your computer is set to another one, some characters come out different, for example y and z. Click **Edit Macro…** and choose the computer's layout. **Try It…** tells you which one fits. Kloopy has no layouts for Macs yet. Shortcuts in the macro follow the layout too. Shortcuts directly on a button don't: there, Ctrl+Z becomes Ctrl+Y on a computer with a German keyboard.

<!-- id: setting-missing -->
## I can't find a setting

- **Basic mode shows only the common settings, and only the layers in use.** **Add a layer…** beside the tabs brings an empty
  one. For everything else, switch to **Expert** at the top right. Switching changes nothing on the trackball.
- **Some settings need Kloopy's firmware.** With Ploopy's original firmware you can change buttons, layers and macros, but not gestures, LED colours or pointer settings.
- **Some need newer or other firmware.** Separate gestures for each layer need "Gestures per layer". A second drag action, and layers where the ball makes gestures, need "All features". Both are experimental and are on the **Firmware** page.
- **Some need the hardware.** Only the A+ has an LED ring and magnetic wheels.

<!-- id: back-to-stock -->
## Going back to Ploopy's original firmware

You can go back at any time.

1. Save your settings first: on the **Profiles** page, click **Save Current…**.
2. Get Ploopy's firmware for exactly your model, from Ploopy.
3. On the **Firmware** page, click **Add File…**, pick the `.uf2` file, then click **Flash…** and follow the steps. In expert mode you can also build Ploopy's firmware there.

Gestures, LED colours and pointer settings don't work with the original firmware. If you flash Kloopy's firmware again later, load your saved profile to get everything back.
