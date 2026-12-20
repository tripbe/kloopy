/* Task switcher (Alt+Tab with the modifier held briefly after release).
 *
 * Copied from plodah/qmk_modules (task_switch), GPL-2.0 — see task_switch.h for changes.
 *
 * License: plodah's terms, GPL-2.0 as shipped there (no "or later" notice; confirmation
 * of GPL-2.0-or-later pending, see THIRD_PARTY_NOTICES.md). Kloopy's own changes:
 * GPL-2.0-or-later.
 */
#include "task_switch.h"

static bool     ts_mod_registered = false;
static uint16_t ts_timer          = 0;
static uint8_t  ts_mod            = MOD_LALT;
static uint8_t  ts_rev_mod        = TASKSWITCH_REVERSE_MOD;
static uint16_t ts_tap            = KC_TAB;
static uint16_t ts_delay          = 1000;
static bool     ts_key_held       = false;

void taskswitch_configure(uint8_t mods, uint16_t tap, uint16_t delay_ms) {
    if (ts_mod_registered) {
        unregister_mods(ts_mod);
        ts_mod_registered = false;
    }
    ts_mod   = mods ? mods : MOD_LALT;
    ts_tap   = (tap & 0xFF) ? (tap & 0xFF) : KC_TAB;
    ts_delay = delay_ms;
}

static void taskswitch_reset(void) {
    ts_mod_registered = false;
    unregister_mods(ts_mod);
}

void taskswitch_housekeeping(void) {
    /* never drop the modifier while a task-switch key is still held */
    if (ts_mod_registered && !ts_key_held && timer_elapsed(ts_timer) > ts_delay) {
        taskswitch_reset();
    }
}

void taskswitch_press(bool reverse) {
    ts_key_held = true;
    if (!(get_mods() & ts_mod)) {
        ts_mod_registered = true;
        register_mods(ts_mod);
    }
    uint16_t sendkc  = ts_tap;
    if (reverse) {
        /* add the reverse modifier (minus the one already held) to the tap */
        sendkc = (((ts_rev_mod ^ ts_mod) & ts_rev_mod) << 8) | ts_tap;
    }
    tap_code16(sendkc);
}

void taskswitch_release(void) {
    ts_key_held = false;
    if (ts_mod_registered) {
        ts_timer = timer_read();
    }
}
