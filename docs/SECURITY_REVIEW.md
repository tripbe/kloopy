# Kloopy Security Review — Handover for Remediation

- **Date:** 2026-12-19
- **Reviewer:** Antigravity (Gemini 3.1 Pro)
- **Scope:** Custom QMK firmware (`firmware/`), Python/Qt6 configurator (`kloopy/`), packaging (`packaging/`), udev (`udev/`), and GitHub Actions workflows (`.github/`).
- **Reviewed at:** `HEAD` (`3405a83`) + uncommitted `pk_bootguard` / `ploopy_kde.c` changes in the working tree.

---

## Controls Already Done Well (Preserve These)

- `udev/70-ploopy.rules`: Uses `TAG+="uaccess"` rather than `MODE="0666"`.
- `kloopy/kloopy/github_files.py`: Disables HTTP redirects (`_NoRedirect`), enforces HTTPS + strict host allowlist (`raw.githubusercontent.com`, `github.com`), and caps download & listing sizes (`MAX_FILE_BYTES`, `MAX_LISTING_BYTES`).
- `kloopy/kloopy/firmware_builder.py`: Strictly allowlists and clamps build options before generating `build_opts.h` / `build_opts.mk`.
- `.github/workflows/build-recipe.yml`: Passes `inputs.recipe` via `env:` instead of direct `${{ ... }}` shell interpolation, and validates `model_id` / `kind` in `cloud_build.py prepare`.
- `kloopy/kloopy/macro_presets.py`: `remove_user_presets()` validates `path.resolve().parent == folder`.

---

## Findings

### [HIGH] 1. Complete Bypass of On-Device Bootloader Guard (`pk_bootguard`)

- **Files:**
  - `firmware/common/pk_bootguard.c` (lines 33–127)
  - `firmware/common/pk_taphold.c` (lines 86–92, 314–334)
  - `firmware/common/ploopy_kde.c` (lines 847–862)
- **Threat Model Violated:** `pk_bootguard.h` is designed to stop an arbitrary local process with raw HID access from rebooting the trackball into the RP2040 UF2 bootloader without a deliberate 2-second button hold on the device.
- **Root Cause (three interacting bugs):**
  1. `th_action()` (`pk_taphold.c:86–91`) invokes Kloopy keycodes by calling `process_record_user(kc, &rec)` with a synthetic `keyrecord_t` whose matrix coordinates default to `row=0, col=0` (`bit 0`). `process_record_user()` passes that synthetic event straight into `pk_bootguard_process()`.
  2. `pk_taphold_set()` (`pk_taphold.c:328`) allows `term_div10 = 1` (10 ms tapping term).
  3. `pk_bootguard_housekeeping()` (`pk_bootguard.c:104–127`) enforces `PK_BOOT_WINDOW_MS` only while in `PK_BOOT_ARMED`, **never while in `PK_BOOT_HOLDING`**. Likewise, `pk_bootguard_motion()` only resets `hold_timer` and never exits `PK_BOOT_HOLDING`.
- **Exploit Path (all multi-button models: A+, Adept, Classic, Thumb, Mouse):**
  1. A malicious local process configures Tap/Hold slot 0 (`VAL_TAPHOLD`) with `hold = PKC_DRAG_SCROLL`, `term_div10 = 1` (10 ms), and maps any button with `col >= 1` (e.g., Right Click) to `PKC_TH_0` via VIA.
  2. When the user performs an ordinary ~60–100 ms click on that button, the process detects the press via `id_switch_matrix_state` (`VIA_INSECURE` is enabled by default) and immediately sends `SAVE_OP_BOOTLOADER` (`boot_state = PK_BOOT_ARMED`).
  3. 10 ms later—while the normal click is still held—`pk_taphold_housekeeping()` calls `th_hold_start()` → `process_record_user(PKC_DRAG_SCROLL, &rec)` with synthetic `row=0, col=0`. `pk_bootguard_process()` treats this as a physical button press, enters `PK_BOOT_HOLDING`, and sets `swallowed |= (1UL << 0)`.
  4. The attacker immediately restores `col >= 1` in VIA to `MS_BTN2` (or `KC_NO`) before the user releases. QMK's `get_event_keycode()` re-reads the dynamic keymap on release, so `pk_taphold_process()` never receives the release for `PKC_TH_0`, and `pk_bootguard_process()` checks `swallowed & (1UL << col)` (false).
  5. `swallowed` stays non-zero and `boot_state` stays stuck in `PK_BOOT_HOLDING` indefinitely. The next time the user stops moving the trackball for 2 seconds, `reset_keyboard()` executes and enters the UF2 bootloader.
- **Recommended Fix:**
  1. **Never feed synthetic events to `pk_bootguard_process()`:** Either check `!pk_taphold_is_dispatching()` before calling `pk_bootguard_process()`, or—better—have `pk_bootguard` ignore synthetic records and/or verify physical matrix state via `matrix_is_on(row, col)` during `PK_BOOT_HOLDING` housekeeping.
  2. **Enforce an overall deadline on `PK_BOOT_HOLDING`:** In `pk_bootguard_housekeeping()`, expire back to `PK_BOOT_TIMED_OUT` (and clear `swallowed` safely or wait for release) if `timer_elapsed32(window_timer) >= PK_BOOT_WINDOW_MS + PK_BOOT_HOLD_MS`.
  3. **Cancel hold on excessive ball motion:** In `pk_bootguard_motion()`, if `hold_move > PK_BOOT_MOVE_COUNTS`, transition back to `PK_BOOT_ARMED` (requiring a fresh press) rather than infinitely resetting `hold_timer` in `PK_BOOT_HOLDING`.
  4. **Abort `bootguard` on config tampering:** Reset `boot_state = PK_BOOT_IDLE` if VIA dynamic keymap or `VAL_TAPHOLD` is modified while `window_open()`.
  5. *(Adjacent bug in `pk_taphold.c:321–323`):* `pk_taphold_set()` releases `held_kc` when `state == TH_HOLDING`, but not when `state == TH_MOVE_HELD`, which can leave a held key stuck if updated mid-hold. Release `s->hold` for `TH_MOVE_HELD` too.
- **Verification:** Add firmware/host tests confirming: (a) synthetic `th_action` dispatch cannot transition `PK_BOOT_ARMED` → `PK_BOOT_HOLDING`; (b) `PK_BOOT_HOLDING` times out if physical button is no longer held or overall window expires; (c) movement cancels `PK_BOOT_HOLDING`.

---

### [MEDIUM] 2. GitHub Preset/Profile Preview Truncates & Obscures BadUSB Macro Payloads

- **Files:**
  - `kloopy/kloopy/preset_preview.py` (lines 144, 205, 218–220)
  - `kloopy/kloopy/macros.py` (lines 244–261)
  - `kloopy/kloopy/main_window.py` (lines 1885–1898)
- **Issue:** A Ploopy trackball enumerates as a USB HID keyboard, so importing an untrusted GitHub preset/profile with malicious macros is a BadUSB keystroke-injection vector (e.g., `Win+R` / `Ctrl+Alt+T` → shell command). Users rely on the preview dialog to inspect files before importing, but:
  1. `preset_preview.py:144` and `205` call `summarize(steps, 90)`, **truncating every macro at 90 characters** (`…`). Padding the first 90 chars with benign waits/keys completely hides a payload appended after char 90.
  2. `macros.py:248–259` (`summarize()`) only attaches held modifiers (`held`) to `tap` steps, **not `text` steps**. A sequence like `down(LGUI)`, `text("r")`, `up(LGUI)` displays as `Type “r”`, hiding that `Meta/Win` was held.
  3. `preset_preview.py:218–220` summarizes `profile.custom_config` as a single generic sentence (`"Includes custom firmware settings (wheels, DPI, gestures, LEDs)"`) without showing any keycodes inside gestures, drag-action keys, custom wheel keys, or tap/hold slots.
  4. `main_window.py:1885–1898` confirmation dialog shows only the first 5 layers (`active_layers[:5]`) and omits macros and `custom_fw` keycodes.
- **Recommended Fix:**
  1. In `preset_preview.py`, display **all** macro steps without truncation (e.g., `limit=10_000` or a full step-by-step listing).
  2. In `macros.py:summarize()`, include active `held` modifiers when describing `text` steps (e.g. `Meta+Type “r”`) and show any unclosed/unpaired `down`/`up` modifier steps explicitly so nothing is silently swallowed.
  3. In `preset_preview.py`, list non-empty keycodes from `profile.custom_config` (gestures, drag actions, custom wheel CW/CCW, tap/hold slots).
  4. Surface a clear warning in `Preview.warnings` whenever a remote file contains `text` macro steps or launcher-style shortcuts (`Meta`/`Gui`, `Alt+F2`, `Ctrl+Alt+T`, etc.), and mention macro count / `custom_fw` in `main_window.py`'s confirmation prompt.
- **Verification:** Add unit tests in `tests/test_github_presets.py` verifying that a >200-char macro with a trailing payload and a `down(LGUI) + text("r") + up(LGUI)` macro are both fully visible in `preview().html`.

---

### [MEDIUM] 3. Mutable Container Image & Unpinned CI Supply Chain

- **Files:**
  - `kloopy/kloopy/firmware_manager.py` (lines 41, 404–413)
  - `.github/workflows/build-recipe.yml` (lines 26–48)
  - `.github/workflows/ci.yml` (lines 23–62)
  - `.github/workflows/macos-app.yml` (lines 23–29)
  - `.github/workflows/windows-app.yml` (lines 22–35)
  - `kloopy/requirements.txt`
- **Issue:**
  - Both local container builds (`firmware_manager.py:41`) and CI (`build-recipe.yml:26`, `ci.yml:41`) use the mutable tag `ghcr.io/qmk/qmk_cli:latest`. Local container builds also mount the entire host repository read-write (`-v {REPO_DIR}:/kloopy`).
  - GitHub Actions (`actions/checkout@v4`, `setup-python@v5`, `cache@v4`, `upload-artifact@v4`) use mutable major tags instead of full 40-char commit SHAs.
  - Packaging workflows install `PyQt6`, `hidapi`, `pyinstaller`, and `choco install innosetup` without pinned versions or SHA-256 hashes.
- **Recommended Fix:**
  1. Pin `ghcr.io/qmk/qmk_cli@sha256:<digest>` in `firmware_manager.py`, `ci.yml`, and `build-recipe.yml`.
  2. Pin all GitHub Actions in `.github/workflows/*.yml` to full commit SHAs (with `# v4` comments for readability).
  3. Pin packaging/CI Python dependencies in a lockfile (ideally with `--require-hashes`).
  4. Where practical in local container builds, limit write mounts (e.g., mount repo `:ro` and only mount the output/build_opts dir `:rw`, or document the trust boundary clearly).

---

### [MEDIUM] 4. Built & Cloud-Downloaded `.uf2` Files Skip `inspect_uf2()` Validation

- **Files:**
  - `kloopy/kloopy/cloud_build.py` (lines 62–98)
  - `kloopy/kloopy/build_dialog.py` (lines 604–624)
  - `kloopy/kloopy/firmware_manager.py` (lines 341–360)
- **Issue:**
  - `build_dialog.py:flash_file()` validates UF2 magic headers and RP2040 family ID via `fb.inspect_uf2()`, but `_on_build_finished()` (used by local, container, and GitHub Actions cloud builds) never calls `fb.inspect_uf2(uf2)` before copying to `RPI-RP2`.
  - `cloud_build.py:92–96` copies `files[0]` from the downloaded artifact without checking `not files[0].is_symlink()` or calling `fb.inspect_uf2(files[0])`.
  - `cloud_build.py` accepts `--repo` (or `KLOOPY_GITHUB_REPO` from `firmware_manager.py:346`) and `--ref` without validating their format (e.g. rejecting leading `-` or invalid `owner/repo` syntax before invoking `gh`).
- **Recommended Fix:**
  1. Call `fb.inspect_uf2()` and verify `not files[0].is_symlink()` in `cloud_build.py` before writing `out`, and also call `fb.inspect_uf2(uf2)` in `build_dialog.py:_on_build_finished()` before `_begin_flash()`.
  2. Validate `repo` against `^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$` (rejecting `.`/`..`) and reject `ref` starting with `-` in `cloud_build.py` and `firmware_manager.github_repo()`.

---

### [LOW] 5. Unescaped HTML Injection in Qt Rich-Text Widgets

- **Files:**
  - `kloopy/kloopy/github_dialog.py` (line 219)
  - `kloopy/kloopy/build_dialog.py` (line 230)
- **Issue:**
  - `github_dialog.py:219`: `self.preview_view.setHtml(f"<p><b>{name}</b> can't be used:</p><p>{exc}</p>")` interpolates untrusted remote filenames and parser exception text (which echoes attacker-controlled JSON values like `Unknown macro step kind: {kind!r}`) directly into `QTextBrowser.setHtml()` without `html.escape()`.
  - `build_dialog.py:230`: `il.addWidget(QLabel(f"<b>Currently flashed:</b> {cur}"))` embeds `entry.recipe.name` / `r.name` (from imported recipe JSON) without `html.escape()`.
- **Impact:** Qt Rich Text does not execute JavaScript and `setOpenExternalLinks(False)` is set, so impact is UI spoofing / broken layout / local resource image tags.
- **Recommended Fix:** Escape `name`, `exc`, and `cur` with `html.escape(...)`.

---

### [LOW] 6. Loose Source Validation & Unquoted URL Parts in `github_files.py`

- **Files:**
  - `kloopy/kloopy/github_files.py` (lines 32–35, 57–59, 71–80)
- **Issue:**
  - `_SOURCE_RE` allows `repo = ".."` or `"."`, which normalizes to a different GitHub API path (`https://api.github.com/repos/owner/../contents/`).
  - `ref` matches `[^:\s]+`, allowing `..`, `?`, `#`, and arbitrary URL characters.
  - `Source.web_url` interpolates `self.ref` and `self.path` unquoted before passing to `QDesktopServices.openUrl()`.
- **Recommended Fix:**
  - Reject `repo in (".", "..")` and restrict `ref` (e.g., forbid `..`, `?`, `#`, control chars, leading `-`).
  - URL-encode `self.ref` and `self.path` with `urllib.parse.quote()` in `Source.web_url`.

---

### [LOW / HARDENING] 7. Shell Scripts & Distribution Hygiene

- **`kloopy/kloopy/firmware_manager.py:411`:** `model.model_id` is interpolated into `bash -c` without `shlex.quote()`. Safe today because `model_id` comes from `targets.json`, but pass arguments positionally (`bash -c '... "$@"' _ ...`) or quote with `shlex.quote()` for defense-in-depth.
- **`kloopy/flash-firmware.sh:85`:** `$(awk '$2 ~ /\/RPI-RP2$/ {print $2}' /proc/mounts 2>/dev/null)` is unquoted and doesn't decode `\040` spaces; also consider invoking `inspect_uf2` (or basic magic check) before copying `TARGET_UF2`.
- **`kloopy/install-desktop.sh:18`:** `Exec=$SCRIPT_DIR/bin/kloopy` is unquoted in the `.desktop` file (breaks if install path contains spaces). Quote as `Exec="$SCRIPT_DIR/bin/kloopy"`.
- **`firmware/prebuilt/*.uf2` & Release Installers:** Consider publishing a `SHA256SUMS` manifest (and verifying prebuilt UF2 hashes in `firmware_builder.py`) so users can verify integrity of prebuilt binaries and unsigned Windows/macOS installers.

---

## Suggested Remediation Order

1. **Finding #1 (`pk_bootguard` bypass + `pk_taphold` `TH_MOVE_HELD` cleanup)** — highest impact, directly affects firmware security boundary currently under active edit.
2. **Finding #2 (macro & `custom_fw` preview visibility)** — closes the BadUSB social-engineering gap in GitHub imports.
3. **Findings #5 & #6 (`html.escape` + `parse_source` tightening)** — quick, low-risk fixes with unit tests.
4. **Finding #4 (`inspect_uf2` on cloud/built UF2s + `cloud_build` input checks)** — closes validation gap on flashing path.
5. **Findings #3 & #7 (digest/SHA pinning & shell hardening)** — CI and packaging hardening.

---

## Remediation Status (2026-12-19)

| # | Finding | Status | Commit | Regression tests |
|---|---|---|---|---|
| 1 | Bootloader guard bypass via tap/hold | Fixed: slot events ignored, physical-matrix check while holding, overall deadline, movement → re-press, VIA writes cancel the window, slot term ≥ 50 ms, movement-mode release on slot change | `4a1c7d3` | `tests/test_firmware_guard.py` (host-compiled `tests/firmware/test_guard.c`) |
| 2 | Preview hides macro payloads | Fixed: full macro steps, held modifiers on text, modifiers left held named, risky-macro warning, custom-settings actions listed, import prompt lists all layers + macros + settings | `e023fec` | `tests/test_github_presets.py` (PreviewShowsEverythingTests, ImportConfirmationTests) |
| 5 | Unescaped rich text | Fixed: `html.escape` in the GitHub window and Build & Flash | `20900fe` | `tests/test_github_presets.py` (GitHubDialogTests) |
| 6 | Loose GitHub source parsing | Fixed: repo `.`/`..` rejected, strict ref charset, no `?#%` in path, quoted `web_url` | `20900fe` | `tests/test_github_presets.py` (SourceTests) |
| 4 | Built / downloaded UF2 not inspected | Fixed: `inspect_uf2` on every build, cloud download checked (plain file, inside the download folder), repo/ref validated, invalid `KLOOPY_GITHUB_REPO` ignored | `d1b88d3` | `tests/test_configurator.py` (FirmwareFileChecksTests) |
| 3 | Mutable image / unpinned CI | Fixed: actions pinned to commit SHAs, `qmk_cli` by digest, hashed lock files per system (`packaging/requirements/`), Inno Setup version pinned, container mounts the checkout read-only | "Security #3, #7" (`6fb2ac9`) | `tests/test_supply_chain.py`, container test in `tests/test_configurator.py` |
| 7 | Shell / distribution hygiene | Fixed: container args positional, flash script decodes `\040` and checks UF2 magic, quoted `Exec`, `firmware/prebuilt/SHA256SUMS` verified before flashing | "Security #3, #7" (`6fb2ac9`) | `tests/test_supply_chain.py` |

Not changed: the "Live Matrix Test" build option (`VIA_INSECURE`) stays on by default; the
guard no longer relies on it being off. Switch it off in Build & Flash if button state
shouldn't be readable by other programs.

Follow-up verification and final sign-off are recorded in [SECURITY_REVIEW_FOLLOWUP.md](SECURITY_REVIEW_FOLLOWUP.md) (all 7 findings and all 3 follow-up items verified closed at `1d56e95`).
