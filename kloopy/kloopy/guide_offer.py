"""The question before the gesture guide's first start, as a line in the main window: MainWindow's part.

Yes and No are stored in hud.json, so it is asked once. ✕ stores nothing: it comes back the next time.
"""

from __future__ import annotations

import logging
from typing import Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import guide_start, platform_support
from .basic_ui import WrappedLabel

PICTURE = 84


class GuideOffer(QFrame):
    answered = pyqtSignal(bool)
    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("guideOffer")
        self.setStyleSheet("#guideOffer { border: 1px solid palette(highlight); border-radius: 6px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 6, 6)
        self.picture = QLabel()
        self.picture.setAccessibleName("The gestures around the pointer")
        row.addWidget(self.picture)
        texts = QVBoxLayout()
        title = WrappedLabel("Show your gestures on the screen?")
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        text = WrappedLabel("While you hold the gesture button, a ring around the pointer shows where each action is. "
                            "You can change this at any time in the settings, under “Gesture guide”.")
        texts.addStretch(1)
        texts.addWidget(title)
        texts.addWidget(text)
        texts.addStretch(1)
        row.addLayout(texts, stretch=1)
        self.btn_yes, self.btn_no, self.btn_close = QPushButton("Yes"), QPushButton("No"), QPushButton("✕")
        self.btn_yes.clicked.connect(lambda: self.answered.emit(True))
        self.btn_no.clicked.connect(lambda: self.answered.emit(False))
        self.btn_close.setAccessibleName("Ask me next time")
        self.btn_close.setToolTip("Ask me next time")
        self.btn_close.setFixedWidth(32)
        self.btn_close.clicked.connect(self.closed.emit)
        for b in (self.btn_yes, self.btn_no, self.btn_close):
            row.addWidget(b)
        self.hide()

    def offer(self) -> None:
        if self.picture.pixmap().isNull():
            from .hud_preview import GuidePreview
            from .hud_settings import HudSettings

            preview = GuidePreview()
            preview.show_look(HudSettings())
            ratio = self.devicePixelRatioF()
            pm = QPixmap(preview.size() * ratio)
            pm.setDevicePixelRatio(ratio)
            pm.fill(Qt.GlobalColor.transparent)
            preview.render(pm, flags=QWidget.RenderFlag.DrawChildren)
            pm = pm.scaledToHeight(round(PICTURE * ratio), Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(ratio)
            self.picture.setPixmap(pm)
            preview.deleteLater()
        self.show()


class GuideOfferMixin:
    """For the main window."""

    _guide_start_tried = False
    _guide_offer_closed = False

    def _build_guide_offer(self) -> GuideOffer:
        self.guide_offer = GuideOffer()
        self.guide_offer.answered.connect(self._answer_guide)
        self.guide_offer.closed.connect(self._close_guide_offer)
        return self.guide_offer

    def _maybe_start_guide(self) -> None:
        """A trackball with gesture events is connected: start the background process if something needs it, once per
        Kloopy session (it keeps running after Kloopy closes), and ask about the guide if nobody has answered yet."""
        if self._guide_start_tried:
            return
        self._guide_start_tried = True
        from .hud_settings_dialog import guide_running

        try:
            if not platform_support.has_screen():
                return
            ask = guide_start.question_open(self.profile_store.load_ui_state())
            if not guide_running():
                if ask:
                    self._start_for_programs()
                elif guide_start.settle():
                    self._report("Started the gesture guide (View → Gesture guide… to change or switch it off)."
                                 if guide_start.guide_chosen() else
                                 "Started switching the layers for your programs.", 10000)
            elif not guide_start.hud_settings.settings_path().exists():
                ask = False  # started by hand: that is an answer too
            if ask and not self._guide_offer_closed:
                self.guide_offer.offer()
        except Exception as exc:  # never let the guide stop Kloopy from starting
            self._log(f"Could not start the gesture guide: {exc}", logging.WARNING)

    def _start_for_programs(self) -> None:
        """The process for the layers for programs, while the question about the guide is still open."""
        if guide_start.switching_wanted():
            self._no_ring_unasked()
            guide_start.settle()

    def _no_ring_unasked(self) -> None:
        """Before the process starts for the programs, now or at login."""
        if guide_start.prepare():
            self.profile_store.update_ui_state(**{guide_start.QUESTION_KEY: True})

    def set_login_start(self, on: bool) -> bool:
        """The one login entry, for the guide and the layers for programs."""
        try:
            if on:
                self._no_ring_unasked()
            platform_support.set_autostart(on)
        except (OSError, ValueError) as exc:
            self._warn("Start at Login", str(exc))
            return False
        return True

    def _answer_guide(self, on: bool) -> None:
        self.guide_offer.hide()
        if self._set_guide(on):
            self._report("The gesture guide is on: hold the gesture button to see it." if on else
                         "The gesture guide stays off. You can switch it on in the settings.", 10000)

    def _close_guide_offer(self) -> None:
        self._guide_offer_closed = True
        self.guide_offer.hide()

    def _set_guide(self, on: bool) -> bool:
        """The gesture guide's own on/off setting; a running guide follows it."""
        try:
            guide_start.choose_guide(on)
            self.profile_store.update_ui_state(**{guide_start.QUESTION_KEY: False})
            self.guide_offer.hide()
            guide_start.settle()
        except (OSError, ValueError) as exc:
            self._warn("Gesture Guide", f"This didn't work: {exc}")
            return False
        finally:
            self._show_guide_choice()
        return True

    def _show_guide_choice(self) -> None:
        """After a change here or in the guide's settings: the check box, and the question if it is answered now."""
        self.custom_fw_panel.chk_guide.setChecked(guide_start.guide_chosen())
        if not self.guide_offer.isHidden() and not guide_start.question_open(self.profile_store.load_ui_state()):
            self.guide_offer.hide()


__all__ = ["GuideOffer", "GuideOfferMixin"]
