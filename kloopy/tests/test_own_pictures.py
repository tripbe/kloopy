"""Pictures of the user's own as icons (ring_icons.add_own): what is taken, what is kept, what is refused."""

import struct
import sys
import unittest
import zlib
from pathlib import Path
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from tests_support import qt_app
from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QColor, QImage

from kloopy import platform_support, ring_icons as ri

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_hud import spin_until  # noqa: E402
from tests.test_ring_icons import _Home  # noqa: E402


def picture(w, h, kind="PNG", color="#00ff00"):
    img = QImage(w, h, QImage.Format.Format_RGB32 if kind == "JPEG" else QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    img.setText("Comment", "secret place")
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    assert img.save(buf, kind)
    return bytes(buf.data())


def ico(*sizes):
    """An .ico file with a PNG for each size."""
    pngs, offset = [picture(s, s) for s in sizes], 6 + 16 * len(sizes)
    out = struct.pack("<HHH", 0, 1, len(sizes))
    for s, data in zip(sizes, pngs):
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    return out + b"".join(pngs)


SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#00f"/>%s</svg>'


class OwnPictureTests(_Home, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        qt_app()

    def add(self, data, name="x.png"):
        path = self.home / name
        path.write_bytes(data)
        return ri.add_own(path)

    def kept(self, icon_id):
        return ri.own_dir() / f"{icon_id[4:]}.png"

    def test_kinds_and_shape(self):
        for data, name in ((picture(300, 200), "a.png"), (picture(300, 200, "JPEG"), "b.jpg"),
                           (picture(300, 200), "wrong-name.txt"), (ico(16, 64), "c.ico"), (SVG % b"", "d.svg")):
            with self.subTest(name):
                icon_id = self.add(data, name)
                self.assertTrue(ri.ID_RE.fullmatch(icon_id))
                self.assertIn(icon_id, ri.own_ids())
                self.assertEqual(ri.own_image(icon_id).width(), ri.ICON_PX)
                kept = QImage(str(self.kept(icon_id)))
                self.assertEqual(kept.width(), kept.height())
                self.assertLessEqual(kept.width(), ri.OWN_PX)
        self.assertEqual(QImage(str(self.kept(self.add(ico(16, 64))))).width(), 64)  # the largest in it

    def test_only_the_picture_is_kept(self):
        data = picture(50, 50)
        self.assertIn(b"secret place", data)
        icon_id = self.add(data)
        self.assertNotIn(b"secret place", self.kept(icon_id).read_bytes())
        self.assertEqual(self.add(data), icon_id)  # the same picture again: once
        self.assertEqual(ri.own_ids(), [icon_id])

    def test_refused(self):
        def png_claiming(w, h):
            def chunk(kind, body):
                return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
            return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", b"") + chunk(b"IEND", b"")

        gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
        for name, data in {
            "nothing": b"", "text": b"hello", "half": picture(300, 300)[:120], "huge": png_claiming(60000, 60000), "gif": gif,
            "other file": SVG % b'<image href="file:///etc/passwd"/>', "link": SVG % b"<use xlink:href='other.svg#a'/>",
            "entity": b'<!DOCTYPE svg [<!ENTITY a "b">]>' + SVG % b"&a;", "style": SVG % b"<style>@import 'x.css';</style>",
            "url": SVG % b'<rect fill="url(http://example.org/x)"/>', "html": b"<html></html>", "broken svg": b"<svg><rect",
        }.items():
            with self.subTest(name), self.assertRaises(ri.PictureError):
                self.add(data)
        with self.assertRaises(ri.PictureError):
            ri.add_own(self.home)  # a folder
        with mock.patch.object(ri, "MAX_PICTURE_BYTES", 10), self.assertRaises(ri.PictureError):
            self.add(picture(20, 20))
        self.assertEqual(ri.own_ids(), [])

    def test_limit(self):
        with mock.patch.object(ri, "MAX_OWN", 1):
            first = self.add(picture(20, 20))
            self.assertEqual(self.add(picture(20, 20)), first)
            with self.assertRaises(ri.PictureError):
                self.add(picture(20, 20, color="#ff0000"))

    def test_the_guide_reads_only_kloopys_copy(self):
        icon_id = self.add(picture(40, 40))
        loader = ri.IconLoader(programs=lambda: [])
        loader.want([icon_id, "own:0123456789abcdef"])
        self.assertTrue(spin_until(lambda: loader.known("own:0123456789abcdef"), 5000))
        self.assertIsNotNone(loader.image(icon_id))
        self.assertIsNone(loader.image("own:0123456789abcdef"))  # gone: as no choice
        self.kept(icon_id).write_bytes(SVG % b"")  # put there by something else
        self.assertIsNone(ri.own_image(icon_id))
        for bad in ("own:../../etc/passwd", "own:", "own:0123456789ABCDEF"):
            self.assertIsNone(ri.own_image(bad))
            with self.assertRaises(ValueError):
                ri.save_choice(6, bad)

    def test_delete_takes_the_choices_along(self):
        icon_id, other = self.add(picture(40, 40)), self.add(picture(40, 40, color="#ff0000"))
        ri.save_choice(6, icon_id)
        ri.save_choice(7, icon_id, "nano2:3")
        ri.save_choice(8, other)
        self.assertEqual(ri.uses(icon_id), 2)
        ri.delete_own(icon_id)
        self.assertEqual((ri.load_choices(), ri.own_ids()), ({"all": {8: other}}, [other]))
        self.assertEqual(ri.for_backup("nano2"), {})
        self.assertEqual(ri.from_backup({"all": {"8": other}}), {})

    def test_a_full_disk_leaves_nothing_behind(self):
        with mock.patch.object(platform_support.os, "replace", side_effect=OSError(28, "No space left")), self.assertRaises(OSError):
            self.add(picture(40, 40))
        self.assertEqual(list(ri.own_dir().iterdir()), [])


if __name__ == "__main__":
    unittest.main()
