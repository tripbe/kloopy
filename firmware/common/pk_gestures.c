// Copyright 2024-2025 @tzarc
// Copyright 2025 Christopher Courtney, aka Drashna Jael're  (@drashna) <drashna@live.com>
// Copyright 2026 Ploopy KDE Configurator Custom Firmware
// SPDX-License-Identifier: GPL-2.0-or-later
//
// Adapted from drashna/qmk_modules pointing_device_gestures: same accumulation, threshold
// and direction maths, without the timed start and keycode table (unused here), with the
// gesture events for the on-screen guide (pk_events.h), and with the total capped so the
// direction follows the latest movement (PK_GESTURE_TRAVEL_CAP).

#include "pk_gestures.h"

#include <math.h>

#include "quantum.h"
#include "pk_events.h"

#ifndef POINTING_DEVICE_GESTURES_THRESHOLD
#    define POINTING_DEVICE_GESTURES_THRESHOLD 40
#endif

/* The movement since the press is capped at this many times the threshold, keeping its
 * direction. Without it the total grew without limit while the ball circled, and turning
 * took ever more rolling back (the on-screen guide's line felt sluggish). A straight flick
 * fires as before: the direction of a capped total is the same. */
#ifndef PK_GESTURE_TRAVEL_CAP
#    define PK_GESTURE_TRAVEL_CAP 2
#endif

static bool     gesture_started  = false;
static bool     gesture_actioned = true;
static int32_t  start_position_x = 0;
static int32_t  start_position_y = 0;
static uint16_t gesture_movement_threshold = POINTING_DEVICE_GESTURES_THRESHOLD;

bool pk_gesture_is_started(void) {
    return gesture_started;
}

void pk_gesture_start(void) {
    gesture_started  = true;
    gesture_actioned = false;
    start_position_x = 0;
    start_position_y = 0;
    pk_events_gesture_start(gesture_movement_threshold);
}

void pk_gesture_end(void) {
    gesture_started = false;
}

void pk_gesture_cancel(void) {
    bool open = gesture_started || !gesture_actioned;
    gesture_started  = false;
    gesture_actioned = true;
    if (open) {
        pk_events_gesture_end(PK_GESTURE_NONE, false);
    }
}

void pk_gesture_set_threshold(uint16_t threshold) {
    gesture_movement_threshold = threshold;
    pk_gesture_cancel();
}

uint16_t pk_gesture_get_threshold(void) {
    return gesture_movement_threshold;
}

uint8_t pk_gesture_direction(int32_t x, int32_t y) {
    if (sqrtf((float)x * (float)x + (float)y * (float)y) < gesture_movement_threshold) {
        return PK_GESTURE_NONE;
    }
    float   r  = atan2f((float)y, (float)x);
    float   d  = 180 * r / M_PI;
    int16_t id = (int16_t)d;

    const int directional_split = 8;
    return ((id + 360 + 360 / directional_split / 2) % 360 / (360 / directional_split)) % directional_split;
}

static void cap_total(void) {
    float limit = (float)gesture_movement_threshold * PK_GESTURE_TRAVEL_CAP;
    float len   = sqrtf((float)start_position_x * (float)start_position_x +
                        (float)start_position_y * (float)start_position_y);
    if (len > limit && len > 0.0f) {
        float k          = limit / len;
        start_position_x = (int32_t)lroundf((float)start_position_x * k);
        start_position_y = (int32_t)lroundf((float)start_position_y * k);
    }
}

report_mouse_t pk_gesture_task(report_mouse_t mouse_report) {
    if (gesture_started) {
        start_position_x += mouse_report.x;
        start_position_y += mouse_report.y;
        cap_total();
        if (mouse_report.x != 0 || mouse_report.y != 0) {
            pk_events_gesture_move(start_position_x, start_position_y,
                                   pk_gesture_direction(start_position_x, start_position_y));
        }

        mouse_report.x = 0;
        mouse_report.y = 0;
        mouse_report.v = 0;
        mouse_report.h = 0;
    }

    if (!gesture_started && !gesture_actioned) {
        gesture_actioned = true;
        uint8_t direction = pk_gesture_direction(start_position_x, start_position_y);
        bool    sent      = false;
        if (direction != PK_GESTURE_NONE) {
            sent = pk_gesture_fire(direction);
        }
        pk_events_gesture_end(direction, sent);
    }

    return mouse_report;
}
