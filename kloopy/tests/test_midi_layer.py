"""The "MIDI layer" view of the MIDI controls page: every button of a layer chooses what the ball does."""

import logging
import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from test_saving import Base

import test_saving
from kloopy import keycodes, midi_controls as mc
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.midi_controls import FIXED, KNOB, NOTE
from kloopy.midi_layer_view import suggestion
from kloopy.pages import EXPERT

LAYER = 3
LEAVE = 0x5260 | LAYER  # TG(3)


class LayerBase(Base):
    KW = {"midi": True}

    def setUp(self):
        real = MockPloopyDevice
        patch = mock.patch.object(test_saving, "MockPloopyDevice", lambda **kw: real(**{**kw, **self.KW}))
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(keycodes.set_midi_labels, {})
        super().setUp()
        self.win.set_ui_mode(EXPERT)
        self.win.show_page("midi")
        self.win.layer_combo.setCurrentIndex(LAYER)
        self.view = self.panel.midi_layer_view

    def fill_question(self, button):
        """Answer "Fill the layer" with this button; returns the list its texts are collected in."""
        seen = []

        def run(text):
            seen.append(text)
            return button == "Fill layer"

        self.win.ask_fill = run
        return seen

    def test_one_undo_step_also_with_a_full_list(self):
        self.win._write_single_keycode(LAYER, 0, 0x00D1)
        for i in range(40):
            self.win._write_single_keycode(LAYER, 1, 0x0004 + i)
        before = [list(r) for r in self.win.keymap]
        steps = len(self.win._undo_stack)
        self.fill_question("Fill layer")
        self.view.btn_suggest.click()
        self.assertNotEqual(self.win.keymap, before)
        self.assertEqual(len(self.win._undo_stack), steps)  # full: the oldest went
        self.win._undo()
        self.assertEqual(self.win.keymap, before)

    def test_cancel_leaves_no_controls_behind(self):
        slots = self.panel.cfg.midi.slots
        slots[:] = [None] * len(slots)
        self.win._write_single_keycode(LAYER, 0, 0x00D1)
        before = [list(r) for r in self.win.keymap]
        self.assertEqual(len(self.fill_question("Cancel")), 0)
        self.view.btn_suggest.click()
        self.assertEqual(self.win.keymap, before)
        self.assertFalse(any(self.panel.cfg.midi.slots))

    def choose(self, row, text):
        combo = self.view.choices[row]
        i = combo.findText(text)
        self.assertGreaterEqual(i, 0, f"{text} is not offered")
        combo.setCurrentIndex(i)
        combo.activated.emit(i)

    def offered(self, row=0):
        combo = self.view.choices[row]
        return [combo.itemText(i) for i in range(combo.count())]

    def key(self, col):
        return self.win.keymap[LAYER][col]


class ViewTests(LayerBase):
    def test_it_opens_with_the_layer_of_the_tabs(self):
        p = self.panel
        self.assertEqual(p.midi_view_stack.currentIndex(), 0)
        self.assertTrue(p.midi_views.button(0).isChecked())
        self.assertIn("MIDI layer: ", self.view.title.text())
        self.assertEqual(len(self.view.choices), 8)  # the A+'s six buttons and two wheel presses
        self.assertEqual(self.view.choices[0].currentText(), "As the layer below: Left Click")
        p.midi_views.button(1).click()
        self.assertEqual(p.midi_view_stack.currentIndex(), 1)
        self.win.show_page("buttons")
        self.win.show_page("midi")
        self.assertEqual(p.midi_view_stack.currentIndex(), 1)  # it stays where the user put it

    def test_the_starting_layer_is_not_offered(self):
        self.win.layer_combo.setCurrentIndex(0)
        self.assertTrue(self.view.box.isHidden())
        self.assertFalse(self.view.lbl_base.isHidden())
        self.assertFalse(self.view.btn_suggest.isEnabled())
        before = [list(r) for r in self.win.keymap]
        self.win._midi_layer_suggest()
        self.assertEqual(self.win.keymap, before)

    def test_a_button_lets_the_ball_turn_a_knob(self):
        self.panel.add_midi_set("reaper")  # Volume, Pan, Scrub
        self.assertIn("Ball: Volume", self.offered())
        self.choose(0, "Ball: Volume")
        self.assertEqual(self.key(0), mc.ball_key(0))
        self.assertEqual(self.view.directions[0].currentIndex(), 0)
        self.choose(1, "Ball: Pan")  # by rolling left and right, as its fader goes
        self.assertEqual(self.key(1), mc.ball_key(1, True))
        self.assertEqual(self.view.directions[1].currentIndex(), 1)
        way = self.view.directions[0]
        way.setCurrentIndex(1)
        way.activated.emit(1)
        self.assertEqual(self.key(0), mc.ball_key(0, True))
        self.choose(0, "Ball: Scrub")  # another knob keeps the direction
        self.assertEqual(self.key(0), mc.ball_key(2, True))
        self.assertIsNotNone(self.view.tests[0])
        self.assertIsNone(self.view.tests[2])

    def test_scroll_press_leave_and_nothing(self):
        self.panel.add_midi_control(NOTE)
        self.panel.add_midi_control(FIXED)
        self.choose(0, "Ball: Scroll")
        self.choose(1, "Press: MIDI 1")
        self.choose(2, "Press: MIDI 2")
        self.choose(5, "Leave this layer")
        self.assertEqual([self.key(c) for c in (0, 1, 2, 5)], [mc.BALL_SCROLL, mc.FIRST_KEY, mc.FIRST_KEY + 2, LEAVE])
        self.assertIsNone(self.view.directions[1])
        self.assertIn("press button 6.", self.view.lbl_out.text())
        self.choose(5, "As the layer below: Middle Click")
        self.assertEqual(self.key(5), 0x0001)
        self.choose(5, "Nothing")  # really nothing, not what the layer below has
        self.assertEqual((self.key(5), self.view.choices[5].currentText()), (0x0000, "Nothing"))
        self.assertNotIn("Ball: MIDI 1", self.offered())  # a note can't be turned

    def test_a_new_knob_asks_only_for_its_name(self):
        self.panel.add_midi_set("ardour")
        like = self.panel.cfg.midi.slots[0]
        self.win.ask_midi_name = lambda what: "Reverb"
        self.choose(2, "New knob…")
        new = self.panel.cfg.midi.slots[3]
        self.assertEqual((new.kind, new.name, new.relative), (KNOB, "Reverb", like.relative))
        self.assertEqual(self.key(2), mc.ball_key(3))
        self.assertEqual(self.view.choices[2].currentText(), "Ball: Reverb")
        self.win.ask_midi_name = lambda what: None  # cancelled
        self.choose(3, "New note…")
        self.assertEqual((self.key(3), self.panel.cfg.midi.slots[4]), (0x0001, None))
        self.assertEqual(self.view.choices[3].currentText(), "As the layer below: Drag Scroll (A+)")
        self.win.ask_midi_name = lambda what: "Pan"
        self.choose(3, "New knob…")
        self.assertEqual(self.key(3), mc.ball_key(4, True))

    def test_another_action_stays_and_leads_to_the_buttons_page(self):
        self.win._write_single_keycode(LAYER, 1, 0x00D1)
        self.win._refresh_canvas_and_summary()
        self.assertEqual(self.view.choices[1].currentText(), "Left Click")
        self.assertNotIn("no left click", self.view.lbl_out.text())
        self.choose(4, "Any other action…")
        self.assertEqual((self.win.page, self.win.selected_col), ("buttons", 4))

    def test_suggest_fills_the_layer(self):
        self.win._midi_layer_suggest()  # no controls yet: it brings Volume, Pan and Scrub
        self.assertEqual([c.name for c in self.panel.cfg.midi.slots[:3]], ["Volume", "Pan", "Scrub"])
        self.assertEqual(self.win.keymap[LAYER][:6], [mc.ball_key(0), mc.ball_key(1, True), mc.ball_key(2),
                                                      mc.BALL_SCROLL, 0x0001, LEAVE])
        self.assertIn("press button 6.", self.view.lbl_out.text())
        self.assertIn("nothing leads here yet", self.view.lbl_there.text())
        self.win.btn_undo.click()  # one step back takes the whole fill away
        self.assertEqual(self.win.keymap[LAYER][:6], [0x0001] * 6)
        self.win._midi_layer_suggest()
        self.win._write_single_keycode(0, 2, LEAVE)
        self.win._refresh_canvas_and_summary()
        self.assertIn("press button 3 on the first layer", self.view.lbl_there.text())

    def test_a_layer_with_actions_is_filled_only_after_asking(self):
        self.panel.add_midi_set("reaper")
        self.win._write_single_keycode(LAYER, 1, 0x00D2)
        before = list(self.win.keymap[LAYER])
        seen = self.fill_question("Cancel")
        self.win._midi_layer_suggest()
        self.assertEqual(self.win.keymap[LAYER], before)
        self.fill_question("Fill layer")
        self.win._midi_layer_suggest()
        self.assertEqual(self.key(1), mc.ball_key(1, True))
        self.win.btn_undo.click()
        self.assertEqual(self.win.keymap[LAYER], before)
        self.assertIn("2  Top Left: Right Click → Ball ↔: Pan", seen[0])
        self.assertIn("1  Lower Left: as the layer below → Ball ↕: Volume", seen[0])

    def test_ways_by_the_layer_below_and_by_a_layer_tap_key(self):
        self.win._write_single_keycode(0, 3, 0x5260 | LAYER)  # on the first layer, and through it on this one
        self.win._refresh_canvas_and_summary()
        self.assertIn("press button 4.", self.view.lbl_out.text())
        self.assertIn("press button 4 on the first layer", self.view.lbl_there.text())
        self.win._write_single_keycode(0, 3, 0x4004 | LAYER << 8)  # layer-tap: A, and this layer while held
        self.win._refresh_canvas_and_summary()
        self.assertIn("hold button 4 on the first layer", self.view.lbl_there.text())
        self.assertIn("let go.", self.view.lbl_out.text())

    def test_no_way_out_is_said(self):
        self.win._write_single_keycode(0, 2, LEAVE)  # a way in
        self.choose(5, "Ball: Scroll")  # the button that left the layer on its way in does something else now
        self.win._write_single_keycode(LAYER, 2, mc.BALL_SCROLL)
        self.win._refresh_canvas_and_summary()
        self.assertIn("no button leaves this layer", self.view.lbl_out.text())
        self.assertTrue(self.view.lbl_out.text().startswith("⚠"))

    def test_test_sends_the_rows_control(self):
        self.panel.add_midi_set("reaper")
        self.choose(0, "Ball: Pan")
        sent = len(self.dev.midi_sent)
        self.view.tests[0].click()
        self.assertEqual(len(self.dev.midi_sent), sent + 1)
        self.assertEqual(self.dev.midi_sent[-1][1], 10)  # Pan's controller number

    def test_names_stay_out_of_the_log(self):
        with self.assertLogs(level="DEBUG") as logs:
            logging.getLogger("kloopy").debug("start")
            self.win.ask_midi_name = lambda what: "Geheim"
            self.choose(0, "New knob…")
            self.choose(1, "Ball: Geheim")
            self.choose(2, "New note…")
            self.fill_question("Fill layer")
            self.win._midi_layer_suggest()
        self.assertNotIn("Geheim", "\n".join(logs.output))


class OlderFirmwareTests(LayerBase):
    KW = {"midi": True, "ball_knobs": False}  # MIDI firmware 0.9.5 and 0.9.6

    def test_the_card_and_what_still_works(self):
        p = self.panel
        self.assertEqual(p.midi_view_stack.currentIndex(), 1)  # it opens with the controls, as before
        p.show_midi_view(0)
        self.assertFalse(self.view.old_card.isHidden())
        self.assertTrue(self.view.btn_suggest.isHidden())
        p.add_midi_set("reaper")
        p.add_midi_control(NOTE)
        offered = self.offered()
        self.assertFalse([t for t in offered if t.startswith("Ball")])
        self.assertNotIn("New knob…", offered)
        self.choose(0, "Press: MIDI 4")
        self.choose(5, "Leave this layer")
        self.assertEqual((self.key(0), self.key(5)), (mc.FIRST_KEY + 6, LEAVE))
        self.win._write_single_keycode(LAYER, 1, mc.ball_key(0))  # from a profile made with newer firmware
        self.win._refresh_canvas_and_summary()
        self.assertEqual(self.view.choices[1].currentData(), ("keep",))
        self.view.btn_firmware.click()
        self.assertEqual(self.win.page, "firmware")


class NanoTests(LayerBase):
    KW = {"midi": True, "layer_gestures": True, "model": MODELS_BY_ID["nano2"]}

    def test_its_layer_is_made_of_flicks(self):
        first = self.win.model.gesture_cells_col
        self.assertEqual(len(self.view.choices), 8)
        self.assertEqual(self.view.box.title(), "What each flick does")
        self.assertIn("flicks do nothing yet", self.view.lbl_flicks.text())
        self.win._midi_layer_suggest()
        self.assertEqual(self.key(0), 0x7E44)  # the button starts gestures on this layer
        self.assertEqual(self.key(first + 6), mc.ball_key(0))  # flick up: Volume
        self.assertEqual(self.key(first + 0), mc.ball_key(1, True))  # flick right: Pan
        self.assertIn("same flick again", self.view.lbl_flicks.text())
        self.assertIn("flick down-right.", self.view.lbl_out.text())


class SuggestionTests(unittest.TestCase):
    def test_few_buttons_and_many_controls(self):
        controls = mc.MidiControls()
        for i in range(6):
            controls.slots[i] = mc.MidiControl(KNOB, number=20 + i, name=f"K{i}")
        controls.slots[6] = mc.MidiControl(NOTE, number=60)
        got = dict(suggestion(range(6), controls, LEAVE))
        self.assertEqual(got[5], LEAVE)
        self.assertEqual([got[c] for c in range(5)],
                         [mc.ball_key(0), mc.ball_key(1), mc.ball_key(2), mc.BALL_SCROLL, mc.FIRST_KEY + 12])
        self.assertEqual(suggestion([], controls, LEAVE), [])
        self.assertEqual(suggestion([0], mc.MidiControls(), LEAVE), [(0, mc.BALL_SCROLL)])


if __name__ == "__main__":
    unittest.main()
