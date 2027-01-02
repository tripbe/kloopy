"""MIDI controls page: while the ball turns a knob, the A+'s wheels can turn two other knobs."""

from unittest import mock

import safe_env  # noqa: F401  before kloopy
import test_saving
from test_saving import Base

from kloopy import keycodes, midi_controls as mc
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.pages import EXPERT
from kloopy.saving import ON_SAVE

LAYER = 3


class WheelsBase(Base):
    KW = {"midi": True}

    def setUp(self):
        real = MockPloopyDevice
        patch = mock.patch.object(test_saving, "MockPloopyDevice", lambda **kw: real(**{**kw, **self.KW}))
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(keycodes.set_midi_labels, {})
        super().setUp()
        self.win.set_ui_mode(EXPERT)
        self.win.show()
        self.win.show_page("midi")
        self.panel.add_midi_set("reaper")  # Volume, Pan, Scrub
        self.panel.show_midi_view(1)
        self.panel.show_midi_control(0)

    def choose(self, side, text):
        cmb = self.panel.midi_with[side]
        i = cmb.findText(text)
        self.assertGreaterEqual(i, 0, f"{text} is not offered")
        cmb.setCurrentIndex(i)
        cmb.activated.emit(i)

    def pairs(self):
        return self.panel.cfg.midi.wheels.pairs


class ChoiceTests(WheelsBase):
    def test_a_knob_gets_a_knob_for_each_wheel(self):
        p = self.panel
        self.assertTrue(p.midi_with_box.isVisible())
        offered = [p.midi_with["left"].itemText(i) for i in range(p.midi_with["left"].count())]
        self.assertEqual(offered, ["what the layer says", "Pan", "Scrub"])  # knobs only, and not itself
        self.choose("left", "Pan")
        self.choose("right", "Scrub")
        self.assertEqual(self.pairs()[0], (1, 2))
        self.assertEqual(p.midi_with["left"].currentText(), "Pan")
        self.choose("left", "what the layer says")
        self.assertEqual(self.pairs()[0], (None, 2))
        p.show_midi_control(1)  # another knob has its own
        self.assertEqual((p.midi_with["left"].currentText(), p.midi_with["right"].currentText()),
                         ("what the layer says", "what the layer says"))

    def test_a_note_has_none_and_isnt_offered(self):
        p = self.panel
        note = p.add_midi_control(mc.NOTE)
        self.assertFalse(p.midi_with_box.isVisible())
        p.show_midi_control(0)
        self.assertEqual(p.midi_with["left"].findText(f"MIDI {note + 1}"), -1)

    def test_removing_the_other_knob_takes_the_choice_away(self):
        self.choose("left", "Pan")
        self.panel.remove_midi_control(1)
        self.panel.show_midi_control(0)
        self.assertEqual(self.pairs()[0], (None, None))
        self.assertEqual(self.panel.midi_with["left"].currentText(), "what the layer says")

    def test_the_layer_view_shows_it_and_leads_to_the_knob(self):
        self.choose("left", "Pan")
        self.choose("right", "Scrub")
        self.win.layer_combo.setCurrentIndex(LAYER)
        self.win._write_single_keycode(LAYER, 0, mc.ball_key(0))
        self.win._write_single_keycode(LAYER, 1, mc.ball_key(0, True))  # a second button with the same knob
        self.win._write_single_keycode(LAYER, 2, mc.ball_key(1))
        self.win._refresh_canvas_and_summary()
        self.panel.show_midi_view(0)
        view = self.panel.midi_layer_view
        self.assertTrue(view.wheels_row.isVisible())
        # two buttons share Volume's choice: it is listed once
        self.assertEqual([b.text() for b in view.wheel_buttons], ["Wheels for Volume…", "Wheels for Pan…"])
        self.assertIn("Now: Volume: left wheel Pan, right wheel Scrub. ", view.lbl_wheels.text())
        view.wheel_buttons[1].click()
        self.assertEqual((self.panel.midi_view_stack.currentIndex(), self.panel.midi_index()), (1, 1))

    def test_many_knobs_on_a_layer_share_one_button(self):
        """A button for each of eight knobs made the page 1700 pixels wide."""
        for i in range(8):
            self.panel.cfg.midi.slots[i] = mc.MidiControl(mc.KNOB, number=20 + i, name=f"Wide name MWMW {i}")
            self.win._write_single_keycode(LAYER, i, mc.ball_key(i))
        self.panel.refresh_midi()
        self.win.layer_combo.setCurrentIndex(LAYER)
        self.win._refresh_canvas_and_summary()
        self.panel.show_midi_view(0)
        view = self.panel.midi_layer_view
        self.assertEqual(len(view.wheel_buttons), 1)
        entries = view.wheel_buttons[0].menu().actions()
        self.assertEqual(len(entries), 8)
        self.assertLessEqual(view.wheels_row.minimumSizeHint().width(), view.box.minimumSizeHint().width())
        entries[5].trigger()
        self.assertEqual((self.panel.midi_view_stack.currentIndex(), self.panel.midi_index()), (1, 5))


class SavingTests(WheelsBase):
    MODE = ON_SAVE

    def test_save_cancel_and_the_trackball(self):
        p = self.panel
        self.choose("left", "Pan")
        self.assertTrue(p.btn_midi_done.isEnabled())
        self.assertEqual(self.client.read_midi().wheels.pairs[0], (None, None))  # nothing written yet
        p.btn_midi_cancel.click()
        self.assertEqual(p.cfg.midi.slots[0], None)  # the set itself wasn't saved either
        p.add_midi_set("reaper")
        p.show_midi_control(0)
        self.choose("right", "Scrub")
        p.btn_midi_done.click()
        self.ticks()
        self.assertEqual(self.client.read_midi().wheels.pairs[0], (None, 2))
        profile = self.win._full_profile("x")
        self.assertEqual(profile.custom_config.midi.wheels.pairs[0], (None, 2))
        self.choose("right", "Pan")  # and one step back
        self.assertEqual(self.pairs()[0], (None, 1))
        p.btn_midi_cancel.click()
        self.assertEqual(self.pairs()[0], (None, 2))


class OlderFirmwareTests(WheelsBase):
    KW = {"midi": True, "knob_wheels": False}

    def test_no_choices(self):
        self.assertFalse(self.panel.midi_with_box.isVisible())
        self.win.layer_combo.setCurrentIndex(LAYER)
        self.win._write_single_keycode(LAYER, 0, mc.ball_key(0))
        self.win._refresh_canvas_and_summary()
        self.assertFalse(self.panel.midi_layer_view.wheels_row.isVisible())


class AdeptTests(WheelsBase):
    KW = {"midi": True, "model": MODELS_BY_ID["adept"]}

    def test_no_wheels_no_choices(self):
        self.assertFalse(self.panel.midi_with_box.isVisible())
