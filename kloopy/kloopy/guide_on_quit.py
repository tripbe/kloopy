"""What happens to the gesture guide, a program of its own, when Kloopy quits."""

from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QCheckBox, QWidget

from . import guide_start, platform_support
from .plain_text import QMessageBox

UI_KEY = "guide_on_quit"
ASK, KEEP, QUIT = "ask", "keep", "quit"
CHOICES = ((ASK, "Ask"), (KEEP, "Keeps running"), (QUIT, "Quits too"))


class GuideOnQuitMixin:
    """For the main window: `_settle_guide()` is the last question before quitting."""

    _session_ending = False
    _guide_settled = False  # Qt closes the window once more while it quits

    def _init_guide_on_quit(self) -> None:
        app = QApplication.instance()
        app.commitDataRequest.connect(self._on_session_end)

    def _on_session_end(self, _manager=None) -> None:
        self._session_ending = True
        # the user can still cancel the logout
        QTimer.singleShot(120_000, lambda: setattr(self, "_session_ending", False))

    @property
    def guide_on_quit(self) -> str:
        value = self.profile_store.load_ui_state().get(UI_KEY)
        return value if value in (KEEP, QUIT) else ASK

    def set_guide_on_quit(self, value: str) -> None:
        self.profile_store.update_ui_state(**{UI_KEY: value})

    def _settle_guide(self) -> bool:
        """False: the user wants to stay in Kloopy."""
        from .hud import quit_running_guide
        from .hud_settings_dialog import guide_running

        if self._guide_settled:
            return True
        choice = self.guide_on_quit
        if (choice != KEEP and platform_support.has_screen() and guide_running()
                and not (self._session_ending or platform_support.session_ending())):
            if choice == ASK:
                choice = self._ask_about_guide()
            if not choice:
                return False
            self._guide_settled = True
            if choice == QUIT:
                self.hide()  # the guide can take a moment
                if not quit_running_guide():
                    QMessageBox.information(
                        None, "Quit Kloopy",
                        "Kloopy's background program is still running. You can quit it from its own icon in the "
                        + ("menu bar." if platform_support.IS_MACOS else "system tray."))
        self._guide_settled = True
        return True

    def _visible_parent(self) -> "QWidget | None":
        return self if self.isVisible() else None  # quit from the tray icon: the window may be hidden

    def _ask_about_guide(self) -> str:
        """KEEP, QUIT, or "" to stay in Kloopy."""
        box = QMessageBox(self._visible_parent())
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Quit Kloopy")
        switching = guide_start.hud_apps.switching_wanted()
        if guide_start.hud_settings.load_settings().enabled:
            box.setText("The gesture guide is still running")
            box.setInformativeText("It shows your gestures on the screen" + (
                " and switches the layers for your programs" if switching else "") + ", also without Kloopy.")
        else:
            box.setText("The layers for programs are still running" if switching else "Kloopy is still running in the "
                        "background")
            box.setInformativeText("The trackball goes on switching to the layer of the program in front, also without "
                                   "Kloopy." if switching else "Nothing needs that at the moment.")
        keep = box.addButton("Keep it running", QMessageBox.ButtonRole.AcceptRole)
        stop = box.addButton("Quit it too", QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(keep)
        box.setEscapeButton(cancel)
        remember = QCheckBox("Remember my choice")
        box.setCheckBox(remember)
        box.exec()
        choice = {keep: KEEP, stop: QUIT}.get(box.clickedButton(), "")
        if choice and remember.isChecked():
            self.set_guide_on_quit(choice)
        return choice
