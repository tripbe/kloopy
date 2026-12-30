"""Which trackball a backup is from, without its serial number in the file: a keyed hash whose key stays in the settings
folder, and the name the user gave the trackball. Both are only in backups, never in saved or exported profiles."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path
from typing import Dict, Optional

from .platform_support import make_private

FIELD = "trackball"  # in the backup file
_KEY_FILE = "backup_key"


def _key(base: Path) -> bytes:
    path = base / _KEY_FILE
    try:
        key = bytes.fromhex(path.read_text(encoding="ascii").strip())
        if len(key) == 32:
            return key
    except (OSError, ValueError):
        pass
    key = secrets.token_bytes(32)
    make_private(base)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(key.hex() + "\n")
    return key


def origin(serial: Optional[str], base: Path) -> Dict[str, str]:
    """For the backup file; {} when the trackball reports no serial number or the key can't be kept."""
    from . import trackball_names  # which imports profiles.py, and that this module

    if not serial:
        return {}
    try:
        mark = hmac.new(_key(base), serial.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    except OSError:
        return {}
    name = trackball_names.get(serial, base)
    return {"id": mark, **({"name": name} if name else {})}
