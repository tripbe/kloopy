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
    printf("%d failures\n", failures);
    return failures != 0;
}
