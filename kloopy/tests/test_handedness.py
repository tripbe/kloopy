"""Left-hand mode (handedness.py): the mirrored layout, the older layer 1 way, and layer defaults."""

import copy
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import handedness as hand  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_DISABLED, WHEEL_MODE_HORIZ_SCROLL, WHEEL_MODE_INHERIT, WHEEL_MODE_VERT_SCROLL,
    CustomFwConfig, HardwareSettings, MoreSettings, WheelLayerConfig,
)
from kloopy.devices import MODEL_APLUS, MODELS_BY_ID, with_gesture_cells  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.keycodes import KDE_LAYER3_PRESET, MIRROR_KEY, QK_TO, STOCK_LEFT_LAYER  # noqa: E402
from kloopy.layer_transfer import swap_layers  # noqa: E402
from kloopy.profiles import Profile  # noqa: E402

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware"
T = 0x0001


def profile(model=MODEL_APLUS):
    return Profile(name="p", keymap=model.factory_keymap_list(), layer_names=list(model.layer_names),
                   custom_config=CustomFwConfig())


class MirrorTests(unittest.TestCase):
    def test_gives_the_left_layout_ploopy_ships(self):
        self.assertEqual(hand.mirror_row(MODEL_APLUS, MODEL_APLUS.factory_keymap[0]), STOCK_LEFT_LAYER)

    def test_twice_is_the_same_again(self):
        for model in (MODEL_APLUS, with_gesture_cells(MODEL_APLUS)):
            p = profile(model)
            p.keymap[3][:8] = KDE_LAYER3_PRESET
            p.keymap[4][:8] = [0xD4, 0xD5, 0xD4, 0xD5, 0x50, T, 0x5261, 0x7E5C]
            p.custom_config.wheels.invert_left = True
            p.custom_config.wheels.layers[3] = WheelLayerConfig(left_mode=WHEEL_MODE_CUSTOM_KEYS, left_cw=0x50, left_ccw=4)
            before = copy.deepcopy(p)
            hand.mirror_profile(model, p)
            self.assertNotEqual(p.keymap, before.keymap)
            self.assertTrue(p.custom_config.hardware.mirrored)
            self.assertTrue(p.custom_config.wheels.invert_right)
            self.assertEqual(p.custom_config.wheels.layers[3].right_cw, 0x50)
            self.assertEqual([r[8:] for r in p.keymap], [r[8:] for r in before.keymap])  # gestures stay
            hand.mirror_profile(model, p)
            self.assertEqual((p.keymap, p.custom_config), (before.keymap, before.custom_config))

    def test_directions_keep_their_order(self):
        row = hand.mirror_row(MODEL_APLUS, KDE_LAYER3_PRESET)
        # previous desktop is still left of next desktop, tile left on the left wheel
        self.assertEqual((row[2], row[4]), (KDE_LAYER3_PRESET[1], KDE_LAYER3_PRESET[3]))
        self.assertEqual(row[6:], KDE_LAYER3_PRESET[6:])
        self.assertEqual(row[5], KDE_LAYER3_PRESET[0])

    def test_only_the_a_plus(self):
        self.assertEqual([m for m in MODELS_BY_ID if hand.can_mirror(MODELS_BY_ID[m])], ["aplus"])
        with self.assertRaises(ValueError):
            hand.mirror_profile(MODELS_BY_ID["nano2"], profile(MODELS_BY_ID["nano2"]))

    def test_the_trackball_remembers_it(self):
        dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True)
        client = CustomChannelClient(dev.xfer)
        hw = client.read_hardware()
        self.assertFalse(hw.mirrored)
        hw.mirrored = True
        client.write_hardware(hw)
        again = client.read_hardware()
        self.assertEqual(again, hw)
        self.assertFalse(again.left_handed)
        self.assertTrue(HardwareSettings.from_dict(hw.to_dict()).mirrored)


class OldLeftLayerTests(unittest.TestCase):
    def old(self):
        p = profile()
        p.keymap[1] = list(STOCK_LEFT_LAYER)
        p.custom_config.wheels.layers[1] = WheelLayerConfig(left_mode=WHEEL_MODE_HORIZ_SCROLL,
                                                            right_mode=WHEEL_MODE_VERT_SCROLL)
        return p

    def test_to_base(self):
        p = self.old()
        p.custom_config.hardware.left_handed = True
        p.keymap[1][5] = T  # was layer 0's action
        p.keymap[3][0] = QK_TO | 1
        p.custom_config.leds.layer_hs[1] = (9, 9)
        hand.left_layer_to_base(p)
        self.assertEqual(p.keymap[0], STOCK_LEFT_LAYER[:5] + [MODEL_APLUS.factory_keymap[0][5]] + STOCK_LEFT_LAYER[6:])
        self.assertEqual(p.keymap[1], [T] * 8)
        self.assertEqual(p.keymap[3][0], QK_TO)
        cfg = p.custom_config
        self.assertEqual((cfg.wheels.layers[0].left_mode, cfg.wheels.layers[0].right_mode),
                         (WHEEL_MODE_HORIZ_SCROLL, WHEEL_MODE_VERT_SCROLL))
        self.assertEqual(cfg.wheels.layers[1], WheelLayerConfig())
        self.assertEqual(cfg.leds.layer_hs[0], (9, 9))
        self.assertEqual((cfg.hardware.left_handed, cfg.hardware.mirrored), (False, True))

    def test_a_wheel_that_did_nothing_stays_quiet(self):
        p = self.old()
        p.custom_config.wheels.layers[1].left_mode = WHEEL_MODE_INHERIT
        hand.left_layer_to_base(p)
        self.assertEqual(p.custom_config.wheels.layers[0].left_mode, WHEEL_MODE_DISABLED)

    def test_factory_layout_becomes_the_mirrored_one(self):
        p, q = self.old(), profile()
        p.custom_config.hardware.left_handed = True
        hand.left_layer_to_base(p)
        hand.mirror_profile(MODEL_APLUS, q)
        self.assertEqual((p.keymap[:2], p.custom_config.wheels.layers[:2]),
                         (q.keymap[:2], q.custom_config.wheels.layers[:2]))

    def test_untouched(self):
        self.assertTrue(hand.is_old_left_layer(self.old()))
        self.assertFalse(hand.is_old_left_layer(profile()))  # empty
        for change in (lambda p: p.keymap[1].__setitem__(0, 4),
                       lambda p: setattr(p.custom_config.hardware, "left_handed", True),
                       lambda p: setattr(p.custom_config.wheels.layers[1], "left_mode", WHEEL_MODE_DISABLED)):
            p = self.old()
            change(p)
            self.assertFalse(hand.is_old_left_layer(p))


class SwapLayersTests(unittest.TestCase):
    def test_led_effect_and_ball_gestures_move_along(self):
        p = profile()
        cfg = p.custom_config
        cfg.leds.layer_fx[1], cfg.more = "rainbow", MoreSettings(gesture_layers=[1, 4])
        swap_layers(p, 1, 3)
        self.assertEqual((cfg.leds.layer_fx[1], cfg.leds.layer_fx[3]), ("auto", "rainbow"))
        self.assertEqual(cfg.more.gesture_layers, [3, 4])


class LayerDefaultsTests(unittest.TestCase):
    def test_kloopy(self):
        first = hand.layer_defaults(MODEL_APLUS, 0, left=False)
        self.assertEqual(first.keys, list(MODEL_APLUS.factory_keymap[0]))
        self.assertEqual(hand.layer_defaults(MODEL_APLUS, 0, left=True).keys, STOCK_LEFT_LAYER)
        self.assertEqual(hand.layer_defaults(MODEL_APLUS, 0, left=True).wheel, hand.mirror_wheel(first.wheel))
        one = hand.layer_defaults(MODEL_APLUS, 1, left=False)
        self.assertEqual((one.keys, one.wheel, one.name), ([T] * 8, WheelLayerConfig(), "L1: Custom 1"))
        self.assertEqual(hand.layer_defaults(MODEL_APLUS, 2, left=False).keys[1:], list(MODEL_APLUS.factory_keymap[2][1:]))

    def test_stock(self):
        one = hand.layer_defaults(MODEL_APLUS, 1, left=False, stock=True)
        self.assertEqual((one.keys, one.name), (STOCK_LEFT_LAYER, "L1: Base (Left)"))
        self.assertEqual(hand.layer_defaults(MODEL_APLUS, 2, left=False, stock=True).keys[0], MIRROR_KEY)

    def test_the_button_that_depends_on_the_firmware(self):
        for name, col, ours, stock in (("adept", 3, 0x7E45, 0x7E01), ("nano2", 0, 0x7E4A, 0x7E01), ("aplus", 3, 0x7E45, 0x7E45)):
            model = MODELS_BY_ID[name]
            self.assertEqual(hand.layer_defaults(model, 0, left=False).keys[col], ours)
            self.assertEqual(hand.layer_defaults(model, 0, left=False, stock=True).keys[col], stock)
        self.assertEqual(hand.layer_defaults(MODELS_BY_ID["nano2"], 0, left=False, click_gesture=True).keys[0], 0x7E4E)
        self.assertEqual(hand.layer_defaults(MODELS_BY_ID["nano2"], 0, left=False, stock=True, click_gesture=True).keys[0], 0x7E01)

    def test_the_firmware_ships_the_same_buttons(self):
        """The first layer in keymap.c, and what "Reset button map" writes."""
        codes = {"MS_BTN1": 0xD1, "MS_BTN2": 0xD2, "MS_BTN3": 0xD3, "MS_BTN4": 0xD4, "MS_BTN5": 0xD5, "PKC_DRAG_SCROLL": 0x7E45,
                 "PKC_GESTURE": 0x7E44, "TG(LAYER_CONTROL)": 0x5262}
        for model in (MODEL_APLUS, MODELS_BY_ID["adept"]):
            text = (FIRMWARE / f"{model.model_id}_kde" / "keymap.c").read_text(encoding="utf-8")
            row = re.search(r"\] = PK_KEYS\((.*?)PK_GESTURE_CELLS_DEFAULT", text, re.S).group(1)
            shipped = sorted(codes[k.strip()] for k in row.split(",") if k.strip())
            self.assertEqual(shipped, sorted(hand.layer_defaults(model, 0, left=False).keys))

    def test_every_model_and_layer(self):
        for model in MODELS_BY_ID.values():
            for i in range(model.default_layer_count):
                d = hand.layer_defaults(model, i, left=False)
                self.assertEqual(len(d.keys), model.cols)
                self.assertEqual(d.wheel is not None, model.has_wheels)
                self.assertTrue(d.name)

    def test_the_firmware_has_the_same(self):
        c = (FIRMWARE / "aplus_kde" / "keymap.c").read_text(encoding="utf-8")
        self.assertRegex(c, r"\[LAYER_NAV_LEFT_HANDED\] = PK_KEYS\((_{7}, ){8}PK_GESTURE_CELLS_TRNS\)")
        self.assertRegex(c, r"wheel_layers\[1\]\.left_mode\s*= WHEEL_MODE_INHERIT")
        self.assertNotIn("PKC_TGL_MIRROR,", c)
        h = (FIRMWARE / "common" / "ploopy_kde.h").read_text(encoding="utf-8")
        self.assertTrue(re.search(r"#define HW_FLAG_MIRRORED\s+0x40\b", h))


if __name__ == "__main__":
    unittest.main()
