# What the settings are for

<!-- id: sniper -->
## Sniper

Sniper makes the pointer slow while you hold a button, for small targets: the edge of a window, one pixel in a picture, a text cursor between two letters. Let go and the normal speed is back.

**When it helps:** you like a fast pointer, but sometimes need a steady hand. **When you may not need it:** with pointer acceleration on, slow movements are precise anyway.

**What to try first:**

1. On the Buttons page, give a button the action **Sniper / Precision DPI**. There is also a version that switches on and off with a press, so you don't have to hold it.
2. Try a **Sniper DPI** of about a third of your normal speed. Still too fast? Lower it.

<!-- id: drag-scroll -->
## Drag scroll

While drag scroll is on, the ball scrolls instead of moving the pointer. It is quicker than a wheel in long pages, and it goes sideways too, in tables or a timeline.

**What to try first:** give a button the action **Drag Scroll**, hold it and roll the ball. If you scroll a lot, choose "Toggle" at **The button works as**: press once to start and once more to stop.

- **Scroll divisor:** the speed. Lower is faster. Sideways has its own.
- **Invert:** if it scrolls the wrong way for you.
- **Vertical only:** never scrolls sideways.
- **Straightening:** keeps you on a straight line, but still lets you scroll sideways on purpose. Try 75 %.
- **End drag scroll when any other button is pressed:** handy with "Toggle", so you don't stay in it by mistake.
- **"… On/Off" ends after:** the actions **Drag Scroll On/Off**, **Drag Action On/Off** and **Zoom On/Off** work without holding a button, so a gesture can start them too. Any trackball button ends them, or this long without movement.

**Starting by itself:** drag scroll can also come on with a wiggle of the ball, with Caps, Num or Scroll Lock, or while a layer is active. That saves a button, which helps most on the Nano 2.

**The pointer doesn't move any more?** Drag scroll is probably still on. Press its button again.

<!-- id: acceleration -->
## Pointer acceleration

Move the ball slowly and the pointer moves more slowly still, so small targets are easy to hit. Move it fast and you get the full speed you set, to cross the screen in one go. The trackball does this itself, so it is the same on every computer.

**When it helps:** you want one speed for both precise work and large screens. You may not need the Sniper button any more.

**When to leave it off:** in games, or if you want the pointer to always travel the same distance.

**What to try first:** switch it on, leave the values as they are and use it for a day. Then change one value at a time, in Expert mode:

- **Takeoff:** how the pointer starts to speed up. Low is gentle, high is sudden.
- **Growth rate:** how soon it reaches full speed. Higher is sooner.
- **Offset:** how fast the ball must move before the pointer speeds up, in inches per second.
- **Minimum factor:** the speed for very slow movements. 0.20 is a fifth of the full speed. Too sluggish? Raise it.

Use only one acceleration: switch off the one in your system.

<!-- id: drag-action -->
## Drag action

While you hold the button, rolling the ball presses keys instead of moving the pointer: one key for each direction, again and again as you roll. For example up and down for the volume, left and right for the desktops.

**How it differs from a gesture:** a gesture does one thing for one flick. A drag action repeats, so it suits anything you turn up or down or step through.

**What to try first:** give a button the action **Drag Action**, hold it and roll.

- **Roll up, down, left, right:** the key for each direction.
- **Step size:** how far you roll for one key. Too jumpy? Raise it.
- **Pause after a key:** stops one long roll from skipping several desktops. About 300 ms is good for desktops; none is best for volume.

<!-- id: task-switcher -->
## Task switcher

Switches between windows with a button, like Alt+Tab on the keyboard. Press once for the last window; press again quickly to go on to the next one.

**Why it isn't just a shortcut:** the window list only stays open while Alt is held. The trackball holds it for you for a moment after each press, so you can step through the list.

**What to try first:** give one button **Task Switch Next** and, if you like, another one **Task Switch Previous**.

- **Modifier** and **Key:** what your system uses. Alt and Tab on Windows and most Linux desktops, Cmd and Tab on a Mac (Cmd is called Meta here).
- **Hold after release:** how long you have for the next press. If the list closes too soon, raise it.

<!-- id: wheel-turning -->
## Turning the wheels, layer by layer

Each wheel can do something different on each layer. On layer 0 it may scroll, on a layer for videos change the volume, and on a layer for drawing zoom.

**What to try first:** choose a layer, then what each wheel does there. With custom keys you set one key for each direction: CW is clockwise, CCW is the other way. "Preset…" has the usual ones.

**When to leave it:** if you use only layer 0, set that one and forget the rest.

On the Buttons page you can also click a wheel in the picture and set it there. A right-click copies what it does, also to other layers, or swaps it with the other wheel.

Speed and direction are further down, under Scroll wheels. They are the same on every layer.

<!-- id: wheel-resolution -->
## Scroll resolution

An ordinary mouse wheel scrolls in notches, a few lines at a time. The wheels here can report much smaller steps, so the page glides instead of jumping.

- **Auto** is right for almost everyone: smooth on Linux and Windows, notches on other systems.
- **Force Hi-Res Smooth:** only if Auto scrolls in notches on Linux or Windows. A Mac doesn't know these small steps and would scroll far too fast.
- **Hi-Res Off:** one notch per tick. Choose it if a program scrolls much too fast or not at all, or in games where one notch should switch one weapon.

If scrolling is only too fast or too slow, change the scroll speed above instead.

<!-- id: gestures -->
## How gestures work

Hold the gesture button and flick the ball: each of the eight directions does something, such as going back or showing all windows. One button gives you eight actions, and your hand stays where it is.

**What to try first:** load the recommended gestures and switch on **Show the gestures on the screen**. The actions then appear at the pointer while you hold the button, so you don't have to remember them.

- **Gestures on:** the main switch. Off keeps your gestures, but the ball doesn't make them.
- **Four directions only:** if you often hit a diagonal by mistake.
- **Blink the LED ring:** confirms that a gesture was made.
- **Flick distance:** how far the ball has to roll. Gestures happen by accident? Raise it. You have to flick too hard? Lower it.
- **"Gestures on / off" ends after:** that key lets you make gestures without holding a button. This is how long the ball may rest before the pointer is back.

**Long flicks:** with "A long flick can do something else" on, a flick that goes further has its own action. Choose **Long flicks** above the wheel to set them. **Long from** is the distance where long begins; the exercise "Short and long flicks" in the training finds yours. A direction without a long action does its short one.

**Gestures on a layer:** on the layers you tick, the ball always makes gestures and the pointer stays where it is. Make sure something on that layer leads back.

<!-- id: layers -->
## Layers and "transparent"

A layer is a second set of actions for the same buttons, like Shift on a keyboard. You are normally on layer 0. A button can take you to another layer, for as long as you hold it or until you press again.

**When it helps:** you want more actions than you have buttons, or a set for one program, such as a video editor. **When you don't need it:** if the buttons you have are enough, stay on layer 0.

**Transparent** means: on this layer, the button does what it does on layer 0. (If a second layer is switched on in between, that one comes first.) The picture shows that action greyed out, with a small ▽. So you only change the buttons that should be different, and clicking still works everywhere.

**What to try first:** pick an empty layer, change one or two buttons there and leave the rest transparent. Then give a button on layer 0 the action that leads to it.

**Always keep a way back:** a button or gesture on that layer that leads to layer 0. Kloopy shows ⚠ on the tab when there is none. If you are stuck, unplug the trackball and plug it in again: it starts on layer 0.

<!-- id: led-ring -->
## LED ring

The ring shows what the trackball is doing without you having to look at the screen: which layer you are on, whether drag scroll or Sniper is on, and that a gesture was made.

**What to try first:** choose a **Theme**. It sets everything here in one go, except the colours and the brightness. Then give the layers you use colours that are easy to tell apart.

- **Brightness:** lower it if the ring is too bright or distracting. Or switch off **LED ring on**: everything else works the same without the ring.
- **Own colour while...:** drag scroll, Sniper and Caps Lock can each have a colour, so you notice when one is still on.
- **Blink to confirm a change:** a short blink when a button changes something, for example the pointer speed.
- **Soft colour changes and blinks:** fades instead of jumping.
- **Pulse:** the ring gets brighter and darker while one of the ticked states is on. Harder to miss than a colour.
- **Off when unused:** the ring goes dark when you don't use the trackball. With **Dim instead of off** you still see the layer.

**Colours:** click one to change it. Each layer can also have its own effect. "Follows the ball" is brighter the faster you roll, and can show a colour for each direction.

<!-- id: tap-hold -->
## Tap / Hold

One button, up to four actions: one for a tap, one for holding it, one for a double tap, and one for a tap followed by a hold. Useful when you run out of buttons, above all on the Nano 2.

**What to try first:** middle click on tap and Ctrl on hold. A tap still clicks; holding the button while you turn a wheel zooms.

1. Choose a slot and set its actions, then click **Save Slots**. An action can be anything: a mouse button, a key, a macro, a layer, gestures or drag scroll.
2. On the Buttons page, give a button the action **Tap / Hold → Slot 1**.

**Hold means:**

- **time:** it counts as a hold once you have pressed long enough. Simple, but the hold starts a little late.
- **use:** the hold starts at once. If you did nothing with it, letting go sends the tap instead. Best for Ctrl, Shift, gestures and drag scroll. Only Tap and Hold work with this, not the other two.

**Timing:** how long a press may last to count as a tap. Your taps turn into holds? Raise it.

With a double tap or a tap followed by a hold set, a single tap waits briefly to see whether more follows. Leave both empty on a button that has to be quick.

<!-- id: midi-controls -->
## MIDI controls

Music programs can be controlled over MIDI, the language of keyboards and mixers. With the firmware that has MIDI controls, the trackball is such a device too: a wheel turns a knob in the program, a button switches something. It types no keys, so it also works while you type in a text field or use single-key commands.

**What to try first:** start with the set for your program, then put **Volume** or **Pan** on a wheel.

- **Knob:** up and down, for volume, pan, zoom or scrubbing. It nudges the value from where it is. The trackball only sends, so it doesn't know where that is.
- **Note:** sounds while the button is held, like a piano key.
- **Fixed value:** one value when you press and, if you like, another when you let go. For switches such as record or mute.

**A MIDI layer:** every button of one layer chooses what the ball does. This needs the firmware "MIDI controls" from 0.9.7 on.

1. Choose a layer in the tabs, not the first one, and open **MIDI layer** on this page.
2. Click **Suggest…** for a start, or choose for each button: **Ball: Volume**, **Ball: Scroll**, a note or a fixed value. If the layer has actions already, Kloopy shows what would change and asks.
3. Keep a button with **Leave this layer**. "Ways out" and "Getting there" below say how you get off the layer and onto it.

Press **Ball: Volume** and rolling the ball turns the volume. Press it again, or leave the layer, and the ball moves the pointer. Hold the button and roll, and it ends when you let go. Another button switches straight to its own knob. Beside each knob you choose **↕ up / down** or **↔ left / right**; the other direction does nothing. The gesture guide can show which knob is on.

**Three knobs at once (A+):** while the ball turns a knob, each wheel can turn another one, such as Gain and Attack while the ball turns Master. Select the knob in the list of controls and choose them under **While the ball turns this knob**. The choice goes with the knob, so every button for it brings the same wheels along. When the ball's knob ends, the wheels do again what the layer says.

**Turn two knobs with the ball at once:** on any trackball, also those without a wheel.

1. Choose the knob under **Ball ↕** (rolling up and down) or **Ball ↔** (left and right), or one for each.
2. Give a button or gesture the action **MIDI ball (while held)** or **MIDI ball on / off**. Both are in the group "MIDI controls". While it is on, the ball turns the knobs instead of moving the pointer.

Switched on, it ends by itself after the ball has rested for a while. That time, and how far to roll for one step, are on the page Pointer & Scrolling. It is the same as **Drag action** there, so that can only do one of the two.

**Teach your program (MIDI learn):**

1. In the program's settings, switch the trackball on as a MIDI input. In REAPER it is under Preferences, in the list of MIDI inputs, where it also needs to be allowed for control messages.
2. Start "MIDI learn" there for the thing you want to control.
3. In Kloopy, select the control and click **Test**. The program catches it.

**Goes only one way, or jumps?** Then the program reads the knob in another form. Change **Sent as** here, or the mode in the program, so that both say the same. REAPER calls the forms Relative 1, 2 and 3 as well.

- **REAPER:** Relative 1. The same choice is in its MIDI learn window.
- **Ardour and LMMS:** Position. They expect a knob that says where it stands, so the trackball counts from 0 to 127 itself. It starts in the middle after you plug it in, and the first turn can make the value jump.
- **Qtractor:** Relative 2. Its volume only goes up this way; pan works.

**What does the trackball send?** Click **MIDI monitor…** on this page, or choose it in the View menu. The window shows each control with its last value and direction, lights up the ones that send, and lists every event below. It only listens, so keep it open beside your music program. If a control shows up there and nothing happens in the program, look for the reason in the program.

**Nothing arrives?** Close other programs that use MIDI, as on Windows often only one can use a device. Then unplug the trackball and plug it in again.
