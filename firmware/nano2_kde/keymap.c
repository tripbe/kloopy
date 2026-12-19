/* Copyright 2021 Colin Lam (Ploopy Corporation)
 * Copyright 2026 Ploopy KDE Configurator Custom Firmware
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Ploopy Nano 2 device layer on top of firmware/common/ploopy_kde.c.
 * The Nano 2 has a single (optional) button and no wheels or LEDs, so everything
 * device-independent comes from the shared core.
 */
#include QMK_KEYBOARD_H

#include "ploopy_kde.h"

/* The single button, chosen by the recipe (build option "Button"):
 *   default:                   hold = drag scroll, double-tap = lock drag scroll on
 *   PK_OPT_NANO_CLICK_GESTURE: release without moving = left click, flick the ball while
 *                              held = mouse gesture (drag scroll then via wiggle)
 * Holding it while plugging in enters the bootloader (bootmagic). */
#ifndef PK_OPT_NANO_CLICK_GESTURE
#    define PK_OPT_NANO_CLICK_GESTURE 0
#endif
#if PK_OPT_NANO_CLICK_GESTURE
#    define PK_NANO_BUTTON PKC_CLICK_GESTURE
#else
#    define PK_NANO_BUTTON PKC_DRAG_SCROLL_TD
#endif
#if PK_OPT_LAYER_GESTURES
/* Experimental gestures per layer (config.h): the real button, then one cell per gesture
 * direction, E SE S SW W NW N NE. Layer 0 starts with the usual default gestures; the other
 * layers are transparent, so they fall through to layer 0 until set. */
#    define PK_LAYER_0 \
        { { PK_NANO_BUTTON, LCG(KC_RGHT), C(KC_V), C(KC_C), C(KC_X), LCG(KC_LEFT), C(KC_Z), KC_MPLY, LCS(KC_Z) } }
#    define PK_LAYER_N \
        { { _______, _______, _______, _______, _______, _______, _______, _______, _______ } }
#else
#    define PK_LAYER_0 LAYOUT(PK_NANO_BUTTON)
#    define PK_LAYER_N LAYOUT(_______)
#endif
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = PK_LAYER_0,
    /* further layers exist only up to the build-time layer count (Build & Flash dialog) */
#if PK_OPT_LAYER_COUNT > 1
    [1] = PK_LAYER_N,
#endif
#if PK_OPT_LAYER_COUNT > 2
    [2] = PK_LAYER_N,
#endif
#if PK_OPT_LAYER_COUNT > 3
    [3] = PK_LAYER_N,
#endif
#if PK_OPT_LAYER_COUNT > 4
    [4] = PK_LAYER_N,
#endif
#if PK_OPT_LAYER_COUNT > 5
    [5] = PK_LAYER_N,
#endif
#if PK_OPT_LAYER_COUNT > 6
    [6] = PK_LAYER_N,
#endif
#if PK_OPT_LAYER_COUNT > 7
    [7] = PK_LAYER_N,
#endif
};

void pk_device_set_defaults(pk_config_t *cfg) {
    /* No wheels or LEDs; a button may not be fitted, so wiggling the ball
     * left-right toggles drag scroll out of the box. */
    cfg->ds2_flags |= DS2_FLAG_WIGGLE_TOGGLE;
}
