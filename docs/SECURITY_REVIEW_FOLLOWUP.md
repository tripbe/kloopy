# Kloopy Security Review — Follow-Up Verification

- **Date:** 2026-12-19
- **Reviewer:** Antigravity (Gemini 3.1 Pro)
- **Verified commits:** `4a1c7d3`, `e023fec`, `20900fe`, `d1b88d3`, `6fb2ac9`, `11d4d04`, `d70aa94`
- **Test suite:** `144/144` tests passing on `1d56e95` (including host-compiled `tests/test_firmware_guard.py`, `tests/test_supply_chain.py`, and `FollowUpReviewTests`).

## Verification Summary

All 7 findings from `docs/SECURITY_REVIEW.md` were properly addressed (#1, #3, #4, #5, #6, #7 verified clean; #2 verified with two small follow-up fixes below), plus one prebuilt-binary staleness note before release.

---

## Follow-Up Items to Fix

### 1. [BUG / REGRESSION] Crash when importing any macro-less layout with `confirm=True`

- **File:** `kloopy/kloopy/main_window.py` (lines 1894–1896)
- **Introduced by:** `e023fec` (Security #2)
- **Problem:**
  ```python
  macros = [m for m in profile.macros if m.steps]
  if macros:
      risky = [m.name or f"macro {i}" for i, m in enumerate(profile.macros) if m.steps and risky_steps(m.steps)]
  ```
  `Profile.macros` defaults to `None` (`Optional[List[MacroSlot]] = None`) for VIA `.layout.json` files and Kloopy profiles exported without macros. Importing any such file through the GUI or GitHub dialog (`confirm=True`) raises `TypeError: 'NoneType' object is not iterable`.
- **Fix:** Guard with `profile.macros or ()` on lines 1894 and 1896.
- **Test:** Add a regression test importing a profile with `macros=None` and `confirm=True` (mocking `QMessageBox.question`).

---

### 2. [LOW] `risky_steps()` misses `Alt+F2` and Right Ctrl / Right Alt in real VIA macros

- **File:** `kloopy/kloopy/macros.py` (lines 277–294)
- **Problem:**
  ```python
  gui = any(m in (0xE3, 0xE7) for m in held) or bool(v & 0x0800) or v in (0xE3, 0xE7)
  ctrl_alt = (v & 0x0500) == 0x0500 or ({0xE0, 0xE2} <= set(held))
  if gui or ctrl_alt or (v & 0x0400 and (v & 0xFF) == 0x3B):  # Meta…, Ctrl+Alt…, Alt+F2
      return True
  ```
  - `validate_step()` restricts VIA macro `tap`/`down`/`up` keycodes to 1 byte (`0x01..0xFF`), so `Alt+F2` is encoded as `down(0xE2)` (or `0xE6`) + `tap(0x3B)`, never `0x043B`. The `v & 0x0400` check therefore never matches real macro steps.
  - `{0xE0, 0xE2} <= set(held)` only checks Left Ctrl (`0xE0`) + Left Alt (`0xE2`), missing Right Ctrl (`0xE4`) and Right Alt (`0xE6`).
- **Fix:**
  ```python
  ctrl = any(m in (0xE0, 0xE4) for m in held)
  alt = any(m in (0xE2, 0xE6) for m in held)
  gui = any(m in (0xE3, 0xE7) for m in held) or bool(v & 0x0800) or v in (0xE3, 0xE7)
  ctrl_alt = (v & 0x0500) == 0x0500 or (ctrl and alt)
  alt_f2 = (alt and v == 0x3B) or (bool(v & 0x0400) and (v & 0xFF) == 0x3B)
  if gui or ctrl_alt or alt_f2:
      return True
  ```
- **Test:** Add unit tests in `tests/test_github_presets.py` for `steps_for_keycode(LALT(KC_F2))`, `steps_for_keycode(RALT(KC_F2))`, and `down(0xE4) + down(0xE6) + tap(KC_T)`.

---

### 3. [RELEASE HYGIENE] Rebuild `firmware/prebuilt/*.uf2` and update `SHA256SUMS`

- **Files:** `firmware/prebuilt/*.uf2`, `firmware/prebuilt/SHA256SUMS`, `firmware/prebuilt/README.md`
- **Problem:** The shipped `.uf2` files in `firmware/prebuilt/` were built at commit `5a16ddf`, prior to both `pk_bootguard` and Finding #1 (`4a1c7d3`). Users clicking **Flash Ready-Made Firmware** do not yet receive the bootloader guard fix.
- **Fix:** Rebuild the prebuilt `.uf2` images from `HEAD` (after any final firmware changes), regenerate `firmware/prebuilt/SHA256SUMS`, and update the origin commit/date in `firmware/prebuilt/README.md`.

---

## Status (2026-12-19)

| Item | Status |
|---|---|
| 1. Crash importing a macro-less layout | Fixed (`profile.macros or ()`); test `FollowUpReviewTests.test_import_without_macros_doesnt_crash` |
| 2. `risky_steps()` Alt+F2 / right modifiers | Fixed as suggested; test `FollowUpReviewTests.test_risky_alt_f2_and_right_modifiers` (LALT/RALT+F2, RCtrl+RAlt+T; Ctrl+C and Alt+F1 stay unflagged) |
| 3. Stale prebuilt UF2 | Fixed in `11d4d04`: rebuilt from a clean export of `9b77e77` (includes the guard and finding #1), SHA256SUMS and README updated |

## Final Sign-Off (2026-12-19)

- Re-verified `11d4d04` (prebuilt UF2 rebuild + `SHA256SUMS`) and `d70aa94` (`profile.macros or ()` guard + `risky_steps()` `Alt+F2` and right-modifier detection), plus checked `c1dc504` (Linux AppImage build pins `appimagetool` and runtime by SHA-256 and uses `--require-hashes`).
- Full test suite passes (`144` tests, `1` Windows-only test skipped on Linux). All security review findings and follow-up items are closed.
