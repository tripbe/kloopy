"""Ready-made firmware variants (firmware/variants.json, kloopy.firmware_variants)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import firmware_builder as fb  # noqa: E402
from kloopy import firmware_variants as fv  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402

REPO = Path(__file__).resolve().parents[2]


def make_uf2(payload: bytes, base: int = 0x10000000) -> bytes:
    """A minimal UF2 file holding `payload` (256-byte blocks, like the RP2040's)."""
    out = b""
    chunks = [payload[i:i + 256] for i in range(0, len(payload), 256)]
    for n, chunk in enumerate(chunks):
        head = struct.pack("<IIIIIIII", fv.UF2_MAGIC0, fv.UF2_MAGIC1, 0x2000, base + 256 * n,
                           len(chunk), n, len(chunks), 0xE48BFF56)
        out += head + chunk.ljust(476, b"\0") + struct.pack("<I", 0x0AB16F30)
    return out


def firmware_with(recipe_id: int, pad: int = 300) -> bytes:
    # the marker straddles a 256-byte block boundary on purpose
    body = b"\x01" * 252 + fv.RECIPE_MARKER + struct.pack("<I", recipe_id) + b"\x02" * pad
    return make_uf2(body)


class VariantFileTests(unittest.TestCase):
    def test_shipped_variants(self):
        vs = fv.load_variants()
        ids = [v.id for v in vs]
        self.assertEqual(ids[0], "standard")
        self.assertEqual(len(ids), len(set(ids)))
        for pid in ("aplus", "nano2", "adept"):
            self.assertEqual(fv.default_variant(pid).id, "standard")
        for v in vs:
            for key in v.options:
                self.assertIn(key, fb.OPTIONS_BY_KEY, v.id)
            for pid in v.products:
                self.assertIn(pid, MODELS_BY_ID)
        lg = next(v for v in vs if v.id == "layer-gestures")
        self.assertTrue(lg.experimental and lg.changes_layout)
        self.assertEqual([v.id for v in fv.variants_for("nano2")][0], "standard")
        self.assertNotIn("nano-click-gestures", [v.id for v in fv.variants_for("aplus")])

    def test_fingerprints(self):
        from kloopy.firmware_manager import Recipe
        for pid in ("aplus", "nano2", "adept"):
            ids = {v.recipe(pid).recipe_id for v in fv.variants_for(pid)}
            self.assertEqual(len(ids), len(fv.variants_for(pid)), pid)  # all different
            # a user's own build with the default options is "Standard" too
            own = Recipe("my build", pid, "kloopy", fb.default_options(MODELS_BY_ID[pid]))
            self.assertEqual(fv.variant_for_recipe_id(pid, own.recipe_id).id, "standard")
        self.assertIsNone(fv.variant_for_recipe_id("aplus", 0))
        self.assertIsNone(fv.variant_for_recipe_id("aplus", 0x12345678))
        lg = fv.variant_for_recipe_id("nano2", next(
            v for v in fv.load_variants() if v.id == "layer-gestures").recipe("nano2").recipe_id)
        self.assertEqual(lg.id, "layer-gestures")

    @unittest.skipIf(sys.platform == "win32", "the build scripts need bash")
    def test_file_names(self):
        """No keyboard, desktop or maker names; the scripts and the app agree."""
        import subprocess

        from kloopy import firmware_catalog as fc

        names = [v.uf2_name(pid) for v in fv.load_variants() for pid in v.products]
        self.assertEqual(len(set(names)), len(names))
        self.assertIn("kloopy-nano2-click-gestures.uf2", names)  # the name of the release download
        for pid, target in fc.TARGETS.items():
            for args, name in (([], target.uf2_name()), (["--stock"], target.uf2_name(stock=True))):
                out = subprocess.run(["bash", str(REPO / "kloopy/build-firmware.sh"), "--print-name", *args, pid],
                                     capture_output=True, text=True, check=True)
                self.assertEqual(out.stdout.strip(), name)
                names.append(name)
        self.assertEqual(len(set(names)), len(names))  # an own build never looks ready-made
        for name in names:
            self.assertNotRegex(name, "(?i)kde|ploopy")

    def test_bad_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "v.json"
            self.assertEqual(fv.load_variants(p), [])
            p.write_text("{not json")
            self.assertEqual(fv.load_variants(p), [])
            p.write_text(json.dumps({"schema": "other", "variants": [{"id": "x"}]}))
            self.assertEqual(fv.load_variants(p), [])

    def test_ids_that_are_no_plain_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "v.json"
            f.write_text(json.dumps({"schema": fv.VARIANTS_SCHEMA, "variants": [
                {"id": "../evil"}, {"id": "a/b"}, {"id": "ok\n"}, {"id": "Up"}, {"id": "x", "file_word": "../evil"},
                {"id": "good-1_a", "file_word": "word"}]}))
            self.assertEqual([v.id for v in fv.load_variants(f)], ["good-1_a"])

    def test_firmware_marker_matches(self):
        src = (REPO / "firmware/common/pk_via.c").read_text(encoding="utf-8")
        self.assertIn("pk_recipe_marker[2] __attribute__((used)) = {0x49524C4BUL", src)
        self.assertEqual(struct.pack("<I", 0x49524C4B), fv.RECIPE_MARKER)


class Uf2Tests(unittest.TestCase):
    def test_recipe_id_from_a_file(self):
        self.assertEqual(fv.uf2_recipe_id(firmware_with(0x8D1D6646)), 0x8D1D6646)
        self.assertEqual(fv.uf2_recipe_id(firmware_with(0)), 0)
        self.assertIsNone(fv.uf2_recipe_id(make_uf2(b"\x00" * 600)))  # no marker
        self.assertIsNone(fv.uf2_recipe_id(b"not a uf2"))


class SetTests(unittest.TestCase):
    def _set(self, folder: Path, variants, tamper=None):
        for v in variants:
            for pid in v.products:
                d = folder / v.id
                d.mkdir(parents=True, exist_ok=True)
                rid = v.recipe(pid).recipe_id if tamper != (v.id, pid) else 0x0BAD0BAD
                (d / v.uf2_name(pid)).write_bytes(firmware_with(rid))
        fv.write_sums(folder)

    def test_check_a_built_set(self):
        variants = fv.load_variants()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            self._set(out, variants)
            self.assertEqual(fv.check(out, variants), [])
            line = (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines()[0]
            self.assertRegex(line, r"^[0-9a-f]{64}  [a-z-]+/kloopy-[a-z0-9-]+\.uf2$")
            # a changed file, a wrong fingerprint, a missing product
            f = next((out / "standard").glob("*.uf2"))
            f.write_bytes(f.read_bytes() + b"x")
            problems = fv.check(out, variants)
            self.assertTrue(any("checksum" in p for p in problems))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self._set(out, variants, tamper=("layer-gestures", "adept"))
            self.assertTrue(any("not 0x" in p for p in fv.check(out, variants)))
            (out / "standard" / "kloopy-nano2-standard.uf2").unlink()
            self.assertTrue(any(p.startswith("missing") for p in fv.check(out, variants)))

    def test_prebuilt_lookup_by_variant(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._set(repo / "firmware" / "prebuilt", fv.load_variants())
            with mock.patch.object(fb, "REPO_DIR", repo):
                m = MODELS_BY_ID["nano2"]
                std = fb.prebuilt_uf2(m)
                self.assertEqual(std.parent.name, "standard")
                fb.verify_prebuilt(std)
                lg = fb.prebuilt_uf2(m, "layer-gestures")
                self.assertEqual(lg.parent.name, "layer-gestures")
                fb.verify_prebuilt(lg)
                self.assertIsNone(fb.prebuilt_uf2(MODELS_BY_ID["aplus"], "nano-click-gestures"))
                h = hashlib.sha256(lg.read_bytes()).hexdigest()
                self.assertIn(f"{h}  layer-gestures/{lg.name}",
                              (repo / "firmware/prebuilt/SHA256SUMS").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
