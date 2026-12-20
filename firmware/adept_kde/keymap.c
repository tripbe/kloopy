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

/* LAYOUT order (keyboards/ploopyco/madromys/info.json):
 *   top-left-outer, top-left-inner, top-right-inner, top-right-outer, bottom-left, bottom-right
 * Same base layer as the stock Adept firmware, with the shared drag scroll key.
 * Holding bottom-left (matrix 0,0) while plugging in enters the bootloader (bootmagic). */
/* Gestures per layer (config.h): PK_KEYS takes the buttons in LAYOUT order, then the 8
 * gesture cells, and puts them in matrix order like QMK's LAYOUT (info.json: the 5th entry
 * is matrix column 0). Without the option it is LAYOUT itself and the cells are dropped. */
#if PK_OPT_LAYER_GESTURES
#    define PK_KEYS(k0B, k0C, k0D, k0E, k0A, k0F, ...) { { k0A, k0B, k0C, k0D, k0E, k0F, __VA_ARGS__ } }
#else
#    define PK_KEYS(k0B, k0C, k0D, k0E, k0A, k0F, ...) LAYOUT(k0B, k0C, k0D, k0E, k0A, k0F)
#endif

const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = PK_KEYS(MS_BTN4, MS_BTN5, PKC_DRAG_SCROLL, MS_BTN2, MS_BTN1, MS_BTN3, PK_GESTURE_CELLS_DEFAULT),
    /* further layers exist only up to the build-time layer count (Build & Flash dialog) */
#if PK_OPT_LAYER_COUNT > 1
    [1] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 2
    [2] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 3
    [3] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 4
    [4] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 5
    [5] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 6
    [6] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 7
    [7] = PK_KEYS(_______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
};

