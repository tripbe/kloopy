/* SPDX-License-Identifier: GPL-2.0-or-later
 * Shaking the ball back and forth toggles drag scroll (DS2_FLAG_WIGGLE_TOGGLE). */
#include "ploopy_kde.h"

#include "pk_core.h"

/* Wiggle gesture: shake the ball back and forth a few times to toggle drag scroll.
 * Useful on button-less setups (Nano 2). Left-right, up-down and diagonal shakes all
 * count: each axis is tracked on its own. A "flip" is a direction change after at
 * least WIGGLE_AMPLITUDE counts; WIGGLE_FLIPS flips on one axis, each within
 * WIGGLE_GAP_MS of the previous one, toggle drag scroll. */
#ifndef WIGGLE_AMPLITUDE
#    define WIGGLE_AMPLITUDE 25
#endif
#ifndef WIGGLE_FLIPS
#    define WIGGLE_FLIPS 5
#endif
#ifndef WIGGLE_GAP_MS
#    define WIGGLE_GAP_MS 300
#endif
#ifndef WIGGLE_COOLDOWN_MS
#    define WIGGLE_COOLDOWN_MS 400
#endif

typedef struct {
    int16_t  acc;       /* travel against the current direction */
    int8_t   dir;       /* current stroke direction, 0 = none yet */
    uint8_t  flips;
    uint32_t last_flip;
} pk_wiggle_axis_t;

static pk_wiggle_axis_t wiggle_x, wiggle_y;

/* Feed one axis; true when this axis completed a wiggle. */
static bool pk_wiggle_axis(pk_wiggle_axis_t *a, int16_t v) {
    if (a->flips && timer_elapsed32(a->last_flip) > WIGGLE_GAP_MS) {
        a->flips = 0;
        a->dir   = 0;
        a->acc   = 0;
    }
    if (v == 0) {
        return false;
    }
    /* Movement that keeps going the same way restarts acc, so each reversal only
     * needs WIGGLE_AMPLITUDE counts however long the previous stroke was. */
    if (a->dir != 0 && (v > 0) == (a->dir > 0)) {
        a->acc = 0;
        return false;
    }
    a->acc += v;
    int8_t new_dir = a->acc >= WIGGLE_AMPLITUDE ? 1 : (a->acc <= -WIGGLE_AMPLITUDE ? -1 : 0);
    if (new_dir == 0 || new_dir == a->dir) {
        return false;
    }
    if (a->dir != 0) {
        a->flips++;
    }
    a->dir       = new_dir;
    a->acc       = 0;
    a->last_flip = timer_read32();
    return a->flips >= WIGGLE_FLIPS;
}

void pk_wiggle_detect(int16_t x, int16_t y) {
    static uint32_t cooldown = 0;
    static bool     cooling  = false;

    if (cooling) {
        /* After a toggle, wait until the ball has been still for
         * WIGGLE_COOLDOWN_MS, so one long shake can't toggle twice. */
        if (timer_elapsed32(cooldown) < WIGGLE_COOLDOWN_MS) {
            cooldown = timer_read32();
            return;
        }
        cooling = false;
    }
    bool hit_x = pk_wiggle_axis(&wiggle_x, x);
    bool hit_y = pk_wiggle_axis(&wiggle_y, y);
    if (hit_x || hit_y) {
        memset(&wiggle_x, 0, sizeof(wiggle_x));
        memset(&wiggle_y, 0, sizeof(wiggle_y));
        cooling  = true;
        cooldown = timer_read32();
        pk_ds_key_set(!pk_ds_key_is_on());
        pk_trigger_blink(pk_ds_key_is_on() ? 1 : 2);
    }
}
