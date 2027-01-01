/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Tap/hold slots (see pk_taphold.h).
 *
 * Per slot, time mode:
 *   press, release before the term, no second press within the term  -> tap
 *   press, held past the term                                          -> hold (held until release)
 *   two presses within the term, second released before the term      -> double tap
 *   two presses within the term, second held past the term             -> tap then hold
 * A slot with only a tap action behaves like a plain key (no delay). Actions left empty
 * fall back: no hold -> the tap action is held; no double tap -> two taps.
 *
 * Movement ("decide by use") mode: the hold action is pressed at once and released with
 * the key; if it wasn't used meanwhile (ball rolled, gesture fired, scroll wheel turned,
 * another button pressed), the tap action is sent after the release.
 */
#include "pk_taphold.h"
#include "pk_terminal.h"

#include "ploopy_kde.h"
#include "dynamic_keymap.h"
#include "pk_events.h"

#ifndef PK_TAPPING_TERM
#    define PK_TAPPING_TERM 200
#endif
#define PK_TH_MOVE_COUNTS 20      /* sensor counts that make a hold a "move" */
#define PK_TH_MOVE_RESOLVE_MS 30  /* wait for the gestures module after a release */

enum { TH_IDLE, TH_DOWN1, TH_WAIT2, TH_DOWN2, TH_HOLDING, TH_MOVE_HELD, TH_MOVE_RESOLVE };

typedef struct {
    uint8_t  state;
    bool     moved;
    uint16_t held_kc;
    uint32_t t;
    int32_t  motion;
    keypos_t key;   /* the button that was pressed, and the layer it was on */
    uint8_t  layer;
} th_state_t;

pk_th_table_t        pk_th_table;
static th_state_t    th_st[PK_TH_SLOTS];
static int8_t        th_move_slot = -1;
static bool          th_dispatching = false; /* a slot's own action is being sent */

extern bool process_record_user(uint16_t keycode, keyrecord_t *record);

static void th_action(uint16_t kc, bool pressed);

/* Let go of what slot i holds, and start it fresh: before its actions change. */
static void th_release(uint8_t i) {
    if (th_st[i].state == TH_HOLDING) {
        th_action(th_st[i].held_kc, false); /* don't leave a key stuck */
    } else if (th_st[i].state == TH_MOVE_HELD) {
        th_action(pk_th_table.slots[i].hold, false); /* movement mode holds the hold action */
    }
    memset(&th_st[i], 0, sizeof(th_st[i]));
    if (th_move_slot == i) {
        th_move_slot = -1;
    }
}

static void th_release_all(void) {
    for (uint8_t i = 0; i < PK_TH_SLOTS; i++) {
        th_release(i);
    }
}

/* 0 = the build's tapping term; otherwise at least PK_TH_MIN_TERM_DIV10 (50 ms): a
 * near-zero term would turn every click into a hold */
static uint8_t th_clamp_term(uint8_t div10) {
    return (div10 && div10 < PK_TH_MIN_TERM_DIV10) ? PK_TH_MIN_TERM_DIV10 : div10;
}

/* ---- storage ---- */

void pk_taphold_reset(void) {
    th_release_all();
    memset(&pk_th_table, 0, sizeof(pk_th_table));
    pk_th_table.magic   = PK_TH_MAGIC;
    pk_th_table.version = 1;
}

void pk_taphold_save(void) {
    eeconfig_update_user_datablock(&pk_th_table, PK_TH_OFFSET, sizeof(pk_th_table));
}

void pk_taphold_load(void) {
    th_release_all();
    eeconfig_read_user_datablock(&pk_th_table, PK_TH_OFFSET, sizeof(pk_th_table));
    if (pk_th_table.magic != PK_TH_MAGIC) {
        /* never had slots (or the bytes held VIA data of an older layout): start empty */
        pk_taphold_reset();
        pk_taphold_save();
    }
    for (uint8_t i = 0; i < PK_TH_SLOTS; i++) {
        pk_th_table.slots[i].term_div10 = th_clamp_term(pk_th_table.slots[i].term_div10);
    }
}

uint16_t pk_taphold_bytes_used(void) {
    return sizeof(pk_th_table);
}

/* ---- actions ---- */

/* Press or release any action a slot may hold: Kloopy functions, macros, layer keys,
 * and everything register_code16 handles (keys with modifiers, mouse, media). */
static void th_action(uint16_t kc, bool pressed) {
    if (kc == KC_NO || kc == KC_TRNS) {
        return;
    }
    if (kc >= PKC_TH_0 && kc <= PKC_TH_7) {
        return; /* no slots inside slots */
    }
    if (kc == DRAG_SCROLL) {
        kc = PKC_DRAG_SCROLL;
    }
    if ((kc >= SAFE_RANGE && kc < PKC_TH_0) || (kc > PKC_TH_7 && kc <= PKC_LAST) || kc == DPI_CONFIG) {
        /* no real button: outside the matrix */
        keyrecord_t rec = {.event = {.key = {.col = 0xFE, .row = 0}, .pressed = pressed, .time = timer_read()}};
        th_dispatching = true; /* not "another button" for the slot sending it */
        process_record_user(kc, &rec);
        th_dispatching = false;
        return;
    }
    if (IS_QK_MACRO(kc)) {
        if (pressed) {
            dynamic_keymap_macro_send(kc - QK_MACRO);
        }
        return;
    }
    if (IS_QK_MOMENTARY(kc)) {
        uint8_t layer = QK_MOMENTARY_GET_LAYER(kc);
        if (pressed) {
            layer_on(layer);
        } else {
            layer_off(layer);
        }
        return;
    }
    if (IS_QK_TOGGLE_LAYER(kc)) {
        if (pressed) {
            layer_invert(QK_TOGGLE_LAYER_GET_LAYER(kc));
        }
        return;
    }
    if (IS_QK_TO(kc)) {
        if (pressed) {
            layer_move(QK_TO_GET_LAYER(kc));
        }
        return;
    }
    if (kc > 0x1FFF) {
        return; /* not possible here, e.g. a one-shot layer: register_code16 would press its low byte */
    }
    if (pk_terminal_process(kc, pressed)) {
        return; /* a terminal is in front */
    }
    if (pressed) {
        register_code16(kc);
    } else {
        unregister_code16(kc);
    }
}

void pk_tap_action(uint16_t kc) {
    if (kc <= 0x1FFF) { /* keys, with modifiers or not */
        kc = pk_terminal_key(kc);
        if (kc != KC_NO) {
            tap_code16(kc);
        }
        return;
    }
    th_action(kc, true);
    th_action(kc, false);
}

static void th_tap(uint16_t kc) {
    th_action(kc, true);
    th_action(kc, false);
}

static uint16_t th_term(const pk_th_slot_t *s) {
    return s->term_div10 ? (uint16_t)s->term_div10 * 10 : PK_TAPPING_TERM;
}

/* For the guide: which of the button's actions it is. */
static void th_tell(const th_state_t *st, uint16_t kc, uint8_t what) {
    if (kc != KC_NO) {
        pk_events_button(st->key, st->layer, what);
    }
}

/* Movement mode: the hold action is being used */
static void th_moved(uint8_t i) {
    if (!th_st[i].moved) {
        th_st[i].moved = true;
        th_tell(&th_st[i], pk_th_table.slots[i].hold, PK_EVT_BUTTON_HOLD);
    }
}

static void th_hold_start(th_state_t *st, uint16_t kc) {
    th_action(kc, true);
    st->held_kc = kc;
    st->state   = TH_HOLDING;
}

bool pk_taphold_can(uint16_t keycode, bool (*is_it)(uint16_t)) {
    if (keycode < PKC_TH_0 || keycode > PKC_TH_7) {
        return false;
    }
    const pk_th_slot_t *s = &pk_th_table.slots[keycode - PKC_TH_0];
    return is_it(s->tap) || is_it(s->hold) || is_it(s->double_tap) || is_it(s->tap_hold);
}

bool pk_taphold_is_dispatching(void) {
    return th_dispatching;
}

/* ---- key events ---- */

bool pk_taphold_process(uint16_t keycode, keyrecord_t *record) {
    if (keycode < PKC_TH_0 || keycode > PKC_TH_7) {
        if (record->event.pressed && !th_dispatching) {
            pk_taphold_used(); /* e.g. Ctrl held on a slot + click on another button */
        }
        return true;
    }
    uint8_t             i  = keycode - PKC_TH_0;
    const pk_th_slot_t *s  = &pk_th_table.slots[i];
    th_state_t         *st = &th_st[i];

    bool same = st->key.row == record->event.key.row && st->key.col == record->event.key.col;
    if (st->state == TH_DOWN1 || st->state == TH_DOWN2 || st->state == TH_HOLDING || st->state == TH_MOVE_HELD) {
        /* Held down. The slot can be on another button, too: that one does nothing meanwhile. */
        if (!same) {
            return false;
        }
        if (record->event.pressed) {
            th_release(i); /* its release never came */
        }
    }

    if (record->event.pressed) {
        if (st->state == TH_IDLE || st->state == TH_MOVE_RESOLVE) {
            st->key   = record->event.key;
            st->layer = layer_switch_get_layer(st->key);
        }
        if (s->flags & PK_TH_FLAG_MOVEMENT) {
            pk_taphold_used(); /* pressing this slot counts as use for another held slot */
            st->moved  = false;
            st->motion = 0;
            th_action(s->hold, true);
            st->state    = TH_MOVE_HELD;
            th_move_slot = i;
            return false;
        }
        if (st->state == TH_WAIT2) {
            if (timer_elapsed32(st->t) < th_term(s)) {
                st->state = TH_DOWN2;
                st->t     = timer_read32();
                st->key   = record->event.key; /* maybe the other button with this slot */
                st->layer = layer_switch_get_layer(st->key);
                return false;
            }
            th_tap(s->tap); /* housekeeping hasn't sent the late tap yet */
            th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
            st->key   = record->event.key;
            st->layer = layer_switch_get_layer(st->key);
        }
        if (s->hold == KC_NO && s->double_tap == KC_NO && s->tap_hold == KC_NO) {
            th_hold_start(st, s->tap); /* tap action only: a plain key */
            th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
            return false;
        }
        st->state = TH_DOWN1;
        st->t     = timer_read32();
        return false;
    }

    switch (st->state) {
        case TH_MOVE_HELD:
            th_action(s->hold, false);
            st->state = TH_MOVE_RESOLVE;
            st->t     = timer_read32();
            if (th_move_slot == i) {
                th_move_slot = -1;
            }
            break;
        case TH_DOWN1:
            if (s->double_tap != KC_NO || s->tap_hold != KC_NO) {
                st->state = TH_WAIT2;
                st->t     = timer_read32();
            } else {
                th_tap(s->tap);
                th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
                st->state = TH_IDLE;
            }
            break;
        case TH_DOWN2:
            if (s->double_tap != KC_NO) {
                th_tap(s->double_tap);
                th_tell(st, s->double_tap, PK_EVT_BUTTON_DOUBLE_TAP);
            } else {
                th_tap(s->tap);
                th_tap(s->tap);
                th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
            }
            st->state = TH_IDLE;
            break;
        case TH_HOLDING:
            th_action(st->held_kc, false);
            st->state = TH_IDLE;
            break;
        default:
            break;
    }
    return false;
}

void pk_taphold_housekeeping(void) {
    for (uint8_t i = 0; i < PK_TH_SLOTS; i++) {
        const pk_th_slot_t *s  = &pk_th_table.slots[i];
        th_state_t         *st = &th_st[i];
        switch (st->state) {
            case TH_DOWN1:
                if (timer_elapsed32(st->t) >= th_term(s)) {
                    th_hold_start(st, s->hold != KC_NO ? s->hold : s->tap);
                    th_tell(st, st->held_kc, s->hold != KC_NO ? PK_EVT_BUTTON_HOLD : PK_EVT_BUTTON_TAP);
                }
                break;
            case TH_DOWN2:
                if (timer_elapsed32(st->t) >= th_term(s)) {
                    if (s->tap_hold != KC_NO) {
                        th_hold_start(st, s->tap_hold);
                        th_tell(st, s->tap_hold, PK_EVT_BUTTON_TAP_HOLD);
                    } else if (s->double_tap != KC_NO) {
                        th_hold_start(st, s->double_tap);
                        th_tell(st, s->double_tap, PK_EVT_BUTTON_DOUBLE_TAP);
                    } else {
                        th_tap(s->tap);
                        th_hold_start(st, s->tap);
                        th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
                    }
                }
                break;
            case TH_WAIT2:
                if (timer_elapsed32(st->t) >= th_term(s)) {
                    th_tap(s->tap);
                    th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
                    st->state = TH_IDLE;
                }
                break;
            case TH_MOVE_RESOLVE:
                if (timer_elapsed32(st->t) >= PK_TH_MOVE_RESOLVE_MS) {
                    if (!st->moved) {
                        th_tap(s->tap);
                        th_tell(st, s->tap, PK_EVT_BUTTON_TAP);
                    }
                    st->state = TH_IDLE;
                }
                break;
            default:
                break;
        }
    }
}

void pk_taphold_motion(int16_t x, int16_t y) {
    if (th_move_slot < 0) {
        return;
    }
    th_state_t *st = &th_st[th_move_slot];
    st->motion += (x < 0 ? -x : x) + (y < 0 ? -y : y);
    if (st->motion >= PK_TH_MOVE_COUNTS) {
        th_moved(th_move_slot);
    }
}

void pk_taphold_used(void) {
    for (uint8_t i = 0; i < PK_TH_SLOTS; i++) {
        if (th_st[i].state == TH_MOVE_HELD) {
            th_moved(i);
        }
    }
}

void pk_taphold_gesture_fired(void) {
    for (uint8_t i = 0; i < PK_TH_SLOTS; i++) {
        if (th_st[i].state == TH_MOVE_HELD || th_st[i].state == TH_MOVE_RESOLVE) {
            th_moved(i);
        }
    }
}

/* ---- VIA custom channel ---- */

static void put16(uint8_t *p, uint16_t v) {
    p[0] = v >> 8;
    p[1] = v & 0xFF;
}

static uint16_t get16(const uint8_t *p) {
    return ((uint16_t)p[0] << 8) | p[1];
}

void pk_taphold_get(uint8_t *data) {
    uint8_t i = data[3];
    if (i >= PK_TH_SLOTS) {
        data[0] = id_unhandled;
        return;
    }
    const pk_th_slot_t *s = &pk_th_table.slots[i];
    put16(&data[4], s->tap);
    put16(&data[6], s->hold);
    put16(&data[8], s->double_tap);
    put16(&data[10], s->tap_hold);
    data[12] = s->term_div10;
    data[13] = s->flags;
}

void pk_taphold_set(uint8_t *data) {
    uint8_t i = data[3];
    if (i >= PK_TH_SLOTS) {
        data[0] = id_unhandled;
        return;
    }
    pk_th_slot_t *s = &pk_th_table.slots[i];
    th_release(i);
    s->tap          = get16(&data[4]);
    s->hold         = get16(&data[6]);
    s->double_tap   = get16(&data[8]);
    s->tap_hold     = get16(&data[10]);
    s->term_div10   = th_clamp_term(data[12]);
    s->flags        = data[13] & PK_TH_FLAG_MOVEMENT;
}
