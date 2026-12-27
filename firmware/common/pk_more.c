/* SPDX-License-Identifier: GPL-2.0-or-later
 * See pk_more.h. */
#include "ploopy_kde.h"
#include "pk_more.h"

#include <string.h>

#if PK_OPT_MORE_SETTINGS

pk_more_t pk_more;

void pk_more_save(void) {
    eeconfig_update_user_datablock(&pk_more, PK_MORE_OFFSET, sizeof(pk_more));
}

void pk_more_reset(void) {
    memset(&pk_more, 0, sizeof(pk_more));
    pk_more.magic            = PK_MORE_MAGIC;
    pk_more.dragact2_step    = 60;
    pk_more.dragact2_keys[0] = KC_BRIU;
    pk_more.dragact2_keys[1] = KC_BRID;
    pk_more.dragact2_keys[2] = KC_MPRV;
    pk_more.dragact2_keys[3] = KC_MNXT;
    pk_more_save();
}

void pk_more_load(void) {
    eeconfig_read_user_datablock(&pk_more, PK_MORE_OFFSET, sizeof(pk_more));
    if (pk_more.magic != PK_MORE_MAGIC) {
        pk_more_reset();
    }
}

void pk_more_get(uint8_t *data) {
    data[3] = pk_more.dragact2_step;
    data[4] = pk_more.dragact_pause[0];
    data[5] = pk_more.dragact_pause[1];
    data[6] = pk_more.gesture_layers;
    for (uint8_t i = 0; i < 4; i++) {
        data[7 + i * 2] = pk_more.dragact2_keys[i] >> 8;
        data[8 + i * 2] = pk_more.dragact2_keys[i] & 0xFF;
    }
}

void pk_more_set(const uint8_t *data) {
    pk_more.dragact2_step    = data[3] >= 5 ? data[3] : 5;
    pk_more.dragact_pause[0] = data[4];
    pk_more.dragact_pause[1] = data[5];
    pk_more.gesture_layers   = data[6] & 0xFE;
    for (uint8_t i = 0; i < 4; i++) {
        pk_more.dragact2_keys[i] = ((uint16_t)data[7 + i * 2] << 8) | data[8 + i * 2];
    }
}

#endif
