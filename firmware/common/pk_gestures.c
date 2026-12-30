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

/* Gestures without a held button (pk_gesture_auto_set) */
#ifndef PK_GESTURE_PAUSE_MS
#    define PK_GESTURE_PAUSE_MS 60 /* ball still this long after the threshold: the flick is over */
#endif
#ifndef PK_GESTURE_FORGET_MS
#    define PK_GESTURE_FORGET_MS 400 /* still this long before the threshold: start again from zero */
#endif
#ifndef PK_GESTURE_STROKE_MS
#    define PK_GESTURE_STROKE_MS 150 /* a ball that keeps rolling fires after this long */
#endif
#ifndef PK_GESTURE_REARM_MS
#    define PK_GESTURE_REARM_MS 250 /* after a gesture, ignore the ball at least this long ... */
#endif
#ifndef PK_GESTURE_REARM_STILL_MS
#    define PK_GESTURE_REARM_STILL_MS 40 /* ... and until it has been still this long */
#endif
#ifndef PK_GESTURE_ONCE_MS
#    define PK_GESTURE_ONCE_MS 2000 /* PK_GESTURE_AUTO_ONCE gives up after this long without a flick */
#endif

#ifndef PK_GESTURE_LEARN_MS
#    define PK_GESTURE_LEARN_MS 180000 /* learning ends after this long without movement */
#endif

static pk_gesture_auto_t auto_mode       = PK_GESTURE_AUTO_OFF;
static bool              auto_stroke     = false; /* the gesture in progress was started by the ball */
static bool              auto_wait_still = false; /* after a gesture: the ball doesn't count yet */
static uint32_t          auto_since      = 0;     /* mode switched on, stroke begun, or last gesture */
static uint32_t          auto_last_move  = 0;
static uint32_t          auto_idle_ms    = 0;     /* PK_GESTURE_AUTO_ON ends after this long a rest; 0 = never */
static bool              auto_keep       = false; /* ... but not when a layer switched it on */

static bool     gesture_started  = false;
static bool     gesture_actioned = true;
static int32_t  start_position_x = 0;
static int32_t  start_position_y = 0;
static uint16_t long_from       = 0; /* of the gesture in progress, see pk_gesture_long() */
static uint8_t  long_directions = 0;
static uint16_t gesture_movement_threshold = POINTING_DEVICE_GESTURES_THRESHOLD;

bool pk_gesture_is_started(void) {
    return gesture_started;
}

void pk_gesture_start(void) {
    if (auto_stroke) {
        pk_gesture_cancel(); /* a held gesture button takes over from the ball's own stroke */
    }
    gesture_started  = true;
    gesture_actioned = false;
    start_position_x = 0;
    start_position_y = 0;
    long_from        = pk_gesture_long(&long_directions);
    pk_events_gesture_start(gesture_movement_threshold);
}

void pk_gesture_end(void) {
    gesture_started = false;
    auto_last_move  = timer_read32(); /* a gesture made with the button isn't a rest */
}

void pk_gesture_cancel(void) {
    bool open = gesture_started || !gesture_actioned;
    gesture_started  = false;
    gesture_actioned = true;
    auto_stroke      = false;
    if (open) {
        pk_events_gesture_end(PK_GESTURE_NONE, false, false);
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

uint16_t pk_gesture_long(uint8_t *directions) {
    uint16_t from  = pk_long_limit();
    uint16_t least = gesture_movement_threshold + gesture_movement_threshold / 4; /* a short one must stay possible */
    *directions    = from ? pk_long_directions() : 0;
    return from && from < least ? least : from;
}

static bool is_long(uint8_t direction) {
    if (long_from == 0 || direction >= 8 || !(long_directions & (1 << direction))) {
        return false;
    }
    float limit = (float)long_from;
    return (float)start_position_x * (float)start_position_x + (float)start_position_y * (float)start_position_y >=
           limit * limit;
}

/* How far the total may grow: a long flick needs more room, and some to spare. */
static float travel_cap(void) {
    float cap  = (float)gesture_movement_threshold * PK_GESTURE_TRAVEL_CAP;
    float more = long_directions ? (float)long_from + (float)gesture_movement_threshold : 0.0f;
    return more > cap ? more : cap;
}

static void cap_total(void) {
    float limit = travel_cap();
    float len   = sqrtf((float)start_position_x * (float)start_position_x +
                        (float)start_position_y * (float)start_position_y);
    if (len > limit && len > 0.0f) {
        float k          = limit / len;
        start_position_x = (int32_t)lroundf((float)start_position_x * k);
        start_position_y = (int32_t)lroundf((float)start_position_y * k);
    }
}

pk_gesture_auto_t pk_gesture_auto_get(void) {
    return auto_mode;
}

void pk_gesture_auto_set(pk_gesture_auto_t mode) {
    if (auto_stroke) {
        pk_gesture_cancel();
    }
    auto_mode       = mode;
    auto_keep       = false;
    auto_wait_still = false;
    auto_since      = timer_read32();
    auto_last_move  = auto_since;
}

void pk_gesture_auto_keep_on(void) {
    pk_gesture_auto_set(PK_GESTURE_AUTO_ON);
    auto_keep = true;
}

bool pk_gesture_auto_kept(void) {
    return auto_mode == PK_GESTURE_AUTO_ON && auto_keep;
}

void pk_gesture_set_idle(uint8_t seconds) {
    auto_idle_ms = (uint32_t)seconds * 1000;
}

void pk_gesture_auto_off(void) {
    if (auto_mode != PK_GESTURE_AUTO_OFF || auto_stroke) {
        pk_gesture_auto_set(PK_GESTURE_AUTO_OFF);
    }
}

/* Before the common part below: starts and ends the strokes nobody holds a button for. */
static void auto_task(report_mouse_t *mouse_report) {
    if (auto_mode == PK_GESTURE_AUTO_OFF || (!auto_stroke && !gesture_actioned)) {
        return; /* off, or a gesture button is held or was just released */
    }
    if (pk_ball_mode() != 0) { /* e.g. drag scroll, switched on by a gesture: this goes on after it */
        if (auto_stroke) {
            pk_gesture_cancel();
        }
        auto_wait_still = false;
        auto_since      = timer_read32();
        auto_last_move  = auto_since;
        return;
    }
    bool moved = mouse_report->x != 0 || mouse_report->y != 0;

    if (auto_wait_still) {
        if (moved) {
            auto_last_move = timer_read32();
        } else if (timer_elapsed32(auto_since) >= PK_GESTURE_REARM_MS &&
                   timer_elapsed32(auto_last_move) >= PK_GESTURE_REARM_STILL_MS) {
            auto_wait_still = false;
        }
        mouse_report->x = 0;
        mouse_report->y = 0;
        return;
    }

    if (!auto_stroke) {
        if (moved) {
            pk_gesture_start();
            auto_stroke    = true;
            auto_last_move = timer_read32();
            auto_since     = auto_last_move;
        } else if (auto_mode == PK_GESTURE_AUTO_ONCE && timer_elapsed32(auto_since) >= PK_GESTURE_ONCE_MS) {
            auto_mode = PK_GESTURE_AUTO_OFF;
        } else if (auto_mode == PK_GESTURE_AUTO_ON && !auto_keep && auto_idle_ms != 0 &&
                   timer_elapsed32(auto_last_move) >= auto_idle_ms) {
            auto_mode = PK_GESTURE_AUTO_OFF;
        } else if (auto_mode >= PK_GESTURE_AUTO_LEARN && timer_elapsed32(auto_last_move) >= PK_GESTURE_LEARN_MS) {
            auto_mode = PK_GESTURE_AUTO_OFF;
        }
        return;
    }

    if (moved) {
        auto_last_move = timer_read32();
        return;
    }
    if (pk_gesture_direction(start_position_x, start_position_y) != PK_GESTURE_NONE) {
        if (timer_elapsed32(auto_last_move) >= PK_GESTURE_PAUSE_MS) {
            gesture_started = false; /* the common part fires it */
        }
    } else if (timer_elapsed32(auto_last_move) >= PK_GESTURE_FORGET_MS) {
        pk_gesture_cancel();
    }
}

/* A long roll fires without waiting for the ball to stop, but not at once: the first counts of a
 * flick say little about its direction, and the capped total follows the latest movement. */
static bool auto_far_enough(void) {
    if (timer_elapsed32(auto_since) < PK_GESTURE_STROKE_MS) {
        return false;
    }
    float limit = travel_cap() * 0.95f;
    return (float)start_position_x * (float)start_position_x + (float)start_position_y * (float)start_position_y >=
           limit * limit;
}

report_mouse_t pk_gesture_task(report_mouse_t mouse_report) {
    auto_task(&mouse_report);

    if (gesture_started) {
        start_position_x += mouse_report.x;
        start_position_y += mouse_report.y;
        cap_total();
        if (mouse_report.x != 0 || mouse_report.y != 0) {
            uint8_t now = pk_gesture_direction(start_position_x, start_position_y);
            pk_events_gesture_move(start_position_x, start_position_y, now, is_long(now));
        }

        mouse_report.x = 0;
        mouse_report.y = 0;
        mouse_report.v = 0;
        mouse_report.h = 0;

        if (auto_stroke && auto_far_enough()) {
            gesture_started = false;
        }
    }

    if (!gesture_started && !gesture_actioned) {
        gesture_actioned = true;
        uint8_t direction = pk_gesture_direction(start_position_x, start_position_y);
        bool    far       = is_long(direction);
        bool    sent      = false;
        bool    practice  = auto_mode == PK_GESTURE_AUTO_PRACTICE;
        if (auto_mode != PK_GESTURE_AUTO_OFF) {
            /* before firing: the action itself may switch the mode */
            auto_stroke     = false;
            auto_wait_still = true;
            auto_since      = timer_read32();
            auto_last_move  = auto_since;
            if (auto_mode == PK_GESTURE_AUTO_ONCE) {
                auto_mode = PK_GESTURE_AUTO_OFF;
            }
        }
        if (direction != PK_GESTURE_NONE && !practice) {
            sent = pk_gesture_fire(direction, far);
        }
        pk_events_gesture_end(direction, sent, far);
    }

    return mouse_report;
}
