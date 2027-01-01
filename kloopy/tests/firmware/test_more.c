/* Host tests for pk_more.c: the part of the settings block behind byte 288. */
#include <stdio.h>

#include "ploopy_kde.h"

uint32_t       fake_now = 0;
static uint8_t ee[512];
void eeconfig_read_user_datablock(void *data, uint32_t offset, uint32_t size) { memcpy(data, ee + offset, size); }
void eeconfig_update_user_datablock(const void *data, uint32_t offset, uint32_t size) { memcpy(ee + offset, data, size); }

static int failures = 0;
#define CHECK(c) do { if (!(c)) { failures++; printf("FAIL line %d: %s\n", __LINE__, #c); } } while (0)

int main(void) {
    /* leftovers of VIA's area behind the old block: defaults, and nothing before 288 touched */
    for (int i = 0; i < 512; i++) ee[i] = (uint8_t)(i * 7 + 1);
    pk_more_load();
    CHECK(pk_more.dragact2_step == 60 && pk_more.gesture_layers == 0);
    CHECK(pk_more.dragact_pause[0] == 0 && pk_more.dragact2_keys[0] == KC_BRIU);
    for (int i = 0; i < 288; i++) CHECK(ee[i] == (uint8_t)(i * 7 + 1));
    for (int i = 304; i < 512; i++) CHECK(ee[i] == 0); /* reserved bytes are zero for later firmware */

    uint8_t set[32] = {0x07, 0x50, 0x51, 90, 30, 5, 0xFF, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08};
    pk_more_set(set);
    CHECK(pk_more.gesture_layers == 0xFE); /* never layer 0 */
    CHECK(pk_more.dragact2_keys[1] == 0x0304);
    pk_more_save();
    memset(&pk_more, 0, sizeof(pk_more));
    pk_more_load();
    uint8_t get[32] = {0};
    pk_more_get(get);
    set[6] = 0xFE;
    CHECK(memcmp(get + 3, set + 3, 12) == 0);
    set[3] = 1;
    pk_more_set(set);
    CHECK(pk_more.dragact2_step == 5);

    /* long flicks: off and empty at first, also with the zeros of the first firmware with this part */
    uint8_t l[32] = {0x08, 0x50, 0x52, 0xFF};
    CHECK(pk_long_get(l) && l[4] == 0 && l[5] == 0 && l[6] == PK_LONG_DEFAULT);
    l[4] = 0xFF; l[5] = 0; l[6] = 10;
    CHECK(pk_long_set(l) && pk_more.long_flags == 1 && pk_more.long_limit == PK_LONG_MIN);
    uint8_t keys[32] = {0x07, 0x50, 0x52, 7, 0x12, 0x34, 0x00, 0x01};
    keys[18] = 0x56; keys[19] = 0x78;
    CHECK(pk_long_set(keys));
    CHECK(pk_more.long_keys[7][0] == 0x1234 && pk_more.long_keys[7][1] == 0 && pk_more.long_keys[7][7] == 0x5678);
    pk_more_save();
    pk_more_load();
    uint8_t back[32] = {0x08, 0x50, 0x52, 7};
    CHECK(pk_long_get(back) && back[4] == 0x12 && back[19] == 0x78);
    back[3] = 8;
    CHECK(!pk_long_get(back) && !pk_long_set(back));
    for (int i = 288 + 212; i < 512; i++) CHECK(ee[i] == 0);
    printf("%d failures\n", failures);
    return failures != 0;
}
