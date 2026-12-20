/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Mouse gestures: hold the gesture button, roll the ball, release. The direction of the
 * total movement (8 slices of 45°, E first, clockwise on screen) picks one of the eight
 * keycodes in pk_config_t. Adapted from drashna/pointing_device_gestures (see
 * pk_gestures.c), moved here so the firmware can report the live movement to the
 * on-screen gesture guide (pk_events.h). The recognition itself is unchanged.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "report.h"

#define PK_GESTURE_NONE 0xFF /* no direction: moved less than the threshold */

void     pk_gesture_start(void);
void     pk_gesture_end(void); /* the next pointing task decides (pk_gesture_task) */
void     pk_gesture_cancel(void);
bool     pk_gesture_is_started(void);
void     pk_gesture_set_threshold(uint16_t threshold); /* also cancels a gesture in progress */
uint16_t pk_gesture_get_threshold(void);

/* Run first in pointing_device_task_user: swallows the movement during a gesture and,
 * after a release, fires the gesture through pk_gesture_fire(). */
report_mouse_t pk_gesture_task(report_mouse_t mouse_report);

/* Direction slice 0..7 of a movement, or PK_GESTURE_NONE below the threshold. */
uint8_t pk_gesture_direction(int32_t x, int32_t y);

/* Implemented by the core (ploopy_kde.c): act on a recognised direction. Returns true
 * if a keycode was sent (false: gestures off, filtered diagonal or KC_NO). */
bool pk_gesture_fire(uint8_t direction);
