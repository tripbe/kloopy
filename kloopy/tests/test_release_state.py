"""The version, the changelog and the ready-made firmware belong together. Between releases the version ends in
.dev0; the pull request that takes that off (CLAUDE.md, Releases) must bring the date and fresh firmware."""

import re
import shutil
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy
from kloopy import __version__, firmware_variants as fv

ROOT = Path(__file__).resolve().parents[2]
PREBUILT = ROOT / "firmware" / "prebuilt"


class ReleaseStateTests(unittest.TestCase):
    def test_changelog_starts_with_this_version(self):
        version, when = re.search(r"^## (\S+) \((.+)\)$", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M).groups()
        self.assertEqual(version, __version__.removesuffix(".dev0"))
        if __version__.endswith(".dev0"):
            self.assertEqual(when, "not released yet")
        else:
            self.assertRegex(when, r"^\d{4}-\d\d-\d\d$")

    def test_a_release_has_firmware_from_this_source(self):
        self.assertRegex((PREBUILT / fv.SOURCE).read_text(encoding="utf-8"), r"^[0-9a-f]{64}\n$")
        if not __version__.endswith(".dev0"):
            self.assertTrue(fv.is_current(PREBUILT), "firmware/prebuilt is older than the firmware's source: refresh it "
                                                     "from the kloopy-firmware-variants artifact (its README)")

    def test_what_counts_as_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            shutil.copytree(ROOT / "firmware", repo / "firmware", ignore=shutil.ignore_patterns("prebuilt"))
            for name in (".github/scripts/fetch-qmk.sh", "kloopy/build-firmware.sh"):
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ROOT / name, repo / name)
            before = fv.source_hash(repo)
            self.assertEqual(before, fv.source_hash(ROOT))
            (repo / "firmware" / "aplus_kde" / "build_opts.h").write_text("// the user's own options")
            (repo / "firmware" / "mouse_kde" / "config.h").write_text("// no ready-made firmware for this one")
            code = repo / "firmware" / "common" / "pk_leds.c"
            lines = code.read_bytes().replace(b"\r\n", b"\n")  # a checkout on Windows may have CRLF already
            code.write_bytes(lines.replace(b"\n", b"\r\n"))
            self.assertEqual(before, fv.source_hash(repo))
            (repo / fv.SOURCE).write_text(before + "\n")
            self.assertTrue(fv.is_current(repo, repo))
            code.write_bytes(code.read_bytes() + b"// changed\n")
            self.assertFalse(fv.is_current(repo, repo))


if __name__ == "__main__":
    unittest.main()
