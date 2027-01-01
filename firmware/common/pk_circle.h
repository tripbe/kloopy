/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Small circles with the ball as a knob (docs/PLAN_CIRCLES.md): clockwise on screen is up, anticlockwise down.
 * Only the recognition: no settings and no keys, so it can be tested on the computer.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    int32_t x, y;           /* movement not long enough for a direction yet */
    int32_t last_x, last_y; /* the piece before; 0, 0 = none */
    float   turned;         /* degrees since the last step, clockwise positive */
    int8_t  going;          /* +1 / -1: circling this way; 0 = no step yet */
} pk_circle_t;

void pk_circle_reset(pk_circle_t *c); /* the ball rested, or the button was let go */

/* One movement. piece: counts that make a direction; step: degrees per step. Returns the steps, up positive. */
int8_t pk_circle_move(pk_circle_t *c, int16_t dx, int16_t dy, uint16_t piece, uint8_t step);
