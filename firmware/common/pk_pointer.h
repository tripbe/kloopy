/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * The pointer's movement: separate vertical speed, and a steadier speed for the pointer
 * acceleration. Stored in the header of the tap/hold
 * slots (pk_taphold.h), as pk_config_t is full; both are off with the
 * zeros that settings from older firmware have. */
#pragma once

#include <stdint.h>

#include "quantum.h"

#define PK_VERTICAL_MIN 25 /* percent of the horizontal speed */
#define PK_VERTICAL_MAX 250
#define PK_ACCEL_SMOOTH_MAX_MS 100

void    pk_pointer_apply(void);        /* the settings changed */
uint8_t pk_pointer_vertical_pct(void); /* 100 = like the horizontal speed */
uint8_t pk_pointer_smooth_ms(void);    /* half-life of the measured speed's average, 0 = off */

/* After the acceleration, only while the ball moves the pointer. */
mouse_xy_report_t pk_pointer_vertical(mouse_xy_report_t y);
