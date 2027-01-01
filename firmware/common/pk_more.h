/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Build option "More settings memory" (experimental, PK_OPT_MORE_SETTINGS): the user
 * datablock grows from 288 to 512 bytes, and the settings below live in the new part.
 * pk_config_t (0..191) and the tap/hold slots (192..287) stay where they are, so they
 * survive a change between the two layouts, in both directions. VIA's area (button map,
 * macros) starts behind the datablock and moves: PK_KEYMAP_SHAPE differs, so
 * pk_check_layer_count() resets it, and Kloopy restores it.
 *
 * The new part has its own magic: after the change it holds leftovers of VIA's old area.
 * Only append to pk_more_t, with a safe meaning for the zero bytes that older firmware left.
 */
#pragma once

#include QMK_KEYBOARD_H
#include "pk_midi.h"

#ifndef PK_OPT_MORE_SETTINGS
#    define PK_OPT_MORE_SETTINGS 0
#endif

#define PK_CAP3_MORE 0x10 /* VAL_INFO byte 26: VAL_MORE and PKC_DRAG_ACTION_2 */

#if PK_OPT_MORE_SETTINGS
#    define PK_CAP3_MORE_IF_BUILT PK_CAP3_MORE

#    define PK_MORE_OFFSET 288
#    define PK_MORE_SIZE 224
#    define PK_MORE_MAGIC 0x504B4D31UL /* "PKM1" */

typedef struct __attribute__((packed)) {
    uint32_t magic;
    uint8_t  dragact2_step;     /* sensor counts per key tap */
    uint8_t  dragact_pause[2];  /* x10 ms the ball is ignored after a key; one per set */
    uint8_t  gesture_layers;    /* a bit per layer: the ball makes gestures there (never layer 0) */
    uint16_t dragact2_keys[4];  /* up, down, left, right */
    /* Long flicks (0.7): 0 everywhere = off, nothing set */
    uint8_t  long_flags;         /* PK_LONG_* */
    uint8_t  long_unused;
    uint16_t long_limit;         /* sensor counts from which a flick is long; 0 = PK_LONG_DEFAULT */
    uint16_t long_keys[8][8];    /* layer, direction (pk_gesture_direction); 0 = the short one */
    uint8_t  midi[PK_MIDI_CONTROLS][PK_MIDI_SIZE]; /* kept, but unused, in builds without MIDI (pk_midi.h) */
    uint8_t  reserved[PK_MORE_SIZE - 212]; /* zero */
} pk_more_t;

#define PK_LONG_ON 0x01
#define PK_LONG_DEFAULT 150
#define PK_LONG_MIN 40
#define PK_LONG_MAX 1000
#define PK_LONG_SETTINGS 0xFF /* VAL_LONG data[3]: flags and limit instead of a layer */

_Static_assert(sizeof(pk_more_t) == PK_MORE_SIZE, "pk_more_t layout is part of the settings storage");
_Static_assert(PK_MORE_OFFSET + PK_MORE_SIZE == EECONFIG_USER_DATA_SIZE, "pk_more_t must fill the datablock");

extern pk_more_t pk_more;

void     pk_more_load(void);
/* VAL_LONG: data[3] = layer 0..7: [4..19] its eight keys; PK_LONG_SETTINGS: [4] flags, [5..6] limit. All BE.
 * False: no such layer. */
bool     pk_long_get(uint8_t *data);
bool     pk_long_set(const uint8_t *data);
void     pk_more_reset(void); /* defaults, and saves them */
void     pk_more_save(void);
/* VIA custom channel VAL_MORE: [3] set 2's step, [4..5] pauses, [6] gesture layers,
 * [7..14] set 2's keys (BE) */
void     pk_more_get(uint8_t *data);
void     pk_more_set(const uint8_t *data);
#else
#    define PK_CAP3_MORE_IF_BUILT 0
#endif
