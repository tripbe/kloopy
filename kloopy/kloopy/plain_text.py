"""Text from files (profile, layer, macro and action names, notes) shown as it is.

Qt guesses whether a label, tooltip or message box holds HTML. A name like "<b>x</b>" would then be
formatted instead of shown, could hide a warning next to it, and "<img src=…>" would open a file."""

from __future__ import annotations

import html

from PyQt6 import QtWidgets


def plain(text: object) -> str:
    """`text` for a place that guesses: tooltips, message boxes and input dialogs."""
    s = str(text)
    if "<" not in s and "&" not in s:
        return s  # nothing Qt could take for HTML
    return f'<p style="white-space:pre-wrap; margin:0">{html.escape(s)}</p>'


class QMessageBox(QtWidgets.QMessageBox):
    """Qt's message boxes, with their text always shown as it is."""

    @staticmethod
    def question(parent, title, text, *args, **kwargs):
        return QtWidgets.QMessageBox.question(parent, title, plain(text), *args, **kwargs)

    @staticmethod
    def information(parent, title, text, *args, **kwargs):
        return QtWidgets.QMessageBox.information(parent, title, plain(text), *args, **kwargs)

    @staticmethod
    def warning(parent, title, text, *args, **kwargs):
        return QtWidgets.QMessageBox.warning(parent, title, plain(text), *args, **kwargs)

    @staticmethod
    def critical(parent, title, text, *args, **kwargs):
        return QtWidgets.QMessageBox.critical(parent, title, plain(text), *args, **kwargs)
