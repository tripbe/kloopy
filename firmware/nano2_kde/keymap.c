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
#include "pointing_device_gestures.h"

/* The single button: hold = drag scroll, double-tap = lock drag scroll on.
 * Holding it while plugging in enters the bootloader (bootmagic). */
const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [0] = LAYOUT(PKC_DRAG_SCROLL_TD),
    /* further layers exist only up to the build-time layer count (Build & Flash dialog) */
#if PK_OPT_LAYER_COUNT > 1
    [1] = LAYOUT(_______),
#endif
#if PK_OPT_LAYER_COUNT > 2
    [2] = LAYOUT(_______),
#endif
#if PK_OPT_LAYER_COUNT > 3
    [3] = LAYOUT(_______),
#endif
#if PK_OPT_LAYER_COUNT > 4
    [4] = LAYOUT(_______),
#endif
#if PK_OPT_LAYER_COUNT > 5
    [5] = LAYOUT(_______),
#endif
#if PK_OPT_LAYER_COUNT > 6
    [6] = LAYOUT(_______),
#endif
#if PK_OPT_LAYER_COUNT > 7
    [7] = LAYOUT(_______),
#endif
};

PK_GESTURES_TABLE;

void pk_device_set_defaults(aplus_ext_config_t *cfg) {
    /* No wheels or LEDs; a button may not be fitted, so wiggling the ball
     * left-right toggles drag scroll out of the box. */
    cfg->ds2_flags |= DS2_FLAG_WIGGLE_TOGGLE;
}
