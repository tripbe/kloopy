/* Copyright 2026 Kloopy custom firmware
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Ploopy Mouse device layer on top of firmware/common/ploopy_kde.c: eight buttons, PMW3360 sensor, optical scroll wheel.
 * Experimental: it builds, but has not been tested on a real device yet.
 */
#include QMK_KEYBOARD_H

#include "ploopy_kde.h"
#include "pointing_device_gestures.h"
#include "pk_encoder_wheel.h"

/* LAYOUT order (keyboards/ploopyco/mouse, stock default keymap):
 *   copy, left, middle, right, paste, back, forward, DPI
 * Same base layer as Ploopy's stock firmware. */
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = LAYOUT(C(KC_C), MS_BTN1, MS_BTN3, MS_BTN2, C(KC_V), MS_BTN4, MS_BTN5, PKC_BLINKY_DPI_CONFIG),
    /* further layers exist only up to the build-time layer count (Build & Flash dialog) */
#if PK_OPT_LAYER_COUNT > 1
    [1] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 2
    [2] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 3
    [3] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 4
    [4] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 5
    [5] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 6
    [6] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 7
    [7] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
#endif
};

PK_GESTURES_TABLE;
