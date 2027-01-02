/* SPDX-License-Identifier: GPL-2.0-or-later
 * See pk_midi.h. */
#include "ploopy_kde.h"
#include "pk_midi.h"
#include "pk_more.h"

#include <string.h>

#if PK_OPT_MIDI
#    if !PK_OPT_MORE_SETTINGS
#        error "MIDI controls need the build option \"More settings memory\""
#    endif
#    include "qmk_midi.h"

_Static_assert(sizeof(pk_more.midi) == PK_MIDI_CONTROLS * PK_MIDI_SIZE, "the controls are part of the settings storage");

/* What is held, as it was when it was pressed; all zero = nothing */
static uint8_t held[PK_MIDI_CONTROLS][PK_MIDI_SIZE];

/* PK_MIDI_POSITION: where each knob stands, as -64..63 from the middle, so that a start at zero is the middle.
 * Not stored. The last one belongs to a control that is only being tested. */
static int8_t  position[PK_MIDI_CONTROLS + 1];
static uint8_t tested[PK_MIDI_SIZE];

static bool valid(const uint8_t *c) {
    uint8_t type = c[0] >> 4;
    if (c[1] > 127) {
        return false;
    }
    switch (type) {
        case PK_MIDI_KNOB:
            return c[2] >= 1 && c[2] <= PK_MIDI_MAX_STEP && c[3] >= PK_MIDI_REL_TWOS && c[3] <= PK_MIDI_POSITION;
        case PK_MIDI_NOTE:
            return c[2] >= 1 && c[2] <= 127 && c[3] == 0;
        case PK_MIDI_FIXED:
            return c[2] <= 127 && c[3] <= PK_MIDI_NO_RELEASE;
        default:
            return false;
    }
}

/* A stored control without the bits that say what the wheels do */
static const uint8_t *plain(uint8_t n) {
    static uint8_t c[PK_MIDI_SIZE];
    memcpy(c, pk_more.midi[n], PK_MIDI_SIZE);
    if (c[0] >> 4 == PK_MIDI_KNOB) {
        c[1] &= 0x7F;
        c[2] &= 0x3F;
        c[3] &= 0x07;
    }
    return c;
}

/* left << 4 | right, both XOR n; 0 for anything but a knob */
static uint8_t wheels_of(uint8_t n) {
    const uint8_t *c = pk_more.midi[n];
    if (c[0] >> 4 != PK_MIDI_KNOB) {
        return 0;
    }
    return (c[3] & 0xF8) | c[2] >> 6 << 1 | c[1] >> 7;
}

static void set_wheels(uint8_t n, uint8_t w) {
    uint8_t c[PK_MIDI_SIZE];
    memcpy(c, plain(n), PK_MIDI_SIZE);
    if (c[0] >> 4 == PK_MIDI_KNOB) {
        c[1] |= (w & 0x01) << 7;
        c[2] |= (w & 0x06) << 5;
        c[3] |= w & 0xF8;
        memcpy(pk_more.midi[n], c, PK_MIDI_SIZE);
    }
}

static void send_press(const uint8_t *c, bool down, int8_t *at) {
    uint8_t channel = c[0] & 0x0F;
    switch (c[0] >> 4) {
        case PK_MIDI_KNOB: {
            uint8_t value = c[2]; /* up is the same in both others */
            if (c[3] == PK_MIDI_POSITION) {
                int16_t to = *at + (down ? -c[2] : c[2]);
                *at        = to < -64 ? -64 : to > 63 ? 63 : to;
                value      = 64 + *at; /* at the end it is sent again: the program may stand elsewhere */
            } else if (c[3] == PK_MIDI_REL_OFFSET) {
                value = down ? 64 - c[2] : 64 + c[2];
            } else if (down) {
                value = c[3] == PK_MIDI_REL_SIGN ? 64 + c[2] : 128 - c[2];
            }
            midi_send_cc(&midi_device, channel, c[1], value);
            break;
        }
        case PK_MIDI_NOTE:
            midi_send_noteon(&midi_device, channel, c[1], c[2]);
            break;
        case PK_MIDI_FIXED:
            midi_send_cc(&midi_device, channel, c[1], c[2]);
            break;
    }
}

static void send_release(const uint8_t *c) {
    uint8_t type = c[0] >> 4;
    if (type == PK_MIDI_NOTE) {
        midi_send_noteoff(&midi_device, c[0] & 0x0F, c[1], 0);
    } else if (type == PK_MIDI_FIXED && c[3] != PK_MIDI_NO_RELEASE) {
        midi_send_cc(&midi_device, c[0] & 0x0F, c[1], c[3]);
    }
}

bool pk_midi_process(uint16_t kc, bool pressed) {
    if (kc < PKC_MIDI_FIRST || kc > PKC_MIDI_LAST) {
        return false;
    }
    uint8_t n    = (kc - PKC_MIDI_FIRST) / 2;
    bool    down = (kc - PKC_MIDI_FIRST) & 1;
    if (!pressed) {
        if (!down) {
            send_release(held[n]);
            memset(held[n], 0, PK_MIDI_SIZE);
        }
        return true;
    }
    const uint8_t *c = plain(n);
    if (!valid(c) || (down && c[0] >> 4 != PK_MIDI_KNOB)) {
        return true; /* empty, or a note has no "down" */
    }
    send_press(c, down, &position[n]);
    if (!down) {
        memcpy(held[n], c, PK_MIDI_SIZE);
    }
    return true;
}

bool pk_midi_is_knob(uint8_t n) {
    return n < PK_MIDI_CONTROLS && valid(plain(n)) && pk_more.midi[n][0] >> 4 == PK_MIDI_KNOB;
}

bool pk_midi_turn(uint8_t n, bool down) {
    if (!pk_midi_is_knob(n)) {
        return false;
    }
    send_press(plain(n), down, &position[n]);
    return true;
}

uint8_t pk_midi_wheel(uint8_t n, bool right) {
    if (!pk_midi_is_knob(n)) {
        return n;
    }
    uint8_t w  = wheels_of(n);
    uint8_t to = (right ? w & 0x0F : w >> 4) ^ n;
    return pk_midi_is_knob(to) ? to : n;
}

bool pk_midi_get(uint8_t *data) {
    if (data[3] == PK_MIDI_WHEELS) {
        for (uint8_t n = 0; n < PK_MIDI_CONTROLS; n++) {
            data[4 + n] = wheels_of(n);
        }
        return true;
    }
    if (data[3] >= PK_MIDI_CONTROLS / 4) {
        return false;
    }
    for (uint8_t i = 0; i < 4; i++) {
        memcpy(&data[4 + i * PK_MIDI_SIZE], plain(data[3] * 4 + i), PK_MIDI_SIZE);
    }
    return true;
}

bool pk_midi_set(const uint8_t *data) {
    if (data[3] == PK_MIDI_TEST) {
        if (!valid(&data[4]) || data[8] > PK_MIDI_TEST_RELEASE ||
            (data[8] == PK_MIDI_TEST_DOWN && data[4] >> 4 != PK_MIDI_KNOB)) {
            return false;
        }
        if (data[8] == PK_MIDI_TEST_RELEASE) {
            send_release(&data[4]);
        } else {
            uint8_t n = 0;
            while (n < PK_MIDI_CONTROLS && memcmp(plain(n), &data[4], PK_MIDI_SIZE) != 0) {
                n++;
            }
            if (n == PK_MIDI_CONTROLS && memcmp(tested, &data[4], PK_MIDI_SIZE) != 0) {
                memcpy(tested, &data[4], PK_MIDI_SIZE);
                position[n] = 0;
            }
            send_press(&data[4], data[8] == PK_MIDI_TEST_DOWN, &position[n]);
        }
        return true;
    }
    if (data[3] == PK_MIDI_WHEELS) {
        for (uint8_t n = 0; n < PK_MIDI_CONTROLS; n++) {
            set_wheels(n, data[4 + n]);
        }
        return true;
    }
    if (data[3] >= PK_MIDI_CONTROLS / 4) {
        return false;
    }
    for (uint8_t i = 0; i < 4; i++) {
        uint8_t        n = data[3] * 4 + i;
        uint8_t        w = wheels_of(n);
        const uint8_t *c = &data[4 + i * PK_MIDI_SIZE];
        if (memcmp(plain(n), c, PK_MIDI_SIZE) != 0) {
            position[n] = 0; /* another knob now */
        }
        if (valid(c)) { /* as it is sent: the wheels' bits are no part of it */
            memcpy(pk_more.midi[n], c, PK_MIDI_SIZE);
            set_wheels(n, w);
        } else {
            memset(pk_more.midi[n], 0, PK_MIDI_SIZE);
        }
    }
    return true;
}

void pk_midi_clean(void) {
    for (uint8_t i = 0; i < PK_MIDI_CONTROLS; i++) {
        if (!valid(plain(i))) {
            memset(pk_more.midi[i], 0, PK_MIDI_SIZE);
        }
    }
}

#endif
