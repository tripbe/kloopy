"""The "MIDI controls" page: the controls, their names on the keys, Test, and putting them on the trackball."""

import json
import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel, QScrollArea
from test_saving import Base
from tests_support import wide_font

import test_saving
from kloopy import keycodes, midi_controls as mc, panel_midi
from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS, describe_wheel_turn
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.midi_controls import FIXED, KNOB, NOTE
from kloopy.midi_window import MIDI_NAMES_FILE, key_labels
from kloopy.pages import BASIC, EXPERT
from kloopy.picker import MIDI_CATEGORY, build_catalog
from kloopy.plain_text import QMessageBox
from kloopy.saving import ON_SAVE

UP = mc.FIRST_KEY  # control 1 ▲; + 1 is ▼, + 2 is control 2 ▲


class MidiBase(Base):
    MIDI = True

    def setUp(self):
        real = MockPloopyDevice
        patch = mock.patch.object(test_saving, "MockPloopyDevice", lambda **kw: real(midi=self.MIDI, **kw))
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(keycodes.set_midi_labels, {})
        super().setUp()
        self.win.set_ui_mode(EXPERT)
        self.win.show_page("midi")

    def on_trackball(self):
        return self.client.read_midi()


class PageTests(MidiBase):
    def test_empty_page_then_a_knob(self):
        p = self.panel
        self.assertEqual(self.win.page, "midi")
        self.assertEqual((p.midi_stack.currentIndex(), p.midi_right.currentIndex()), (1, 0))
        self.assertFalse(p.btn_midi_done.isEnabled())
        p.midi_start_buttons[KNOB].click()
        self.assertEqual((p.midi_right.currentIndex(), p.midi_list.count(), p.midi_index()), (1, 1, 0))
        self.assertTrue(p.btn_midi_done.isEnabled() and p.btn_midi_cancel.isEnabled())
        self.assertEqual(self.win._drafts(), ["MIDI controls"])
        self.assertEqual(self.win.pending_items(), [])  # a draft, like the tap/hold slots
        self.ticks(4)
        self.assertEqual(self.on_trackball().slots[0], None)  # nothing goes there before Save Controls

    def test_fields_follow_the_kind(self):
        p = self.panel
        p.add_midi_control(KNOB)
        shown = lambda row: p.midi_form.isRowVisible(row)  # noqa: E731
        self.assertTrue(shown(p.midi_row_relative) and shown(p.midi_row_step) and shown(p.midi_row_program))
        self.assertFalse(shown(p.midi_row_strength) or shown(p.midi_row_press))
        self.assertFalse(p.btn_midi_down.isHidden())
        p.midi_kind_buttons[NOTE].click()
        self.assertEqual(p.cfg.midi.slots[0].kind, NOTE)
        self.assertTrue(shown(p.midi_row_strength))
        self.assertFalse(shown(p.midi_row_relative) or shown(p.midi_row_press))
        self.assertTrue(p.btn_midi_down.isHidden() and p.btn_midi_wheel.isHidden())
        p.midi_kind_buttons[FIXED].click()
        self.assertTrue(shown(p.midi_row_press))
        p.midi_release_value.setValue(-1)
        self.assertIsNone(p.cfg.midi.slots[0].release)
        self.assertEqual(p.midi_release_value.text(), "nothing")

    def test_edit_save_and_cancel(self):
        p = self.panel
        p.add_midi_control(KNOB)
        p.midi_name.setText("Volume")
        p.midi_name.textEdited.emit("Volume")
        p.midi_channel.setValue(3)
        p.midi_number.setValue(7)
        p.midi_step.setValue(4)
        p.midi_program_buttons["qtractor"].click()
        self.assertEqual(p.midi_relative.currentData(), 2)
        self.assertIn("Volume\nKnob · 3 / 7", p.midi_list.item(0).text())
        p.btn_midi_done.click()
        got = self.on_trackball().slots[0]
        self.assertEqual((got.kind, got.channel, got.number, got.step, got.relative), (KNOB, 3, 7, 4, 2))
        self.assertFalse(p.btn_midi_done.isEnabled())
        self.assertEqual(self.win._drafts(), [])
        p.midi_number.setValue(9)
        p.btn_midi_cancel.click()
        self.assertEqual((p.cfg.midi.slots[0].number, p.midi_number.value()), (7, 7))
        self.assertEqual(p.cfg.midi.slots[0].name, "Volume")
        self.win._undo()  # Save Controls is one step
        self.assertIsNone(self.on_trackball().slots[0])

    def test_sets_and_the_limit(self):
        p = self.panel
        self.assertEqual(p.add_midi_set("qtractor"), 2)  # no Volume there
        self.assertEqual([c.name for c in p.cfg.midi.slots[:2]], ["Pan", "Scrub"])
        self.assertEqual({c.relative for c in p.cfg.midi.slots[:2]}, {2})
        for _ in range(13):
            self.assertGreaterEqual(p.add_midi_control(NOTE), 0)
        self.assertEqual(len({(c.channel, c.number) for c in p.cfg.midi.slots[2:15]}), 13)  # never the same twice
        self.assertTrue(p.btn_midi_add.isEnabled())
        told = []
        p.statusMessage.connect(told.append)
        self.assertEqual(p.add_midi_set("reaper"), 1)
        self.assertFalse(p.btn_midi_add.isEnabled())
        self.assertIn("2 of the set's controls didn't fit", told[-1])
        self.assertEqual(p.add_midi_control(KNOB), -1)
        self.assertEqual(p.lbl_midi_count.text(), "16 of 16")

    def test_a_question_before_leaving(self):
        self.panel.add_midi_control(KNOB)
        self.answers.append(test_saving.DISCARD)
        self.assertTrue(self.win._confirm_unsaved("closing"))
        self.assertIn("MIDI controls", self.asked[-1][1])
        self.assertIsNone(self.panel.cfg.midi.slots[0])
        self.panel.add_midi_control(NOTE)
        self.answers.append(test_saving.SAVE)
        self.assertTrue(self.win._confirm_unsaved("closing"))
        self.assertEqual(self.on_trackball().slots[0].kind, NOTE)

    def test_it_fits_and_save_stays_in_view(self):
        p = self.panel
        for size in ((1360, 860), (1280, 720), (1100, 640)):
            self.win.resize(*size)
            self.win.show()
            for filled in (False, True):
                if filled:
                    p.add_midi_set("reaper")
                self.app.processEvents()
                where = f"{size} {'with controls' if filled else 'empty'}"
                page = self.win.right_tabs.currentWidget()
                self.assertFalse(isinstance(page, QScrollArea), where)
                self.assertFalse(p.midi_scroll.horizontalScrollBar().isVisible(), where)
                self.assertLessEqual(p.midi_page.minimumSizeHint().width(), 530 * wide_font(), where)
                for btn in (p.btn_midi_done, p.btn_midi_cancel):
                    self.assertEqual(btn.visibleRegion().boundingRect().size(), btn.size(), where)
                self.assertEqual(p.midi_list.visibleRegion().boundingRect().height(), p.midi_list.height(), where)
            p.discard_changes(["midi"])
        self.win.hide()

    def test_basic_mode_has_no_page(self):
        self.win.set_ui_mode(BASIC)
        self.assertFalse(self.win._page_available("midi"))
        self.assertNotEqual(self.win.page, "midi")


class TestButtonTests(MidiBase):
    def test_a_knob_goes_both_ways_unsaved(self):
        p = self.panel
        p.add_midi_control(KNOB)
        p.btn_midi_up.click()
        p.btn_midi_down.click()
        raw = p.cfg.midi.slots[0].to_bytes()
        self.assertEqual(self.dev.midi_sent, [raw + bytes([mc.TEST_UP]), raw + bytes([mc.TEST_DOWN])])
        self.assertFalse(p._midi_release.isActive())
        self.assertIsNone(self.on_trackball().slots[0])

    def test_a_note_is_let_go_also_on_another_page(self):
        p = self.panel
        p.add_midi_control(NOTE)
        raw = p.cfg.midi.slots[0].to_bytes()
        p.btn_midi_up.click()
        self.assertEqual(self.dev.midi_sent, [raw + bytes([mc.TEST_UP])])
        self.win.show_page("buttons")
        p.remove_midi_control(0)  # even when it is gone by then
        for _ in range(100):  # the timer, also on a busy computer
            if len(self.dev.midi_sent) > 1:
                break
            QTest.qWait(50)
        self.assertEqual(self.dev.midi_sent[-1], raw + bytes([mc.TEST_RELEASE]))
        self.assertEqual(len(self.dev.midi_sent), 2)

    def test_a_second_click_lets_the_first_go(self):
        p = self.panel
        p.add_midi_control(NOTE)
        p.btn_midi_up.click()
        p.btn_midi_up.click()
        self.assertEqual([m[-1] for m in self.dev.midi_sent], [mc.TEST_UP, mc.TEST_RELEASE, mc.TEST_UP])

    def test_a_fixed_value_without_release_sends_once(self):
        p = self.panel
        p.add_midi_control(FIXED)
        p.cfg.midi.slots[0].release = None
        p.btn_midi_up.click()
        self.assertFalse(p._midi_release.isActive())

    def test_unplugged(self):
        p = self.panel
        p.add_midi_control(KNOB)
        told = []
        p.statusMessage.connect(told.append)
        with mock.patch.object(p.client, "test_midi", side_effect=OSError("gone")):
            self.assertFalse(p.test_midi_control(mc.TEST_UP))
        self.assertIn("wasn't sent", told[-1])


class NameTests(MidiBase):
    def test_names_on_keys_everywhere(self):
        p = self.panel
        p.add_midi_set("reaper")
        p.add_midi_control(NOTE)
        self.assertEqual(keycodes.describe_keycode(UP), "Volume ▲")
        self.assertEqual(keycodes.describe_keycode(UP + 1), "Volume ▼")
        self.assertEqual(keycodes.short_button_label(UP + 3), "Pan ▼")
        self.assertEqual(keycodes.describe_keycode(UP + 6), "MIDI 4")  # a note has one key and no sign
        self.assertEqual(keycodes.describe_keycode(UP + 7), "MIDI 4 (does nothing)")
        self.assertEqual(keycodes.describe_keycode(UP + 8), "MIDI 5 ▲ (does nothing)")  # no such control
        self.assertEqual(keycodes.format_keycode(UP), "PKC_MIDI_1_UP")  # the code's own name stays
        group = [a for a in self.win.picker._catalog if a.path[0] == MIDI_CATEGORY]
        self.assertEqual([a.label for a in group],
                         ["Volume ▲", "Volume ▼", "Pan ▲", "Pan ▼", "Scrub ▲", "Scrub ▼", "MIDI 4"])
        p.midi_name.setText("Fader")
        p.midi_name.textEdited.emit("Fader")
        self.assertEqual(keycodes.describe_keycode(UP + 6), "Fader")
        self.assertIn("Fader", [a.label for a in self.win.picker._catalog if a.path[0] == MIDI_CATEGORY])

    def test_no_group_without_controls_or_midi(self):
        model = self.win.model
        self.assertFalse([a for a in build_catalog(model, True, []) if a.path[0] == MIDI_CATEGORY])
        self.assertFalse([a for a in build_catalog(model, True, [], midi=mc.MidiControls())
                          if a.path[0] == MIDI_CATEGORY])
        self.assertEqual(key_labels(None)[UP], "MIDI 1 ▲ (does nothing)")

    def test_names_are_kept_for_the_trackball_and_only_there(self):
        p = self.panel
        p.add_midi_set("ardour")
        path = self.store.base_dir / MIDI_NAMES_FILE
        self.assertFalse(path.exists())  # with Save Controls
        p.btn_midi_done.click()
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"aplus": {"0": "Volume", "1": "Pan", "2": "Scrub"}})
        self.assertEqual([c.name for c in self.on_trackball().slots[:3]], ["", "", ""])  # it has no room for them
        p.load_config_into_ui(p.client.read_all())  # read again: the same controls keep their names
        self.assertEqual([c.name for c in p.cfg.midi.slots[:3]], ["Volume", "Pan", "Scrub"])
        self.assertEqual(p.dirty_parts(), [])
        cfg = p.client.read_all()
        p._name_midi(cfg)
        self.assertEqual([c.name for c in cfg.midi.slots[:3]], ["Volume", "Pan", "Scrub"])
        p.remove_midi_control(1)
        p.btn_midi_done.click()
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"aplus": {"0": "Volume", "2": "Scrub"}})

    def test_names_stay_out_of_the_log(self):
        with self.assertLogs(level="DEBUG") as logs:
            import logging
            logging.getLogger("kloopy").debug("start")
            p = self.panel
            p.add_midi_control(KNOB)
            p.midi_name.setText("Geheim")
            p.midi_name.textEdited.emit("Geheim")
            p.btn_midi_done.click()
            self.win._midi_onto_wheel(6, UP, whole=True)
            with mock.patch.object(QMessageBox, "exec", return_value=0):  # the question: closed
                self.win._remove_midi(0)
        self.assertNotIn("Geheim", "\n".join(logs.output))
        self.assertNotIn("Geheim", self.win.log_pane.view.toPlainText() if hasattr(self.win.log_pane, "view") else "")


class UseTests(MidiBase):
    MODE = ON_SAVE

    def setUp(self):
        super().setUp()
        self.panel.add_midi_set("reaper")  # Volume, Pan, Scrub
        self.panel.add_midi_control(NOTE)
        self.asked_way = []

        def ask(name):
            self.asked_way.append(name)
            return self.way

        self.way = True
        self.win.ask_midi_direction = ask

    def test_a_knob_onto_a_wheel_takes_both_ways(self):
        self.win.current_layer = 1
        self.panel.show_midi_control(1)
        self.panel.midiUseRequested.emit("wheel:right", 1)
        wl = self.panel.cfg.wheels.layers[1]
        self.assertEqual((wl.right_mode, wl.right_cw, wl.right_ccw), (WHEEL_MODE_CUSTOM_KEYS, UP + 2, UP + 3))
        self.assertEqual(describe_wheel_turn(self.panel.cfg, 1, True)[0], "Pan ▲▼")
        self.assertEqual(self.asked_way, [])
        self.assertIn("wheel 8, turning ↻, on layer 1 (▲)", self.panel.lbl_midi_used.text())

    def test_dragged_onto_a_wheel_and_a_button(self):
        with mock.patch.object(panel_midi, "_dragging", [True]):
            self.win._on_keycode_dropped(6, UP)
            self.win._on_keycode_dropped(2, UP + 4)  # Scrub on a button: which way?
        wl = self.panel.cfg.wheels.layers[0]
        self.assertEqual((wl.left_cw, wl.left_ccw), (UP, UP + 1))
        self.assertEqual(self.asked_way, ["Scrub"])
        self.assertEqual(self.win.keymap[0][2], UP + 5)
        self.way = None  # the question closed
        with mock.patch.object(panel_midi, "_dragging", [True]):
            self.win._on_keycode_dropped(3, UP + 4)
        self.assertNotEqual(self.win.keymap[0][3], UP + 4)

    def test_a_note_and_a_key_from_the_list_ask_nothing(self):
        with mock.patch.object(panel_midi, "_dragging", [True]):
            self.win._on_keycode_dropped(2, UP + 6)  # the note
        self.win._on_keycode_dropped(3, UP)  # "Volume ▲" dragged from the Assign pane
        self.assertEqual(self.asked_way, [])
        self.assertEqual((self.win.keymap[0][2], self.win.keymap[0][3]), (UP + 6, UP))

    def test_the_list_drags_the_control_as_a_whole(self):
        seen = []
        with mock.patch.object(panel_midi, "drag_label",
                               lambda _s, text, code: seen.append((text, code, panel_midi.dragging_control()))):
            self.panel.midi_list.setCurrentRow(2)
            self.panel.midi_list.startDrag(None)
        self.assertEqual(seen, [("Scrub", UP + 4, True)])
        self.assertFalse(panel_midi.dragging_control())

    def test_onto_a_gesture(self):
        self.way = False
        with mock.patch.object(panel_midi, "_dragging", [True]):
            self.panel._on_gesture_dropped(2, UP)
        self.assertEqual(self.asked_way, ["Volume"])
        self.assertEqual(self.panel.cfg.gestures.keycodes[2], UP)
        self.assertIn("the gesture", self.panel.lbl_midi_used.text() if self.panel.midi_index() == 0 else
                      "; ".join(self.win._uses_of_midi(0)))

    def test_buttons_and_gestures_open_the_group(self):
        self.panel.btn_midi_buttons.click()
        self.assertEqual(self.win.page, "buttons")
        self.assertEqual(self.win.picker._current_key, ("list", MIDI_CATEGORY))

    def test_remove_asks_when_used(self):
        self.win._write_single_keycode(0, 2, UP + 3)  # Pan ▼
        self.win._midi_onto_wheel(7, UP + 2, whole=True)
        self.panel.show_midi_control(1)
        clicked = []

        def run(box):
            clicked.append(box.text())
            box._chosen = next(b for b in box.buttons() if b.text() == self.choice)
            return 0

        with mock.patch.object(QMessageBox, "exec", run), \
                mock.patch.object(QMessageBox, "clickedButton", lambda box: box._chosen):
            self.choice = "Cancel"
            self.panel.btn_midi_remove.click()
            self.assertIsNotNone(self.panel.cfg.midi.slots[1])
            self.choice = "Remove only the control"
            self.panel.btn_midi_remove.click()
            self.assertIsNone(self.panel.cfg.midi.slots[1])
            self.assertEqual(self.win.keymap[0][2], UP + 3)
            self.assertIn("button 3", self.panel.lbl_midi_dead.text())
            self.assertFalse(self.panel.midi_dead_row.isHidden())
            self.assertEqual(keycodes.describe_keycode(UP + 3), "MIDI 2 ▼ (does nothing)")
            self.panel.btn_midi_clear.click()
            self.assertEqual(self.win.keymap[0][2], 0)
            wl = self.panel.cfg.wheels.layers[0]
            self.assertEqual((wl.right_cw, wl.right_ccw), (0, 0))
            self.assertTrue(self.panel.midi_dead_row.isHidden())
            self.win._write_single_keycode(0, 3, UP)
            self.panel.show_midi_control(0)
            self.choice = "Remove and clear them"
            self.panel.btn_midi_remove.click()
            self.assertIsNone(self.panel.cfg.midi.slots[0])
            self.assertEqual(self.win.keymap[0][3], 0)
        self.assertIn("Pan is used on", clicked[0])
        self.assertEqual(len(clicked), 3)

    def test_drag_actions_and_slots_count_as_uses(self):
        p = self.panel
        cfg = p.collect_config_from_ui()
        cfg.extras.drag_action_keys[1] = UP + 1
        cfg.taphold[2].hold = UP + 2
        p.load_config_into_ui(cfg)
        self.assertTrue(self.win._save_taphold())
        before = self.client.read_taphold(2).hold
        self.assertEqual(before, UP + 2)
        self.assertEqual(self.win._uses_of_midi(0), ["a drag action (▼)"])
        self.assertEqual(self.win._uses_of_midi(1), ["tap/hold slot 3 (▲)"])
        p.remove_midi_control(0)
        p.remove_midi_control(1)
        self.assertEqual(len(self.win._dead_midi_uses()), 2)
        p.btn_midi_clear.click()
        self.assertEqual(self.win._dead_midi_uses(), [])
        self.assertEqual((p.cfg.extras.drag_action_keys[1], p.cfg.taphold[2].hold), (0, 0))
        # the slot is a draft: it waits for Save Slots, and the trackball still has what it had
        self.assertIn("taphold", p.dirty_parts())
        self.assertIn("tap/hold slots", self.win._drafts())
        self.assertTrue(p.btn_th_done.isEnabled())
        self.assertEqual(self.client.read_taphold(2).hold, before)
        p.btn_th_done.click()
        self.assertEqual(self.client.read_taphold(2).hold, 0)

    def test_the_slot_picker_offers_the_group(self):
        seen = []

        def run(dlg):
            from kloopy.picker import KeyPickerWidget
            seen.extend(a.label for a in dlg.findChild(KeyPickerWidget)._catalog if a.path[0] == MIDI_CATEGORY)
            return 0

        with mock.patch("kloopy.main_window.QDialog.exec", run):
            self.assertIsNone(self.win._pick_keycode_dialog("Slot 1"))
        self.assertIn("Volume ▲", seen)

    def test_remove_unused_asks_nothing(self):
        self.panel.show_midi_control(3)
        with mock.patch.object(QMessageBox, "exec") as box:
            self.panel.btn_midi_remove.click()
        box.assert_not_called()
        self.assertIsNone(self.panel.cfg.midi.slots[3])
        self.assertEqual(self.panel.midi_list.count(), 3)


class BallTests(MidiBase):
    """A knob turned with the ball: the drag action, on every trackball."""
    MODEL = "aplus"

    def setUp(self):
        real = MockPloopyDevice
        model = MODELS_BY_ID[self.MODEL]
        patch = mock.patch(f"{__name__}.MockPloopyDevice", lambda **kw: real(**{**kw, "model": model}))
        patch.start()
        self.addCleanup(patch.stop)
        super().setUp()
        self.panel.add_midi_set("lmms")  # Volume, Pan

    def choices(self):
        return [a for a in self.panel.btn_midi_wheel.menu().actions() if a.isVisible()]

    def test_up_down_and_left_right(self):
        p = self.panel
        self.assertEqual(self.win.model.model_id, self.MODEL)
        ball = [a for a in self.choices() if "ball" in a.text()]
        self.assertEqual((len(ball), len(self.choices())), (2, 4 if self.MODEL == "aplus" else 2))
        for row in range(len(self.win.keymap)):  # no button has Drag Action yet
            self.assertNotIn(0x7E4B, self.win.keymap[row])
        p.show_midi_control(0)
        ball[0].trigger()
        self.assertEqual(p.cfg.extras.drag_action_keys[:2], [UP, UP + 1])
        self.assertEqual(self.win.page, "buttons")  # one has to be given
        self.assertEqual(self.win.picker.search.text(), "Drag Action")
        self.win._write_single_keycode(0, 0, 0x7E4B)
        self.win.show_page("midi")
        p.show_midi_control(1)
        ball[1].trigger()
        self.assertEqual(self.win.page, "midi")
        self.assertEqual(p.cfg.extras.drag_action_keys, [UP, UP + 1, UP + 3, UP + 2])  # right is up
        self.assertEqual(self.win._uses_of_midi(0), ["a drag action (▲)", "a drag action (▼)"])

    def test_the_drag_actions_lists_offer_the_controls(self):
        p = self.panel
        box = p._dragact_combos[1]
        self.assertEqual([box.itemText(i) for i in range(1, 5)],
                         ["MIDI: Volume ▲", "MIDI: Volume ▼", "MIDI: Pan ▲", "MIDI: Pan ▼"])
        before = box.itemText(5)
        p.show_key_signs()
        self.assertEqual((box.itemText(2), box.itemText(5)), ("MIDI: Volume ▼", before))
        box.setCurrentIndex(2)
        self.assertEqual(p._dragact_edits[1].text(), "PKC_MIDI_1_DOWN")
        p.remove_midi_control(0)
        p.remove_midi_control(1)
        self.assertEqual((box.itemText(0), box.itemText(1)), ("Preset…", before))


class AdeptBallTests(BallTests):
    MODEL = "adept"


class NanoBallTests(BallTests):
    MODEL = "nano2"


class NoMidiTests(MidiBase):
    MIDI = False

    def test_the_card_leads_to_firmware(self):
        p = self.panel
        self.assertEqual(self.win.page, "midi")  # the page stays: it says what is missing
        self.assertEqual(p.midi_stack.currentIndex(), 0)
        self.assertIsNone(p.cfg.midi)
        self.assertNotIn("midi", p.ui_snapshot())
        self.assertEqual(p.add_midi_control(KNOB), -1)
        self.assertFalse(p.test_midi_control(mc.TEST_UP))
        self.assertFalse([a for a in self.win.picker._catalog if a.path[0] == MIDI_CATEGORY])
        text = " ".join(lbl.text() for lbl in p.midi_stack.widget(0).findChildren(QLabel))
        self.assertLess(text.index("ready-made kind"), text.index("build your own"))
        p.btn_midi_firmware.click()
        self.assertEqual(self.win.page, "firmware")


if __name__ == "__main__":
    unittest.main()
