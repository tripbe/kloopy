/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Scroll wheel for Ploopy boards with an optical encoder (Classic, Thumb, Mouse).
 * ploopyco.c sends one wheel unit per detent; with hi-res scrolling on, the host reads
 * that as 1/multiplier of a notch, so the wheel would barely move. Include this from
 * the keymap.c of such a board: it sends a whole notch per detent instead.
 */
#pragma once

#include QMK_KEYBOARD_H

#include "pk_taphold.h"

#ifdef POINTING_DEVICE_HIRES_SCROLL_ENABLE
#    define PK_WHEEL_NOTCH POINTING_DEVICE_HIRES_SCROLL_MULTIPLIER
#else
#    define PK_WHEEL_NOTCH 1
#endif

bool encoder_update_user(uint8_t index, bool clockwise) {
    (void)index;
    pk_taphold_used(); /* wheel turned while a tap/hold slot is held */
    report_mouse_t r = pointing_device_get_report();
    r.v              = clockwise ? PK_WHEEL_NOTCH : -PK_WHEEL_NOTCH;
    pointing_device_set_report(r);
    pointing_device_send();
    return false; /* handled: skip ploopyco.c's one-unit tap */
}
