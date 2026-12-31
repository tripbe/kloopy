/* SPDX-License-Identifier: GPL-2.0-or-later
 * Terminal protection; see pk_terminal.h. */
#include "pk_terminal.h"

#if PK_OPT_TERMINAL

#include "quantum.h"
#include "pk_events.h"

#define RIGHT_MODS 0x1000 /* the keycode's bit for right-hand modifiers */
#define HELD_KEYS 4

static uint32_t lease_start = 0;
static uint32_t lease_ms    = 0; /* 0 = off */
static uint16_t swap_from[PK_TERM_SWAPS], swap_to[PK_TERM_SWAPS];
static uint16_t blocked[PK_TERM_BLOCKS]; /* KC_NO = unused, as in swap_from */
static uint32_t last_told = 0;
static struct {
    uint16_t from; /* KC_NO = free */
    uint16_t to;
} held[HELD_KEYS];

static uint16_t be16(const uint8_t *p) {
    return (uint16_t)(p[0] << 8 | p[1]);
}

/* A key with a modifier: 0x01xx to 0x0Fxx, with the right-hand bit up to 0x1Fxx. */
static bool is_shortcut(uint16_t kc) {
    return kc >= 0x0100 && kc <= 0x1FFF && (kc & 0x0F00) && (kc & 0x00FF);
}

void pk_terminal_request(uint8_t *data) {
    uint8_t secs  = data[3] > PK_TERM_MAX_LEASE_S ? PK_TERM_MAX_LEASE_S : data[3];
    uint8_t swaps = data[4];
    bool    good  = swaps <= PK_TERM_SWAPS;
    for (uint8_t i = 0; good && i < swaps; i++) {
        uint16_t to = be16(&data[7 + i * 4]);
        good        = is_shortcut(be16(&data[5 + i * 4])) && to > KC_TRNS && to <= 0x1FFF;
    }
    lease_ms = good ? (uint32_t)secs * 1000 : 0;
    data[3]  = good ? secs : 0;
    if (lease_ms == 0) {
        return;
    }
    lease_start = timer_read32();
    for (uint8_t i = 0; i < PK_TERM_SWAPS; i++) {
        swap_from[i] = i < swaps ? be16(&data[5 + i * 4]) & ~RIGHT_MODS : KC_NO;
        swap_to[i]   = i < swaps ? be16(&data[7 + i * 4]) : KC_NO;
    }
    bool more = true;
    for (uint8_t i = 0; i < PK_TERM_BLOCKS; i++) {
        uint8_t  at = 5 + swaps * 4 + i * 2;
        uint16_t kc = more && at + 1 < 32 ? be16(&data[at]) : KC_NO;
        more        = is_shortcut(kc);
        blocked[i]  = more ? kc & ~RIGHT_MODS : KC_NO;
    }
}

uint16_t pk_terminal_key(uint16_t kc) {
    if (lease_ms == 0 || !is_shortcut(kc)) {
        return kc;
    }
    if (timer_elapsed32(lease_start) >= lease_ms) {
        lease_ms = 0;
        return kc;
    }
    uint16_t plain = kc & ~RIGHT_MODS;
    for (uint8_t i = 0; i < PK_TERM_SWAPS; i++) {
        if (swap_from[i] == plain) {
            return swap_to[i];
        }
    }
    for (uint8_t i = 0; i < PK_TERM_BLOCKS; i++) {
        if (blocked[i] == plain) {
            if (last_told == 0 || timer_elapsed32(last_told) >= PK_TERM_TELL_MS) {
                last_told = timer_read32() | 1; /* 0 = never */
                pk_events_held_back(i);
            }
            return KC_NO;
        }
    }
    return kc;
}

bool pk_terminal_process(uint16_t kc, bool pressed) {
    if (!is_shortcut(kc)) {
        return false;
    }
    if (!pressed) {
        for (uint8_t i = 0; i < HELD_KEYS; i++) {
            if (held[i].from == kc) {
                held[i].from = KC_NO;
                if (held[i].to != KC_NO) {
                    unregister_code16(held[i].to);
                }
                return true;
            }
        }
        return false;
    }
    uint16_t to = pk_terminal_key(kc);
    if (to == kc) {
        return false;
    }
    for (uint8_t i = 0; i < HELD_KEYS; i++) {
        if (held[i].from == KC_NO) {
            held[i].from = kc;
            held[i].to   = to;
            if (to != KC_NO) {
                register_code16(to);
            }
            return true;
        }
    }
    return true; /* more held at once than there are fingers for: nothing is sent */
}

#endif /* PK_OPT_TERMINAL */
