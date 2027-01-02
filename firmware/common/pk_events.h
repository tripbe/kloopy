/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Events the firmware sends on its own over the raw HID interface, for the on-screen
 * gesture guide (`kloopy --hud`). Nothing is sent until a program asks for events with
 * VAL_EVENTS (a *get*, so it never cancels a bootloader confirmation, see
 * via_command_kb), and sending stops by itself when that request isn't renewed within
 * its lease: the VIA website and other tools never see an event, and a crashed HUD
 * doesn't leave the trackball sending into the void (each send to an interface nobody
 * reads can stall the firmware once for up to 100 ms). Nothing here is stored.
 *
 * Every open handle on the raw HID interface receives the events, Kloopy included:
 * byte 0 is PK_EVT_MARKER, which no VIA reply starts with, so readers can skip them.
 *
 * Report layout (32 bytes):
 *   [0] PK_EVT_MARKER  [1] PLOOPY_CUSTOM_CHANNEL  [2] event type  [3] sequence number
 *   PK_EVT_GESTURE_START: [4..5] threshold (BE)  [6] gesture flags (pk_config_t)
 *                         [7] active layer (highest; firmware before 2026-12 sends 0)
 *                         [8..9] counts from which a flick is long (BE), 0 = no long flicks
 *                         [10] directions with a long action now, a bit each
 *   PK_EVT_GESTURE_MOVE:  [4..5] x  [6..7] y (int16 BE, total since the press, clamped)
 *                         [8] direction 0..7 it would fire now, or PK_GESTURE_NONE
 *                         [9] 1 if that would be its long action
 *   PK_EVT_GESTURE_END:   [4] direction recognised, or PK_GESTURE_NONE
 *                         [5] 1 if a keycode was sent (0: gestures off, filtered, KC_NO)
 *                         [6] 1 if it was the long action
 *   PK_EVT_GESTURE_AUTO:  gestures without a held button (pk_gestures.h) were switched on or
 *                         off, or the layer changed while on; also after every VAL_EVENTS
 *                         request, so a guide that starts later knows
 *                         [4] pk_gesture_auto_t  [6] gesture flags  [7] active layer
 *                         [8..9] threshold (BE)  [10..11] long from (BE)  [12] directions, as above
 *   PK_EVT_LAYER:         the active layer changed, by whatever means
 *                         [4] active layer (highest)  [5] 1 if turning a scroll wheel did it
 *   PK_EVT_BALL_MODE:     what the ball does was switched on or off (PK_BALL_*, ploopy_kde.h); while one
 *                         is on also after every VAL_EVENTS request
 *                         [4] mode, 0 = the pointer  [5] seconds without movement that end it, 0 = never
 *                         [6] with PK_BALL_KNOB: the MIDI control it turns, 0..15 (a change of it is news, too)
 *                         [7] 1: by rolling left and right, 0: up and down
 *                         [8] 1: only its own key or leaving the layer ends it (pk_ball_stays), 0: any button
 *   PK_EVT_BUTTON:        a button's action was started, so that the guide can show the user's own text for
 *                         it. Never which key it is.
 *                         [4] button (matrix column)  [5] layer the action is from
 *                         [6] pk_evt_button_what: which of the button's actions
 *                         Not for buttons that only end something, gestures or wheels.
 *   PK_EVT_HELD_BACK:     a shortcut wasn't sent because a terminal is in front (pk_terminal.h)
 *                         [4] its place in the list the computer gave, from 0
 *
 * VAL_EVENTS (get): request data[3] = lease in seconds (0 = stop, at most
 * PK_EVT_MAX_LEASE_S); reply data[3] = lease granted, data[4] = PK_EVT_VERSION.
 * Advertised by PK_CAP2_EVENTS in VAL_INFO byte 24.
 *
 * Build option PK_OPT_GESTURE_EVENTS (on by default; Build & Flash dialog, recipes): built
 * with 0, the firmware has none of this: VAL_EVENTS is unhandled, the capability bit is
 * clear and the hooks below compile to nothing. Gestures work either way.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "quantum.h"

#ifndef PK_OPT_GESTURE_EVENTS
#    define PK_OPT_GESTURE_EVENTS 1
#endif

#define PK_EVT_VERSION 0x01
#define PK_EVT_MARKER 0xEC
#define PK_EVT_MAX_LEASE_S 30
#define PK_EVT_MOVE_INTERVAL_MS 30 /* at most ~33 move events a second, plus direction changes */

#define PK_CAP2_EVENTS 0x04 /* VAL_INFO byte 24: VAL_EVENTS and the reports above */

#define PK_CAP4_BUTTON_EVENTS 0x40 /* VAL_INFO byte 18: PK_EVT_BUTTON */

enum pk_event_type {
    PK_EVT_GESTURE_START = 0x01,
    PK_EVT_GESTURE_MOVE  = 0x02,
    PK_EVT_GESTURE_END   = 0x03,
    PK_EVT_GESTURE_AUTO  = 0x04,
    PK_EVT_LAYER         = 0x05,
    PK_EVT_BALL_MODE     = 0x06,
    PK_EVT_BUTTON        = 0x07,
    PK_EVT_HELD_BACK     = 0x08,
};

enum pk_evt_button_what {
    PK_EVT_BUTTON_PRESS      = 0, /* a button with one action */
    PK_EVT_BUTTON_TAP        = 1, /* Tap / Hold slots, and keys with a modifier or layer when held */
    PK_EVT_BUTTON_HOLD       = 2,
    PK_EVT_BUTTON_DOUBLE_TAP = 3,
    PK_EVT_BUTTON_TAP_HOLD   = 4,
};

#if PK_OPT_GESTURE_EVENTS
#    define PK_CAP2_EVENTS_IF_BUILT PK_CAP2_EVENTS
#    define PK_CAP4_BUTTON_EVENTS_IF_BUILT PK_CAP4_BUTTON_EVENTS

/* VAL_EVENTS get handler: data is the 32-byte VIA buffer, replied in place. */
void pk_events_request(uint8_t *data);
bool pk_events_active(void);

void pk_events_gesture_start(uint16_t threshold);
void pk_events_gesture_move(int32_t x, int32_t y, uint8_t direction, bool is_long);
void pk_events_gesture_end(uint8_t direction, bool sent, bool is_long);
void pk_events_housekeeping(void); /* reports the mode when it changed */
void pk_events_button(keypos_t key, uint8_t layer, uint8_t what); /* pk_evt_button_what */
void pk_events_held_back(uint8_t index); /* pk_terminal.c */
void pk_events_wheel(void);        /* a wheel is about to run its action */
void pk_events_layer_task(void);   /* reports the active layer when it changed */
#else
#    define PK_CAP2_EVENTS_IF_BUILT 0
#    define PK_CAP4_BUTTON_EVENTS_IF_BUILT 0

static inline bool pk_events_active(void) {
    return false;
}
static inline void pk_events_gesture_start(uint16_t threshold) {
    (void)threshold;
}
static inline void pk_events_gesture_move(int32_t x, int32_t y, uint8_t direction, bool is_long) {
    (void)is_long;
    (void)x;
    (void)y;
    (void)direction;
}
static inline void pk_events_gesture_end(uint8_t direction, bool sent, bool is_long) {
    (void)is_long;
    (void)direction;
    (void)sent;
}
static inline void pk_events_housekeeping(void) {
}
static inline void pk_events_button(keypos_t key, uint8_t layer, uint8_t what) {
    (void)key;
    (void)layer;
    (void)what;
}
static inline void pk_events_held_back(uint8_t index) {
    (void)index;
}
static inline void pk_events_wheel(void) {
}
static inline void pk_events_layer_task(void) {
}
#endif
