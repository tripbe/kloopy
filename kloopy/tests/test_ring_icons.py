"""Icons in the gesture guide: Kloopy's own set, the user's choices, the icon theme, the loader,
the ring's drawing, the settings and the Assign pane. Programs here are made up: nothing about the
programs installed on the computer that runs the tests is read or shown."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import subprocess
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, platform_support, ring_icons as ri  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.installed_programs import Program  # noqa: E402
from kloopy.keycodes import QK_MACRO, QK_TO, parse_keycode  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin_until  # noqa: E402,F401

REPO = Path(__file__).resolve().parents[2]
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="2" y="2" width="20" height="20" fill="#e04010"/></svg>'
FAKE = [Program("Fake Browser", "fakebrowser", "fakebrowser.desktop", "fakebrowser"),
        Program("Fake Notes", "fakenotes", "fakenotes.desktop", "no-such-icon"),
        Program("Fake Mail", "fakemail", "fakemail.desktop", "")]


def as_linux():
    """Linux's way of finding program icons, on any system the tests run on (on Windows the
    loader would read icons on the main thread instead, and macOS has its own)."""
    import contextlib
    stack = contextlib.ExitStack()
    for name, value in (("IS_LINUX", True), ("IS_WINDOWS", False), ("IS_MACOS", False)):
        stack.enter_context(mock.patch.object(platform_support, name, value))
    return stack


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class _Home:
    """A made-up home with a made-up icon theme, nothing from the real one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        data = self.home / "share"
        env = {"XDG_DATA_HOME": str(data), "XDG_DATA_DIRS": str(self.home / "system"),
               "XDG_CONFIG_HOME": str(self.home / "config"), "APPDATA": str(self.home / "config"),
               "HOME": str(self.home)}
        # the settings folder on every system: XDG_CONFIG_HOME on Linux, APPDATA on Windows,
        # ~/Library/Application Support on macOS (Path.home), and config_base_dir for certain
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(Path, "home", lambda: self.home),
                  mock.patch.object(platform_support, "config_base_dir", lambda: self.home / "config")):
            p.start()
            self.addCleanup(p.stop)
        hicolor = data / "icons" / "hicolor"
        (hicolor / "scalable" / "apps").mkdir(parents=True)
        (hicolor / "index.theme").write_text("[Icon Theme]\nName=Hicolor\nDirectories=scalable/apps\n")
        (hicolor / "scalable" / "apps" / "fakebrowser.svg").write_bytes(SVG)


class ShippedTests(unittest.TestCase):
    def test_the_set(self):
        names = ri.shipped_names()
        self.assertGreaterEqual(len(names), 30)
        for icon in set(ri.NAME_ICONS.values()):
            self.assertIn(icon, names)
        for name in names:
            data = (ri.shipped_dir() / f"{name}.svg").read_bytes()
            self.assertLess(len(data), 2048, name)
            elements = set(re.findall(rb"<([a-zA-Z]+)", data))
            self.assertEqual(elements - {b"svg", b"path"}, set(), name)  # values only: no scripts, links, pictures
            self.assertNotRegex(data, rb"(?i)href|script|url\(", name)
            image = ri.shipped_image(name)
            self.assertIsNotNone(image, name)
            self.assertFalse(image.isNull(), name)
        self.assertIsNone(ri.shipped_image("../themes/nord"))
        self.assertIsNone(ri.shipped_image("no-such-icon"))

    def test_words(self):
        from kloopy import icon_words as iw
        self.assertEqual(set(iw.WORDS), set(ri.shipped_names()))  # every icon can be found, and nothing else

        def found(text):
            return [n for n in iw.in_order(ri.shipped_names()) if iw.matches(n, text)]
        self.assertEqual(found("arrow")[:4], ["up", "down", "left", "right"])
        self.assertEqual(found("Volume Up"), ["volume-up"])
        self.assertIn("mute", found("sound"))
        self.assertIn("delete", found(" tras"))
        self.assertEqual(found("nosuchthing"), [])
        self.assertEqual(len(found("")), len(iw.WORDS))
        for text in ("up", "down"):
            self.assertEqual(found(text)[0], text)

    def test_shortcuts_without_a_name(self):
        from kloopy import keycodes
        for mac, code, icon in ((False, 0x0116, "save"), (True, 0x0816, "save"), (False, 0x0450, "back"),
                                (True, 0x0450, ""), (True, 0x0116, "")):  # Option+Left is a word to the left
            with mock.patch.object(keycodes, "_IS_MACOS", mac):
                self.assertEqual(ri.builtin_icon(code), icon and f"kloopy:{icon}", (mac, hex(code)))
        self.assertLessEqual({*ri.SHORTCUT_ICONS.values(), *ri.SHORTCUT_ICONS_MAC.values()}, set(ri.shipped_names()))

    def test_stronger_lines(self):
        thin = ri.image_from_bytes((ri.shipped_dir() / "undo.svg").read_bytes(), svg=True, size=48)
        strong = ri.shipped_image("undo", 48)

        def ink(img):
            return sum(img.pixelColor(x, y).alpha() for x in range(48) for y in range(48))
        self.assertGreater(ink(strong), ink(thin) * 1.1)

    def test_actions_by_their_meaning(self):
        for keys, icon in (("LCTL(KC_C)", "copy"), ("LCTL(KC_V)", "paste"), ("LCTL(KC_Z)", "undo"),
                           ("KC_MPLY", "play-pause"), ("KC_VOLU", "volume-up"), ("KC_WBAK", "back"),
                           ("KC_UP", "up"), ("KC_DOWN", "down"), ("KC_PGDN", "page-down"), ("KC_DEL", "delete")):
            self.assertEqual(ri.builtin_icon(parse_keycode(keys)), f"kloopy:{icon}", keys)
        self.assertEqual(ri.builtin_icon(parse_keycode("KC_A")), "")

    def test_desktops_tabs_and_back_look_different(self):
        imgs = {n: ri.shipped_image(n, 48) for n in ("desktop-next", "tab-next", "forward")}
        self.assertNotEqual(imgs["desktop-next"], imgs["tab-next"])
        self.assertNotEqual(imgs["tab-next"], imgs["forward"])

    def test_packaged(self):
        for spec in ("linux", "macos", "windows"):
            text = (REPO / "packaging" / spec / "kloopy.spec").read_text()
            self.assertIn('"PyQt6.QtSvg"', text, spec)  # the SVG plugin comes along
            self.assertIn('(str(REPO / "kloopy" / "kloopy" / "data"), "kloopy/data")', text, spec)


class ChoicesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def test_save_load_remove(self):
        ri.save_choice(0x1234, "kloopy:copy", base_dir=self.dir)
        ri.save_choice(0x1235, "app:fakebrowser.desktop", "nano2:1", self.dir)
        self.assertEqual(ri.load_choices(self.dir), {"all": {0x1234: "kloopy:copy"}, "nano2:1": {0x1235: "app:fakebrowser.desktop"}})
        ri.save_choice(0x1234, "", base_dir=self.dir)
        self.assertEqual(ri.load_choices(self.dir), {"nano2:1": {0x1235: "app:fakebrowser.desktop"}})
        self.assertTrue(ri.icons_path(self.dir).read_text().endswith("\n"))
        with self.assertRaises(ValueError):
            ri.save_choice(1, "/usr/share/icons/x.svg", base_dir=self.dir)

    def test_bad_entries_left_out(self):
        ri.icons_path(self.dir).write_text(json.dumps({
            "all": {"1": "kloopy:copy", "2": "/etc/passwd", "x": "kloopy:copy", "3": 5, "70000": "kloopy:copy",
                    "4": "app:../../x", "5": "app:a\\b", "6": "kloopy:Copy"},
            "nano2:1": "nonsense", "7": {"1": "kloopy:copy"}}))
        self.assertEqual(ri.load_choices(self.dir), {"all": {1: "kloopy:copy"}, "7": {1: "kloopy:copy"}})
        ri.icons_path(self.dir).write_text("{broken")
        self.assertEqual(ri.load_choices(self.dir), {})

    def test_layer_order_like_the_names(self):
        choices = {"all": {9: "kloopy:copy"}, "nano2:1": {9: "kloopy:cut"}, "SER1:2": {9: "kloopy:paste"}}
        self.assertEqual(ri.layer_choices(choices, "nano2"), {1: {9: "kloopy:cut"}})
        self.assertEqual(ri.layer_choices(choices, "nano2", "SER1"), {2: {9: "kloopy:paste"}})  # its own first
        self.assertEqual(ri.layer_choices(choices, "nano2", "OTHER"), {1: {9: "kloopy:cut"}})

    def test_a_trackballs_first_own_choice_keeps_the_models(self):
        ri.save_choice(9, "kloopy:cut", "nano2:1", self.dir)
        scope = ri.scope_for("nano2", 2, "SER1", self.dir)
        self.assertEqual(scope, "SER1:2")
        self.assertEqual(ri.layer_choices(ri.load_choices(self.dir), "nano2", "SER1"), {1: {9: "kloopy:cut"}})


class ThemeTests(_Home, unittest.TestCase):
    def test_no_theme_set_falls_back(self):
        self.assertEqual(ri.desktop_icon_theme(), "")
        self.assertEqual(ri.theme_chain(), ["breeze", "hicolor", "Adwaita"])
        self.assertEqual(ri.find_linux_icon("fakebrowser"), self.home / "share/icons/hicolor/scalable/apps/fakebrowser.svg")

    def test_kdeglobals_without_icons_section(self):
        (self.home / "config").mkdir()
        (self.home / "config" / "kdeglobals").write_text("[General]\nColorScheme=BreezeDark\n")
        self.assertEqual(ri.theme_chain()[0], "breeze")
        (self.home / "config" / "kdeglobals").write_text("[Icons]\nTheme=Mine\n")
        mine = self.home / "share" / "icons" / "Mine"
        (mine / "48x48" / "apps").mkdir(parents=True)
        (mine / "index.theme").write_text("[Icon Theme]\nName=Mine\nInherits=hicolor\nDirectories=48x48/apps\n")
        self.assertEqual(ri.theme_chain(), ["Mine", "hicolor", "breeze", "Adwaita"])
        img = QImage(48, 48, QImage.Format.Format_ARGB32)
        img.fill(QColor("#10c040"))
        img.save(str(mine / "48x48" / "apps" / "fakebrowser.png"))
        self.assertEqual(ri.find_linux_icon("fakebrowser").suffix, ".png")  # the desktop's theme first

    @unittest.skipUnless(sys.platform.startswith("linux"), "the icon theme lookup is Linux's")
    def test_paths(self):
        own = self.home / "share" / "icons" / "hicolor" / "scalable" / "apps" / "fakebrowser.svg"
        self.assertEqual(ri.find_linux_icon(str(own)), own.resolve())
        outside = self.home / "elsewhere.svg"
        outside.write_bytes(SVG)
        self.assertIsNone(ri.find_linux_icon(str(outside)))
        for bad in ("../fakebrowser", "a/b", ".hidden", "", "x" * 300, "fake\x00browser"):
            self.assertIsNone(ri.find_linux_icon(bad), bad)

    def test_damaged_and_oversized_icons_are_none(self):
        self.assertIsNone(ri.image_from_bytes(b"<svg nonsense", svg=True))
        self.assertIsNone(ri.image_from_bytes(b"\x89PNG broken", svg=False))
        big = QImage(2000, 10, QImage.Format.Format_ARGB32)
        big.fill(0)
        path = self.home / "share" / "icons" / "hicolor" / "scalable" / "apps" / "big.png"
        big.save(str(path))
        self.assertIsNone(ri.linux_program_image("big"))
        huge = path.with_name("huge.svg")
        huge.write_bytes(SVG + b" " * ri.MAX_ICON_BYTES)
        self.assertIsNone(ri.linux_program_image("huge"))


class LoaderTests(_Home, unittest.TestCase):
    def loader(self):
        loader = ri.IconLoader(programs=lambda: FAKE)
        self.addCleanup(loader.deleteLater)
        return loader

    def wait(self, loader, ids):
        loader.want(ids)
        self.assertTrue(spin_until(lambda: all(loader.known(i) for i in ids), 5000))

    def test_programs_and_shipped(self):
        loader = self.loader()
        ids = ["kloopy:copy", "app:fakebrowser.desktop", "app:fakenotes.desktop", "app:fakemail.desktop",
               "app:uninstalled.desktop", "kloopy:no-such"]
        with as_linux():
            self.wait(loader, ids)
        self.assertIsNotNone(loader.image("kloopy:copy"))
        self.assertIsNotNone(loader.image("app:fakebrowser.desktop"))
        for none in ids[2:]:
            self.assertIsNone(loader.image(none), none)  # no icon, or not installed: the name shows
        self.assertEqual(loader.program_for_typed("FakeBrowser "), "fakebrowser.desktop")
        self.assertEqual([p.name for p in loader.installed()], [p.name for p in FAKE])

    def test_windows_and_mac_on_the_main_thread_one_at_a_time(self):
        loader = self.loader()
        calls = []

        def icon(ref, size):
            import threading
            calls.append(threading.current_thread() is threading.main_thread())
            img = QImage(size, size, QImage.Format.Format_ARGB32)
            img.fill(QColor("#123456"))
            return img
        with mock.patch.object(platform_support, "IS_LINUX", False), \
                mock.patch.object(platform_support, "program_icon", icon):
            self.wait(loader, ["app:fakebrowser.desktop", "app:fakenotes.desktop"])
        self.assertEqual(calls, [True, True])
        self.assertIsNotNone(loader.image("app:fakebrowser.desktop"))

    def test_never_logs_programs(self):
        loader = self.loader()
        with self.assertNoLogs("kloopy", "DEBUG"), as_linux():
            self.wait(loader, ["app:fakebrowser.desktop", "app:broken.desktop"])


class RingTests(unittest.TestCase):
    LABELS = [("Next Desktop", "Ctrl+Meta+Right"), ("Paste", "Ctrl+V"), ("Copy", "Ctrl+C"), ("Cut", "Ctrl+X"),
              ("Prev Desktop", "Ctrl+Meta+Left"), ("Undo", "Ctrl+Z"), ("Play / Pause", ""), ("Redo", "Ctrl+Shift+Z")]
    ICONS = ["desktop-next", "paste", "copy", "cut", "desktop-prev", "undo", "play-pause", "redo"]

    def ring(self, mode="both", style="disc", size=360, text=100):
        r = hud.GestureRing("window", size)
        self.addCleanup(r.deleteLater)
        r.apply_look(hud.HudSettings(style=style, size=size, icons=mode, text_size=text))
        r.set_labels(list(self.LABELS), False)
        r.set_icons([(ri.shipped_image(n), True) for n in self.ICONS])
        r.begin(40)
        r.move_to(44, 0, 0)
        r.opacity = 1.0
        return r

    def image(self, r):
        img = QImage(r.ring_size, r.ring_size, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        r._paint(QPainter(img))
        return img

    def test_names_looks_exactly_as_before(self):
        for style in hud.STYLES:
            with_icons = self.ring("names", style)
            plain = hud.GestureRing("window", 360)
            self.addCleanup(plain.deleteLater)
            plain.apply_look(hud.HudSettings(style=style, size=360))
            plain.set_labels(list(self.LABELS), False)
            plain.begin(40)
            plain.move_to(44, 0, 0)
            plain.opacity = 1.0
            self.assertEqual(self.image(with_icons), self.image(plain), style)

    def test_icons_change_the_picture(self):
        for style in hud.STYLES:
            names = self.image(self.ring("names", style))
            self.assertNotEqual(self.image(self.ring("both", style)), names, style)
            self.assertNotEqual(self.image(self.ring("icons", style)), names, style)

    def test_prev_and_next_desktop_fit_with_their_icons(self):
        """360 px and 100 % text, "Icons and names" on the disc and with labels only: no "…",
        also with a wider font (Windows' Segoe UI cut them before): the font gets a little
        smaller first."""
        if sys.platform == "win32" and QApplication.platformName() == "offscreen":
            self.skipTest("Qt's offscreen platform has no real font on Windows; the real one was checked by eye")
        cases = [("disc", 100), ("labels", 100)]
        if sys.platform.startswith("linux"):  # the fonts of the others are wider already
            cases += [("disc", 115), ("labels", 115), ("disc", 125)]
        for style, stretch in cases:
            r = self.ring("both", style)
            real_font = r._font

            def wide(real_font=real_font, stretch=stretch):
                font = real_font()
                # percent of Noto Sans' width: DejaVu Sans, for example, is 15 % wider by itself
                probe = QFont(font)
                probe.setPixelSize(100)
                probe.setBold(True)
                own = QFontMetricsF(probe).horizontalAdvance("Prev Desktop") / 659 * 100
                font.setStretch(max(100, round(stretch * 100 / own)))
                return font
            r._font = wide
            drawn = []
            real = QPainter.drawText

            def spy(painter, *args):
                if len(args) >= 3 and isinstance(args[2], str):
                    drawn.append(args[2])
                return real(painter, *args)
            with mock.patch.object(QPainter, "drawText", spy):
                self.image(r)
            for name in ("Prev Desktop", "Next Desktop"):
                self.assertIn(name, drawn, (style, stretch))

    def test_an_action_without_an_icon_shows_its_name(self):
        r = self.ring("icons")
        r.set_icons([None] * 8)
        names = self.ring("names")
        self.assertEqual(self.image(r), self.image(names))

    def test_tinted_with_the_lit_text(self):
        r = self.ring("icons", "pie")
        r.move_to(0, 0, GESTURE_NONE)
        dark = self.image(r)
        r.move_to(44, 0, 0)
        self.assertNotEqual(dark, self.image(r))


class GuideTests(_Home, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        from kloopy.macro_presets import launch_steps
        from kloopy.macros import encode_buffer
        steps = launch_steps("fakebrowser", "KDE / Linux")
        self.dev.write_macro_buffer(encode_buffer([steps], self.dev.info.macro_buffer_size))
        col = self.dev.model.gesture_cells_col
        self.dev.set_keycode(0, col + 0, QK_MACRO)               # East: the macro opening the browser
        self.dev.set_keycode(0, col + 2, parse_keycode("LCTL(KC_C)"))  # South: Copy
        self.ring = hud.GestureRing("window", 360)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []
        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, icons="both"),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.addCleanup(self.ctl.stop)
        with mock.patch.object(platform_support, "os_name", return_value="linux"):
            self.ctl.scan()
            self.link = self.ctl.links["mock"]
            self.link.refresh_labels()

    def test_candidates(self):
        cands = self.link.icon_candidates(0)
        self.assertEqual(cands[0], ["typed:fakebrowser"])
        self.assertEqual(cands[2], ["kloopy:copy"])

    def test_the_users_choice_first_and_a_missing_program_falls_back(self):
        ri.save_choice(parse_keycode("LCTL(KC_C)"), "app:fakenotes.desktop")
        loader = ri.IconLoader(programs=lambda: FAKE)
        self.addCleanup(loader.deleteLater)
        with as_linux():  # the macro is made for KDE / Linux: read as on Linux, on any system
            self.link.refresh_labels()
            self.assertEqual(self.link.icon_candidates(0)[2], ["app:fakenotes.desktop", "kloopy:copy"])
            hud.icon_entries(self.link, 0, loader)
            self.assertTrue(spin_until(lambda: loader.installed() is not None and loader.known("kloopy:copy"), 5000))
            hud.icon_entries(self.link, 0, loader)
            self.assertTrue(spin_until(lambda: loader.known("app:fakebrowser.desktop"), 5000))
            entries = hud.icon_entries(self.link, 0, loader)
        self.assertIsNotNone(entries[0])            # the macro's program, its own colours
        self.assertFalse(entries[0][1])
        self.assertTrue(entries[2][1])              # Fake Notes has no icon: Kloopy's copy icon, tinted

    def test_no_macros_read_with_names(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0))
        with mock.patch.object(self.dev, "read_macros_raw", side_effect=AssertionError("read")):
            self.link.refresh_labels()
        self.assertEqual(self.link.macro_programs, {})


class LongAndLayerIconTests(_Home, unittest.TestCase):
    """The outer band's long flicks get icons as the short ones do; a layer switch only the one
    the user chose."""

    def setUp(self):
        super().setUp()
        from kloopy import custom_channel as cc
        from kloopy.macro_presets import launch_steps
        from kloopy.macros import encode_buffer
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True, more_settings=True)
        self.dev.write_macro_buffer(encode_buffer([launch_steps("fakebrowser", "KDE / Linux")],
                                                  self.dev.info.macro_buffer_size))
        self.col = self.dev.model.gesture_cells_col
        self.dev.set_keycode(0, self.col + 4, QK_TO | 1)  # West: to layer 1
        m = cc.LongFlicks(on=True, limit=100)
        m.keys[0][0] = QK_MACRO                          # long East: the macro opening the browser
        m.keys[0][6] = parse_keycode("LCTL(KC_C)")       # long North: Copy
        m.keys[0][2] = QK_TO | 2                         # long South: to layer 2
        cc.CustomChannelClient(self.dev.xfer).write_long(m)
        self.ring = hud.GestureRing("window", 360)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []
        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, icons="icons"),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.addCleanup(self.ctl.stop)
        with mock.patch.object(platform_support, "os_name", return_value="linux"):
            self.ctl.scan()
            self.link = self.ctl.links["mock"]
            self.link.refresh_labels()

    def test_long_candidates(self):
        c = self.link.long_icon_candidates(0, {0, 2, 6})
        self.assertEqual(c[0], ["typed:fakebrowser"])
        self.assertEqual(c[6], ["kloopy:copy"])
        self.assertEqual(c[2], [])  # a layer switch without a choice: its name
        self.assertEqual(self.link.long_icon_candidates(0, {6})[0], [])  # not long now

    def test_layer_switch_takes_the_users_choice(self):
        self.assertEqual(self.link.icon_candidates(0)[4], [])
        ri.save_choice(QK_TO | 1, "kloopy:desktop-next")
        ri.save_choice(QK_TO | 2, "kloopy:undo")
        self.link.refresh_labels()
        self.assertEqual(self.link.icon_candidates(0)[4], ["kloopy:desktop-next"])
        self.assertEqual(self.link.long_icon_candidates(0, {2})[2], ["kloopy:undo"])

    def test_the_band_gets_its_icons(self):
        loader = ri.IconLoader(programs=lambda: FAKE, parent=self.ctl)
        loader.changed.connect(self.ctl._apply_icons)
        self.ctl.icons = loader
        with as_linux():
            self.dev.simulate_gesture([(30, 0, 0)])
            self.dev._events.pop()  # held: no END
            for ev in self.link.poll():
                self.ctl.handle(self.link, ev)
            self.assertTrue(self.ring.long_labels)
            self.assertTrue(spin_until(lambda: len(self.ring.long_icons) == 8 and self.ring.long_icons[6] is not None
                                       and self.ring.long_icons[0] is not None, 5000))
        self.assertIsNone(self.ring.long_icons[2])  # the layer switch keeps its name
        self.assertTrue(self.ring.long_icons[6][1])  # Kloopy's own: tinted
        self.assertFalse(self.ring.long_icons[0][1])  # the program's own colours
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0))  # Names
        self.assertEqual(self.ring.long_icons, [])


class LongBandPictureTests(unittest.TestCase):
    """The outer band with icons: Names looks as before, the other two differ, a direction
    without an icon shows its name, and the full name in the middle works with icons only."""

    def ring(self, mode, long_icons, centre="off"):
        r = hud.GestureRing("window", 360)
        self.addCleanup(r.deleteLater)
        r.apply_look(hud.HudSettings(size=360, icons=mode, centre_name=centre))
        r.set_labels([("A", "")] * 8, False)
        r.set_long([("Fake Browser", ""), ("", ""), ("Layer 2", "")] + [("", "")] * 3 + [("Copy", "")] + [("", "")])
        r.set_long_icons(long_icons)
        r.begin(40)
        r.move_to(160, 0, 0, is_long=True)
        r.opacity = 1.0
        return r

    def image(self, r):
        r.resize(r.ring_size + r.panel_width(), r.ring_size)
        img = QImage(r.width(), r.height(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        r.render(img)  # the band is painted with the widget, after the inner ring
        return img

    def icons(self):
        return [(ri.shipped_image("copy"), True)] + [None] * 5 + [(ri.shipped_image("paste"), True), None]

    def test_three_settings(self):
        plain = self.image(self.ring("names", []))
        self.assertEqual(self.image(self.ring("names", self.icons())), plain)
        both, only = self.image(self.ring("both", self.icons())), self.image(self.ring("icons", self.icons()))
        self.assertNotEqual(both, plain)
        self.assertNotEqual(only, plain)
        self.assertNotEqual(both, only)
        self.assertEqual(self.image(self.ring("icons", [None] * 8)), plain)  # no icon: the name

    def test_names_with_icons_only(self):
        r = self.ring("icons", self.icons(), centre="fires")
        drawn = []
        real = QPainter.drawText

        def spy(painter, *args):
            if len(args) >= 3 and isinstance(args[2], str):
                drawn.append(args[2])
            return real(painter, *args)
        with mock.patch.object(QPainter, "drawText", spy):
            self.image(r)
        self.assertNotIn("Copy", drawn)    # its icon instead
        self.assertIn("Layer 2", drawn)    # no icon: the name
        self.assertEqual(r._centre_name()[0], "Fake Browser")  # the lit long flick, in full in the middle


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "hud.json"
        for p in (mock.patch.object(platform_support, "autostart_enabled", return_value=False),
                  mock.patch.object(platform_support, "hud_window_mode", return_value="window")):
            p.start()
            self.addCleanup(p.stop)

    def test_setting(self):
        self.assertEqual(hud.HudSettings().icons, "names")
        self.assertEqual(hud.HudSettings.from_dict({"icons": "icons"}).icons, "icons")
        self.assertEqual(hud.HudSettings.from_dict({"icons": "pictures"}).icons, "names")
        from kloopy.hud_settings_dialog import HudSettingsDialog
        d = HudSettingsDialog(settings_path=self.path, running=lambda: True, start=lambda: None,
                              trackballs=lambda s: [], example_programs=lambda: FAKE)
        self.addCleanup(d.deleteLater)
        self.assertTrue(d.lbl_icons_hint.isHidden())
        self.assertEqual(d.preview.ring.layer_name, "Control")  # names: the preview as before
        d.cmb_centre.setCurrentIndex(d.cmb_centre.findData("off"))
        d.cmb_icons.setCurrentIndex(d.cmb_icons.findData("icons"))
        self.assertFalse(d.lbl_icons_hint.isHidden())  # recommends the name in the middle
        self.assertEqual(d.preview.ring.layer_name, "Example: Launcher")
        self.assertGreaterEqual(sum(1 for e in d.preview.ring.icons if e is not None), 4)  # filled up, never empty
        before = set(Path(self.tmp.name).iterdir())
        d.accept()
        self.assertEqual(set(Path(self.tmp.name).iterdir()) - before, {self.path})  # the example writes nothing
        self.assertEqual(json.loads(self.path.read_text())["icons"], "icons")


class LoaderEndsTests(unittest.TestCase):
    """The reading thread must not touch Qt once its window or the program is gone: that crashed."""

    def test_with_its_window(self):
        from PyQt6 import sip
        from PyQt6.QtCore import QObject

        reading, go_on = threading.Event(), threading.Event()

        def programs():
            reading.set()
            go_on.wait(5)
            return FAKE
        owner = QObject()
        loader = ri.IconLoader(programs, parent=owner)
        loader.want(["app:x"])
        self.assertTrue(reading.wait(5))
        with mock.patch.object(threading, "excepthook") as hook:
            sip.delete(owner)
            self.assertTrue(loader._life.gone)
            go_on.set()
            loader._life.thread.join(5)
            self.assertFalse(loader._life.thread.is_alive())
        hook.assert_not_called()
        loader._start()  # nothing starts again
        self.assertFalse(loader._life.thread.is_alive())

    def test_with_the_program(self):
        code = ("import safe_env\nfrom PyQt6.QtGui import QGuiApplication\nfrom kloopy import ring_icons as r\n"
                "a = QGuiApplication([])\nx = r.IconLoader(lambda: [])\n"
                "x.want(['kloopy:' + n for n in r.shipped_names()])\n"
                "import atexit\natexit.register(lambda: print(x._life.thread.is_alive()))\nr.atexit.unregister(r._end_all)\n"
                "r.atexit.register(lambda: (r._end_all(), print(x._life.thread.is_alive())))")
        here = Path(__file__).resolve().parent
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=os.pathsep.join((str(here.parent), str(here))))
        done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stdout.split()[0], done.stderr), (0, "False", ""))


if __name__ == "__main__":
    unittest.main()
