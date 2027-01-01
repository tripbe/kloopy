/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * What the parts of the core share with each other: ploopy_kde.c (settings, buttons, layers, ball),
 * pk_leds.c, pk_via.c and pk_wiggle.c. Device keymaps and the other modules only need ploopy_kde.h. */
#pragma once

#include "ploopy_kde.h"
#include "pk_more.h"

/* The button map's shape as pk_config_t.keymap_layers records it: the layer count, plus
 * 0x40 when every layer has the 8 gesture cells and 0x20 when the bigger settings block
 * (pk_more.h) moves it (the usual firmware stores the plain
 * count, as before). */
#define PK_KEYMAP_SHAPE \
    (DYNAMIC_KEYMAP_LAYER_COUNT | (PK_OPT_LAYER_GESTURES ? 0x40 : 0) | (PK_OPT_MORE_SETTINGS ? 0x20 : 0))
_Static_assert(DYNAMIC_KEYMAP_LAYER_COUNT < 0x20, "the layer count must leave room for the shape bits");

/* ploopy_kde.c */
void     pk_set_factory_defaults(void);
void     pk_load_config(void);
uint16_t pk_clamp_dpi(uint16_t d);
uint16_t pk_clamp_sniper(uint16_t d);
int8_t   pk_angle_int8(void);
void     pk_clamp_config(void); /* every setting within what the code can work with */
uint8_t  pk_gesture_idle_seconds(void); /* 0 = never */
void     pk_ds_key_set(bool on); /* drag scroll by its key or the app */
bool     pk_ds_key_is_on(void);
bool     pk_ball_mode_set(uint8_t mode); /* PK_BALL_*; false = no such mode */

/* pk_leds.c */
extern bool pk_leds_dirty; /* show the colours again with the next housekeeping */
void        pk_leds_task(void);
void        pk_blink_task(void);
void        pk_leds_motion(int16_t x, int16_t y);
uint8_t     pk_layer_fx_get(uint8_t layer);
void        pk_layer_fx_put(const uint8_t fx[8]);

/* pk_wiggle.c */
void pk_wiggle_detect(int16_t x, int16_t y);
