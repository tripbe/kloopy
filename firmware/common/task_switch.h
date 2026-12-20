/* Task switcher (Alt+Tab with the modifier held briefly after release).
 *
 * Copied from plodah/qmk_modules (task_switch), GPL-2.0, https://github.com/plodah/qmk_modules
 * Changes: plain source instead of a community module (our PKC_TASK_* keycodes call
 * taskswitch_press/release), state made static with prefixed names, housekeeping
 * entry point renamed, settings loaded from the persisted config, and the modifier
 * is not dropped while a task-switch key is still held.
 *
 * License: plodah's terms, GPL-2.0 as shipped there (no "or later" notice; confirmation
 * of GPL-2.0-or-later pending, see THIRD_PARTY_NOTICES.md). Kloopy's own changes:
 * GPL-2.0-or-later.
 */
#pragma once

#include QMK_KEYBOARD_H

#ifndef TASKSWITCH_REVERSE_MOD
#    define TASKSWITCH_REVERSE_MOD MOD_LSFT
#endif

void taskswitch_press(bool reverse);
void taskswitch_release(void);
void taskswitch_housekeeping(void);

/* mods: QMK MOD_* bitmask (e.g. MOD_LALT); tap: basic keycode (e.g. KC_TAB); delay in ms */
void taskswitch_configure(uint8_t mods, uint16_t tap, uint16_t delay_ms);
