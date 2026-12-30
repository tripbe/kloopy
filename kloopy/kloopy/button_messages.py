"""The user's own texts that the gesture guide shows when a button is pressed ("Copy", "Screenshot").

Kept on this computer only, per trackball, layer and button; the firmware just says which button it was
(custom_channel.EVT_BUTTON). A button with several actions (Tap / Hold) can have a text for each. No window
imports: the guide uses this too.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional, Tuple

from .custom_channel import BUTTON_PRESS, BUTTON_TAP_HOLD
from .macros import MacroNames

BUTTON_MESSAGES_FILE = "button_messages.json"
MAX_CHARS = 40
_WHATS = 8  # room for more kinds of actions than there are

Key = Tuple[int, int]  # matrix column, BUTTON_*


def clean(text: str) -> str:
    """As it is shown: one line, not too long."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())[:MAX_CHARS].strip()


def load(model_id: str, serial: Optional[str], base: Optional[Path] = None) -> Dict[int, Dict[Key, str]]:
    """layer → (button, which action) → text. {} when there are none or the file can't be read."""
    out: Dict[int, Dict[Key, str]] = {}
    for layer, texts in MacroNames(base, BUTTON_MESSAGES_FILE).get_per_layer(model_id, serial).items():
        found = {divmod(n, _WHATS): clean(t) for n, t in texts.items() if n % _WHATS <= BUTTON_TAP_HOLD}
        found = {key: text for key, text in found.items() if text}
        if found:
            out[layer] = found
    return out


def save(messages: Dict[int, Dict[Key, str]], model_id: str, serial: Optional[str], base: Optional[Path] = None) -> None:
    """Replace this trackball's texts."""
    store = MacroNames(base, BUTTON_MESSAGES_FILE)
    owner = serial or model_id
    for layer in sorted(set(store.get_per_layer(model_id, serial)) | set(messages)):
        texts = {button * _WHATS + what: clean(text) for (button, what), text in messages.get(layer, {}).items()}
        store.set("", texts, f"{owner}:{layer}")


def set_text(text: str, layer: int, button: int, what: int, model_id: str, serial: Optional[str],
             base: Optional[Path] = None) -> None:
    """One button's text; "" for no message."""
    messages = load(model_id, serial, base)
    messages.setdefault(layer, {})[(button, what)] = text
    save(messages, model_id, serial, base)


def swapped(messages: Dict[int, Dict[Key, str]], a: int, b: int) -> Dict[int, Dict[Key, str]]:
    """After two layers were exchanged: their buttons' texts go along."""
    moves = {a: b, b: a}
    return {moves.get(layer, layer): texts for layer, texts in messages.items()}


def text_for(messages: Dict[int, Dict[Key, str]], layer: int, button: int, what: int = BUTTON_PRESS) -> str:
    """What to show for an EVT_BUTTON, "" for nothing."""
    return messages.get(layer, {}).get((button, what), "")
