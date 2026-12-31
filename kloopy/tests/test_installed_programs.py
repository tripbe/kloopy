"""The list of installed programs: read from made-up folders, never from this computer's."""

import os
import plistlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app, real_program_sources  # noqa: E402
from kloopy import installed_programs as ip, platform_support as ps  # noqa: E402
from kloopy.installed_programs import Program  # noqa: E402
from kloopy.platform_support import ProgramSources  # noqa: E402
from kloopy.program_picker import ProgramDialog, ProgramPicker  # noqa: E402


def lnk(target="", wide=False):
    """A Windows shortcut with only the parts Kloopy reads."""
    head = b"\x4c\0\0\0" + b"\0" * 16 + struct.pack("<I", 3 if target else 1)
    head += b"\0" * (0x4C - len(head)) + struct.pack("<H", 4) + b"\0" * 4
    if not target:
        return head
    size = 0x24 if wide else 0x1C
    text = (target + "\0").encode("latin-1", "replace")
    offsets = [size, 1, 0, size, 0, 0] + ([size + len(text), 0] if wide else [])
    body = struct.pack(f"<{len(offsets)}I", *offsets) + text + ((target + "\0").encode("utf-16-le") if wide else b"")
    return head + struct.pack("<I", len(body) + 4) + body


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def put(self, name, data):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())

    def desktop(self, name, extra="", exec_="", title="Thing", head="[Desktop Entry]\nType=Application\n"):
        self.put(name, f"{head}Name={title}\nExec={exec_}\n{extra}\n[Desktop Action new]\nName=Other\nExec=wrong\n")


class LinuxTests(Case):
    def read(self, desktop="kde", languages=(), folders=("a", "b")):
        return ip.read(ProgramSources("linux", [(self.tmp / f, "") for f in folders], desktop, languages))

    def test_what_is_typed(self):
        self.desktop("a/vlc.desktop", "Name[de]=VLC-Spieler", "vlc --started-from-file %U", "VLC")
        self.desktop("a/dolphin.desktop", "", "dolphin %u", "Dolphin")
        self.desktop("a/htop.desktop", "Terminal=true", "htop", "Htop")
        self.desktop("a/flat.desktop", "", "/usr/bin/flatpak run --file-forwarding org.x.Y @@u %U @@", "Flat")
        self.assertEqual(self.read(), [Program("Dolphin", "dolphin"), Program("Flat", "Flat"), Program("Htop", "Htop"),
                                       Program("VLC", "VLC")])
        self.assertIn(Program("VLC-Spieler", "VLC-Spieler"), self.read(languages=("de_AT", "de")))
        self.assertEqual(self.read("gnome"), [Program("Dolphin", "dolphin"), Program("Flat", "/usr/bin/flatpak run org.x.Y"),
                                              Program("VLC", "vlc --started-from-file")])

    def test_what_is_left_out(self):
        self.desktop("a/hidden.desktop", "NoDisplay=true", "one")
        self.desktop("b/hidden.desktop", "", "one")  # the first folder wins
        self.desktop("a/gnome.desktop", "OnlyShowIn=GNOME;", "two")
        self.desktop("a/notkde.desktop", "NotShowIn=KDE;", "three")
        self.desktop("a/gone.desktop", "TryExec=not-installed-anywhere", "four")
        self.desktop("a/link.desktop", head="[Desktop Entry]\nType=Link\n")
        self.desktop("a/broken.desktop", "", "'five", title="")
        self.put("a/binary.desktop", bytes(range(256)))
        self.assertEqual(self.read(), [])
        self.assertEqual(self.read(folders=("missing",)), [])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no pipes")
    def test_a_pipe_does_not_block(self):
        (self.tmp / "a").mkdir()
        os.mkfifo(self.tmp / "a" / "x.desktop")
        self.assertEqual(self.read(), [])


class WindowsTests(Case):
    def test_what_is_typed(self):
        for name, data in {
            "VLC media player": lnk(r"C:\Program Files\VLC\vlc.exe"), "Notepad": lnk(r"C:\Windows\System32\notepad.exe", True),
            "Sub/My Tool": lnk(r"D:\Töol\tool.exe", True), "Office": lnk(), "Manual": lnk(r"C:\x\manual.pdf"),
            "Uninstall VLC": lnk(r"C:\x\un.exe"), "Broken": b"\x4c\0\0\0",
        }.items():
            self.put(f"menu/{name}.lnk", data)
        src = ProgramSources("windows", [(self.tmp / "menu", r"%AppData%\Menu")], path_dirs=(r"C:\Windows\system32",),
                             app_paths={"vlc.exe": r"C:\Program Files\VLC\VLC.exe"})
        self.assertEqual({p.name: p.typed for p in ip.read(src)}, {
            "VLC media player": "vlc", "Notepad": "notepad", "My Tool": r'"%AppData%\Menu\Sub\My Tool.lnk"',
            "Office": r'"%AppData%\Menu\Office.lnk"', "Broken": r'"%AppData%\Menu\Broken.lnk"'})


    def test_the_right_program_or_the_shortcut_itself(self):
        def args(data):
            return data[:0x14] + bytes([data[0x14] | 0x20]) + data[0x15:]

        cmd, steam = r"C:\Windows\System32\cmd.exe", r"C:\Steam\steam.exe"
        for name, data in {
            "a/Task Manager": lnk(), "a/Command Prompt": lnk(cmd), "a/Tools Prompt": args(lnk(cmd)),
            "a/VLC": lnk(r"C:\VLC\vlc.exe"), "a/VLC - reset": args(lnk(r"C:\VLC\vlc.exe")),
            "a/Ollama": lnk(r"C:\Windows\System32\ollama app.exe"), "a/Startup/Kloopy": lnk(r"C:\K\Kloopy.exe"),
            "a/Steam/Steam": lnk(steam), "b/Steam": lnk(steam),
        }.items():
            self.put(f"{name}.lnk", data)
        src = ProgramSources("windows", [(self.tmp / "a", "%A%"), (self.tmp / "b", "%B%")],
                             path_dirs=(r"C:\Windows\System32",),
                             app_paths={"vlc.exe": r"C:\VLC\vlc.exe", "setup.exe": "", "OneDriveFileLauncher.exe": ""})
        self.assertEqual([(p.name, p.typed) for p in ip.read(src)], [
            ("Command Prompt", "cmd"), ("Ollama", r'"%A%\Ollama.lnk"'), ("Steam", r'"%A%\Steam\Steam.lnk"'),
            ("Task Manager", r'"%A%\Task Manager.lnk"'), ("Tools Prompt", r'"%A%\Tools Prompt.lnk"'), ("VLC", "vlc"),
            ("VLC - reset", r'"%A%\VLC - reset.lnk"')])


class MacTests(Case):
    def test_apps(self):
        for app in ("Safari.app/Contents/Helper.app", "Utilities/Terminal.app", ".Hidden.app"):
            (self.tmp / app).mkdir(parents=True)
        self.assertEqual(ip.read(ProgramSources("macos", [(self.tmp, "")])),
                         [Program("Safari", "Safari"), Program("Terminal", "Terminal")])

    def test_the_id_in_front_is_the_bundles(self):
        for app, data in (("Safari", plistlib.dumps({"CFBundleIdentifier": "com.apple.Safari"}, fmt=plistlib.FMT_BINARY)),
                          ("Bad", b"no plist"), ("Odd", plistlib.dumps({"CFBundleIdentifier": 5}))):
            (self.tmp / f"{app}.app/Contents").mkdir(parents=True)
            (self.tmp / f"{app}.app/Contents/Info.plist").write_bytes(data)
        (self.tmp / "iPad.app").mkdir()
        found = {p.name: (p.ident, p.front_id) for p in ip.read(ProgramSources("macos", [(self.tmp, "")]))}
        self.assertEqual(found, {"Safari": ("Safari", "com.apple.Safari"), "Bad": ("Bad", "Bad"), "Odd": ("Odd", "Odd"),
                                 "iPad": ("iPad", "iPad")})  # ident unchanged: chosen icons are stored with it


class SourcesTests(unittest.TestCase):
    """Where it would look; nothing is read there."""

    def test_linux(self):
        env = {"XDG_DATA_HOME": "/h", "XDG_DATA_DIRS": "/x:/y", "LANG": "de_AT.UTF-8", "LANGUAGE": "", "PATH": "/bin"}
        with mock.patch.multiple(ps, IS_WINDOWS=False, IS_MACOS=False), mock.patch.dict(os.environ, env, clear=True):
            src = real_program_sources()
        self.assertEqual([f for f, _p in src.folders], [Path(d) / "applications" for d in ("/h", "/x", "/y")])
        self.assertEqual(src.languages, ("de_AT", "de"))

    def test_windows(self):
        with mock.patch.multiple(ps, IS_WINDOWS=True, IS_MACOS=False, _windows_app_paths=lambda: {"a.exe": "b"}), \
                mock.patch.dict(os.environ, {"AppData": "/roaming", "PATH": ""}, clear=True):
            src = real_program_sources()
        self.assertEqual([p for _f, p in src.folders], [r"%AppData%\Microsoft\Windows\Start Menu\Programs"])
        self.assertEqual(src.app_paths, {"a.exe": "b"})


FOUND = [Program("Dolphin", "dolphin"), Program("Editor", "ed1"), Program("Editor", "ed2"), Program("VLC media player", "vlc")]


class PickerTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()

    def picker(self, found=FOUND, text=""):
        with mock.patch.object(ip, "read", side_effect=found if isinstance(found, Exception) else lambda: found):
            w = ProgramPicker(text)
            w._reader.wait()
        self.addCleanup(w.deleteLater)
        w._look()
        return w

    def rows(self, w):
        return [w.list.item(i).text() for i in range(w.list.count())]

    def test_search_and_pick(self):
        w = self.picker()
        self.assertEqual(self.rows(w), ["Dolphin", "Editor (ed1)", "Editor (ed2)", "VLC media player"])
        w.edit.setText("vl")
        self.assertEqual(self.rows(w), ["VLC media player"])
        w.list.setCurrentRow(0)
        self.assertEqual((w.text, w.name), ("vlc", "VLC media player"))
        w.edit.setText("vlc --fullscreen")
        self.assertEqual((w.text, w.name, w.list.count()), ("vlc --fullscreen",) * 2 + (0,))
        self.assertIn("anyway", w.lbl.text())

    def test_the_arrow_keys_go_through_the_list(self):
        w = self.picker()
        for row in range(4):
            w.list.setCurrentRow(row)
            self.assertEqual((w.text, w.list.count()), (FOUND[row].typed, 4))

    def test_without_a_list(self):
        for found in ([], OSError("no")):
            w = self.picker(found, "vlc")
            self.assertTrue(w.list.isHidden())
            self.assertIn("Type the name yourself", w.lbl.text())
            self.assertEqual(w.text, "vlc")

    def test_typing_while_it_reads(self):
        with mock.patch.object(ip, "Reader") as reader:
            reader.return_value.programs = None
            dlg = ProgramDialog("t")
            self.addCleanup(dlg.deleteLater)
            self.assertFalse(dlg.btn_ok.isEnabled())
            dlg.picker.edit.setText("vlc")
            self.assertTrue(dlg.btn_ok.isEnabled())
            self.assertIn("Looking", dlg.picker.lbl.text())
            reader.return_value.programs = tuple(FOUND)
            dlg.picker._look()
        self.assertEqual((dlg.picker.text, dlg.picker.list.count()), ("vlc", 4))


if __name__ == "__main__":
    unittest.main()
