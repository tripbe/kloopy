/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Which layer PKC_LAYER_UP/DOWN go to. Apart from the firmware's state, so that it can be
 * tested on the computer (kloopy/tests/firmware/test_layers.c); way_out.py does the same.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

/* The stops are the base layer (returned as 0) and the layers from `first` up that are in
 * `used` (a bit per layer); after the last one it goes round. A layer below `first` counts
 * as the base layer. */
static inline uint8_t pk_layer_next(uint8_t now, uint8_t first, uint8_t count, uint32_t used, bool up) {
    uint8_t stops = count - first + 1;
    uint8_t stop  = now < first ? 0 : now - first + 1;
    for (uint8_t i = 0; i < stops; i++) {
        stop = up ? (stop + 1) % stops : (stop + stops - 1) % stops;
        if (stop == 0) {
            return 0;
        }
        if (used & (1UL << (first + stop - 1))) {
            return first + stop - 1;
        }
    }
    return 0;
}
