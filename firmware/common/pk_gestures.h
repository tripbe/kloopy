/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Mouse gestures: hold the gesture button, roll the ball, release. The direction of the
 * total movement (8 slices of 45°, E first, clockwise on screen) picks one of the eight
 * keycodes in pk_config_t. Adapted from drashna/pointing_device_gestures (see
 * pk_gestures.c), moved here so the firmware can report the live movement to the
 * on-screen gesture guide (pk_events.h). The recognition itself is unchanged.
 *
 * Without holding a button (pk_gesture_auto_set): the ball makes gestures until switched
 * off, or for one flick. There is no release then, so a flick ends when the ball pauses
 * after passing the threshold, or keeps rolling for PK_GESTURE_STROKE_MS. After
 * a gesture the ball is ignored until it has been still for a moment, so that rolling on
 * or back doesn't fire a second one.
 *
 * Long flicks (build options "gestures per layer" with "more settings memory", off until switched
 * on): a flick that went at least a set distance does the direction's long action. A direction
 * without one does its short action, however far the ball went.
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

typedef enum {
    PK_GESTURE_AUTO_OFF = 0,
    PK_GESTURE_AUTO_ON,   /* until switched off */
    PK_GESTURE_AUTO_ONCE, /* one flick, or PK_GESTURE_ONCE_MS without one */
    /* started by the on-screen guide (RT_TARGET_GESTURES): like ON, but any button ends it, and
     * so do PK_GESTURE_LEARN_MS without movement and a guide that is gone */
    PK_GESTURE_AUTO_LEARN,
    PK_GESTURE_AUTO_PRACTICE, /* the same, and gestures are only reported, not carried out */
} pk_gesture_auto_t;

void              pk_gesture_auto_set(pk_gesture_auto_t mode);
pk_gesture_auto_t pk_gesture_auto_get(void);
/* As ON, but without the switch-off after a rest: for layers where the ball makes gestures. */
void              pk_gesture_auto_keep_on(void);
bool              pk_gesture_auto_kept(void); /* on because of the layer */
/* PK_GESTURE_AUTO_ON ends after this many seconds without movement; 0 = never. */
void              pk_gesture_set_idle(uint8_t seconds);
void              pk_gesture_auto_off(void); /* does nothing when it is off already */

/* Direction slice 0..7 of a movement, or PK_GESTURE_NONE below the threshold. */
uint8_t pk_gesture_direction(int32_t x, int32_t y);

/* The counts from which a flick is long, 0 = no long flicks, and the directions that have a long
 * action on the active layers, a bit each. */
uint16_t pk_gesture_long(uint8_t *directions);

/* Implemented by the core (ploopy_kde.c). The setting for the above: 0 = off. */
uint16_t pk_long_limit(void);
uint8_t  pk_long_directions(void);
/* What the ball does instead of moving the pointer (PK_BALL_*), 0 = nothing else. Gestures without a
 * button rest meanwhile. */
uint8_t  pk_ball_mode(void);

/* Implemented by the core (ploopy_kde.c): act on a recognised direction. Returns true
 * if a keycode was sent (false: gestures off, filtered diagonal or KC_NO). */
bool pk_gesture_fire(uint8_t direction, bool is_long);
