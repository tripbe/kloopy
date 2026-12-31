/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Tap/hold slots: eight configurable "tap dance" keys (PKC_TH_0..7). Each slot has four
 * actions (tap, hold, double tap, tap then hold), its own timing, and an optional
 * "decide by use" mode (PK_TH_FLAG_MOVEMENT): the hold action starts at once; if it was
 * not used while held (ball rolled, a gesture fired, a scroll wheel turned, another
 * button pressed), releasing sends the tap action instead.
 *
 * Stored in the EEPROM user datablock behind pk_config_t (offset PK_TH_OFFSET), with its
 * own magic, so firmware without slots and trackballs that never had them start empty.
 */
#pragma once

#include <stddef.h>

#include QMK_KEYBOARD_H

#define PK_TH_SLOTS 8
#define PK_TH_OFFSET 192 /* pk_config_t occupies 0..191; never move either */
#define PK_TH_MAGIC 0x50544831UL /* "PTH1" */

#define PK_TH_FLAG_MOVEMENT 0x01 /* hold = ball moved while held (see above) */

typedef struct __attribute__((packed)) {
    uint16_t tap;
    uint16_t hold;
    uint16_t double_tap;
    uint16_t tap_hold;
    uint8_t  term_div10; /* tapping term in 10 ms; 0 = the firmware's default */
    uint8_t  flags;
} pk_th_slot_t;

typedef struct __attribute__((packed)) {
    uint32_t     magic;
    uint8_t      version;
    /* Not about slots: pk_config_t is full, and these bytes are zero with all older firmware.
     * See pk_pointer.h; 0 or anything out of range = off. */
    uint8_t      vertical_pct;    /* vertical speed in percent of the horizontal one */
    uint8_t      accel_smooth_ms; /* half-life of the averaged speed for the acceleration */
    uint8_t      reserved;
    pk_th_slot_t slots[PK_TH_SLOTS];
} pk_th_table_t;

_Static_assert(offsetof(pk_th_table_t, slots) == 8, "the slots stay where they are stored");
_Static_assert(PK_TH_OFFSET == 192 && PK_TH_MAGIC == 0x50544831UL, "the slots stay where they are stored");
_Static_assert(PK_TH_OFFSET + sizeof(pk_th_table_t) <= 288, "pk_more_t starts at 288");
_Static_assert(sizeof(pk_th_slot_t) == 10, "pk_th_slot_t layout is part of the protocol");
_Static_assert(PK_TH_OFFSET + sizeof(pk_th_table_t) <= EECONFIG_USER_DATA_SIZE,
               "tap/hold table does not fit the EEPROM user datablock");

extern pk_th_table_t pk_th_table;

void pk_taphold_load(void);
void pk_taphold_save(void);
void pk_taphold_reset(void);
/* false = the keycode was a tap/hold slot and is handled */
bool pk_taphold_process(uint16_t keycode, keyrecord_t *record);
void pk_taphold_housekeeping(void);
void pk_taphold_motion(int16_t x, int16_t y);
void pk_taphold_gesture_fired(void);
/* The held action was used (another button, a scroll wheel): no tap on release */
void pk_taphold_used(void);
/* Press and release an action nobody holds a button for (a wheel, a gesture): keys, and what the
 * slots can do besides (layers, macros, Kloopy's own keys). */
void pk_tap_action(uint16_t kc);
/* VIA custom channel: data[3] = slot, data[4..15] = slot fields */
void pk_taphold_get(uint8_t *data);
void pk_taphold_set(uint8_t *data);
uint16_t pk_taphold_bytes_used(void);

/* true while a slot is sending its own action through process_record_user (a synthetic
 * key event, not a physical button press) */
bool pk_taphold_is_dispatching(void);
/* Whether the key is a slot with an action that is_it() is true for. */
bool pk_taphold_can(uint16_t keycode, bool (*is_it)(uint16_t));

#define PK_TH_MIN_TERM_DIV10 5 /* shortest tapping term a slot may set: 50 ms */
