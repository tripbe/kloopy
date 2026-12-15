/* Copyright 2023 Colin Lam (Ploopy Corporation)
 * Copyright 2026 Ploopy KDE Configurator Custom Firmware
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Ploopy Adept (Madromys) device layer on top of firmware/common/ploopy_kde.c.
 * Six buttons, PMW3360 sensor, no wheels; everything else comes from the shared core.
 */
#include QMK_KEYBOARD_H

#include "ploopy_kde.h"
#include "pointing_device_gestures.h"

/* LAYOUT order (keyboards/ploopyco/madromys/info.json):
 *   top-left-outer, top-left-inner, top-right-inner, top-right-outer, bottom-left, bottom-right
 * Same base layer as the stock Adept firmware, with the shared drag scroll key.
 * Holding bottom-left (matrix 0,0) while plugging in enters the bootloader (bootmagic). */
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = LAYOUT(MS_BTN4, MS_BTN5, PKC_DRAG_SCROLL, MS_BTN2, MS_BTN1, MS_BTN3),
    /* further layers exist only up to the build-time layer count (Build & Flash dialog) */
#if PK_OPT_LAYER_COUNT > 1
    [1] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 2
    [2] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 3
    [3] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 4
    [4] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 5
    [5] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 6
    [6] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
#if PK_OPT_LAYER_COUNT > 7
    [7] = LAYOUT(_______, _______, _______, _______, _______, _______),
#endif
};

PK_GESTURES_TABLE;
