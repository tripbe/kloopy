"""Files from other people: nothing hidden, nothing that blows up."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import macro_presets as mp
from kloopy import preset_preview as pp
from kloopy.devices import MODELS_BY_ID
from kloopy.keycodes import describe_keycode
from kloopy.macros import from_via_expression, risky_steps
from kloopy.more_pages import describe_changes
from kloopy.preview_mode import compare
from kloopy.saving import AT_ONCE
from test_saving import Base

RUN = 0x0815  # Meta+R


class PreviewTests(unittest.TestCase):
    ctx = pp.PreviewContext(model=MODELS_BY_ID["aplus"], custom_fw=True, taphold=True, macro_buffer=1000)

    def test_risky_macros(self):
        for text, risky in (("{KC_LCTL,KC_ESC}{400}{KC_C}{KC_M}{KC_D}{KC_ENT}", True), ("{KC_LCTL,KC_ESC}", True),
                            ("{KC_LALT,KC_SPC}", True), ("{KC_C}{KC_M}{KC_D}", True), ("{KC_X}{KC_ENT}", True),
                            ("{KC_LCTL,KC_C}{100}{KC_LCTL,KC_V}", False), ("{KC_ENT}", False), ("{KC_HOME}{KC_X}", False)):
            with self.subTest(text):
                self.assertEqual(risky_steps(from_via_expression(text)), risky)

    def test_every_action_in_the_settings_is_shown(self):
        for part in ({"long": {"on": True, "keys": {"0": ["LGUI(KC_R)"] * 8}}},
                     {"long": {"on": False, "keys": {"3": ["LGUI(KC_R)"] * 8}}},
                     {"more": {"dragact2_keys": ["LGUI(KC_R)"] * 4}},
                     {"gestures": {"enabled": False, "keycodes": ["LGUI(KC_R)"] * 8}},
                     {"extras": {"drag_action_keys": ["LGUI(KC_R)"] * 4}}):
            data = {"schema": "kloopy-profile-v1", "device": "aplus", "name": "n",
                    "layers": [{"name": "a", "keys": ["KC_BTN1"] * 8}], "custom_fw": part}
            html = pp.preview(json.dumps(data).encode(), "x.json", self.ctx).html
            self.assertIn(pp._e(describe_keycode(RUN)), html, part)

    def test_repeated_entries_count_once(self):
        here = mp.system_for_this_computer()
        data = {"schema": mp.PRESETS_SCHEMA, "title": "x",
                "macros": [{"name": "m", "systems": [here] * 1000, "items": [["text", "A" * 20000]]}],
                "demo": {here: {"macros": ["m"] * 20000}}}
        got = pp.preview(json.dumps(data).encode(), "x.json", pp.PreviewContext(system=here))
        self.assertEqual((len(got.presets.macros[here]), len(got.presets.demos[here].macros)), (1, 1))
        self.assertLess(len(got.html), 100000)

    def test_deeply_nested(self):
        data = b'{"schema":"kloopy-profile-v1","layers":' + b"[" * 200000 + b"]" * 200000 + b"}"
        with self.assertRaises(ValueError):
            pp.preview(data, "x.json", self.ctx)

    def test_a_huge_firmware_file(self):
        from kloopy import firmware_builder as fb

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.uf2"
            with open(path, "wb") as f:
                f.truncate(fb.MAX_UF2_BYTES + 1)
            with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read")):
                for check in (fb.inspect_uf2, lambda p: fb.check_firmware_file(p, MODELS_BY_ID["aplus"])):
                    with self.assertRaisesRegex(ValueError, "too big"):
                        check(path)


class NameTests(Base):
    MODE = AT_ONCE

    def test_a_name_from_the_file_doesnt_hide_the_key(self):
        old, new = self.win._snapshot(), self.win._snapshot()
        new.profile.keymap[0][1] = RUN
        for where in ("action_names", "layer_action_names"):
            new.action_names, new.layer_action_names = {}, {}
            if where == "action_names":
                new.action_names = {RUN: "Copy"}
            else:
                new.layer_action_names = {0: {RUN: "Copy"}}
            with mock.patch.dict("kloopy.keycodes._action_names", new.action_names, clear=True):
                line = describe_changes(old, new, compare(old, new))[0][1][0]
                self.assertIn("Copy (", line)
                old_names, old.action_names = old.action_names, {RUN: "Copy"}  # the user's own name: enough
                self.assertNotIn("Copy (", describe_changes(old, new, compare(old, new))[0][1][0])
                old.action_names = old_names


if __name__ == "__main__":
    unittest.main()
