/* SPDX-License-Identifier: GPL-2.0-or-later
 * Gesture events for the on-screen guide; see pk_events.h. */
#include "pk_events.h"

#include <string.h>

#include "quantum.h"
#include "raw_hid.h"
#include "usb_descriptor.h" /* RAW_EPSIZE */
#include "ploopy_kde.h"
#include "pk_gestures.h"

#if PK_OPT_GESTURE_EVENTS

static uint32_t lease_start = 0;
static uint32_t lease_ms    = 0; /* 0 = nobody asked */
static uint8_t  seq         = 0;
static uint32_t last_move   = 0;
static uint8_t  last_dir    = PK_GESTURE_NONE;
static bool     auto_due    = false; /* tell the mode even if it is the same */
static uint8_t  auto_sent   = PK_GESTURE_AUTO_OFF;
static uint8_t  auto_layer  = 0;
static bool     last_long   = false;
static uint16_t mode_sent   = 0;
static bool     mode_due    = false;
static uint8_t  layer_sent  = 0;
static bool     wheel_acted = false;

void pk_events_request(uint8_t *data) {
    uint8_t secs = data[3] > PK_EVT_MAX_LEASE_S ? PK_EVT_MAX_LEASE_S : data[3];
    if (!pk_events_active()) {
        layer_sent = pk_gesture_layer(); /* only changes from here on are news */
    }
    lease_ms     = (uint32_t)secs * 1000;
    lease_start  = timer_read32();
    auto_due     = true;
    mode_due     = pk_ball_mode() != 0;
    data[3]      = secs;
    data[4]      = PK_EVT_VERSION;
}

bool pk_events_active(void) {
    if (lease_ms == 0) {
        return false;
    }
    if (timer_elapsed32(lease_start) >= lease_ms) {
        lease_ms = 0;
        return false;
    }
    return true;
}

static void put_i16(uint8_t *p, int32_t v) {
    if (v > INT16_MAX) v = INT16_MAX;
    if (v < INT16_MIN) v = INT16_MIN;
    p[0] = (uint8_t)((uint16_t)v >> 8);
    p[1] = (uint8_t)v;
}

static void send_event(uint8_t type, const uint8_t *payload, uint8_t len) {
    uint8_t report[RAW_EPSIZE];
    memset(report, 0, sizeof(report));
    report[0] = PK_EVT_MARKER;
    report[1] = PLOOPY_CUSTOM_CHANNEL;
    report[2] = type;
    report[3] = seq++;
    memcpy(&report[4], payload, len);
    raw_hid_send(report, sizeof(report));
}

void pk_events_gesture_start(uint16_t threshold) {
    last_dir  = PK_GESTURE_NONE;
    last_long = false;
    last_move = timer_read32();
    if (!pk_events_active()) {
        return;
    }
    uint8_t  mask;
    uint16_t from = pk_gesture_long(&mask);
    uint8_t  p[7] = {(uint8_t)(threshold >> 8), (uint8_t)threshold, pk_gesture_flags(), pk_gesture_layer(),
                     (uint8_t)(from >> 8), (uint8_t)from, mask};
    send_event(PK_EVT_GESTURE_START, p, sizeof(p));
}

void pk_events_gesture_move(int32_t x, int32_t y, uint8_t direction, bool is_long) {
    if (!pk_events_active()) {
        return;
    }
    if (direction == last_dir && is_long == last_long && timer_elapsed32(last_move) < PK_EVT_MOVE_INTERVAL_MS) {
        return; /* a direction change always goes out at once */
    }
    last_dir  = direction;
    last_long = is_long;
    last_move = timer_read32();
    uint8_t p[6];
    put_i16(&p[0], x);
    put_i16(&p[2], y);
    p[4] = direction;
    p[5] = is_long ? 1 : 0;
    send_event(PK_EVT_GESTURE_MOVE, p, sizeof(p));
}

void pk_events_gesture_end(uint8_t direction, bool sent, bool is_long) {
    if (!pk_events_active()) {
        return;
    }
    uint8_t p[3] = {direction, sent ? 1 : 0, is_long ? 1 : 0};
    send_event(PK_EVT_GESTURE_END, p, sizeof(p));
}

void pk_events_housekeeping(void) {
    if (!pk_events_active()) {
        return;
    }
    uint8_t ball = pk_ball_mode();
    uint16_t all = ball | pk_ball_knob() << 3 | pk_ball_sideways() << 7 | pk_ball_stays() << 8;
    if (mode_due || all != mode_sent) {
        mode_due     = false;
        mode_sent    = all;
        uint8_t p[5] = {ball, pk_ball_mode_idle_s(), pk_ball_knob(), pk_ball_sideways(), pk_ball_stays()};
        send_event(PK_EVT_BALL_MODE, p, sizeof(p));
    }
    uint8_t mode  = pk_gesture_auto_get();
    uint8_t layer = pk_gesture_layer();
    if (!auto_due && mode == auto_sent && (mode == PK_GESTURE_AUTO_OFF || layer == auto_layer)) {
        return;
    }
    auto_due   = false;
    auto_sent  = mode;
    auto_layer = layer;
    uint16_t threshold = pk_gesture_get_threshold();
    uint8_t  mask;
    uint16_t from = pk_gesture_long(&mask);
    uint8_t  p[9] = {mode, 0, pk_gesture_flags(), layer, (uint8_t)(threshold >> 8), (uint8_t)threshold,
                     (uint8_t)(from >> 8), (uint8_t)from, mask};
    send_event(PK_EVT_GESTURE_AUTO, p, sizeof(p));
}

void pk_events_button(keypos_t key, uint8_t layer, uint8_t what) {
#if PK_OPT_LAYER_GESTURES
    bool real = key.col < PK_GESTURE_CELL_COL; /* gestures have events of their own */
#else
    bool real = key.col < MATRIX_COLS;
#endif
    if (!real || !pk_events_active()) {
        return;
    }
    uint8_t p[3] = {key.col, layer, what};
    send_event(PK_EVT_BUTTON, p, sizeof(p));
}

void pk_events_held_back(uint8_t index) {
    if (pk_events_active()) {
        send_event(PK_EVT_HELD_BACK, &index, 1);
    }
}

void pk_events_wheel(void) {
    wheel_acted = true;
}

void pk_events_layer_task(void) {
    bool by_wheel = wheel_acted;
    wheel_acted   = false; /* it counts for this round only, layer changed or not */
    uint8_t layer = pk_gesture_layer();
    if (!pk_events_active() || layer == layer_sent) {
        return;
    }
    layer_sent   = layer;
    uint8_t p[2] = {layer, by_wheel ? 1 : 0};
    send_event(PK_EVT_LAYER, p, sizeof(p));
}

#endif /* PK_OPT_GESTURE_EVENTS */
