/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Memory report for the app's device monitor (VAL_SYSINFO, capability PK_CAP_SYSINFO).
 * RP2040 / ChibiOS: RAM0 holds .data, .bss and the free core memory; the main-loop
 * (process) and interrupt (main) stacks live in SCRATCH_X. ChibiOS's startup fills both
 * stacks with 0x55555555, so the untouched part at the bottom is the room never used.
 */
#include QMK_KEYBOARD_H

#include <ch.h>

#include "ploopy_kde.h"
#include "pk_taphold.h"

extern uint8_t __ram0_base__[], __bss_end__[];
extern uint8_t __main_stack_base__[], __main_stack_end__[];
extern uint8_t __process_stack_base__[], __process_stack_end__[];
extern uint8_t __ram0_size__[], __ram4_size__[], __ram5_size__[];

#define STACK_FILL 0x55555555UL

static uint32_t stack_untouched(const uint8_t *base, const uint8_t *end) {
    const uint32_t *p = (const uint32_t *)base;
    while ((const uint8_t *)p < end && *p == STACK_FILL) {
        p++;
    }
    return (uint32_t)((const uint8_t *)p - base);
}

static void put32(uint8_t *p, uint32_t v) {
    p[0] = v >> 24;
    p[1] = v >> 16;
    p[2] = v >> 8;
    p[3] = v;
}

static void put16(uint8_t *p, uint32_t v) {
    if (v > 0xFFFF) v = 0xFFFF;
    p[0] = v >> 8;
    p[1] = v;
}

void pk_sysinfo_get(uint8_t *data) {
    uint32_t ram_total = (uint32_t)__ram0_size__ + (uint32_t)__ram4_size__ + (uint32_t)__ram5_size__;
    put32(&data[3], ram_total);
    put32(&data[7], (uint32_t)(__bss_end__ - __ram0_base__)); /* .data + .bss */
    put32(&data[11], (uint32_t)chCoreGetStatusX());          /* free core memory */
    put16(&data[15], (uint32_t)(__main_stack_end__ - __main_stack_base__));
    put16(&data[17], stack_untouched(__main_stack_base__, __main_stack_end__));
    put16(&data[19], (uint32_t)(__process_stack_end__ - __process_stack_base__));
    put16(&data[21], stack_untouched(__process_stack_base__, __process_stack_end__));
    put32(&data[23], timer_read32()); /* uptime, ms */
    put16(&data[27], sizeof(pk_config_t) + pk_taphold_bytes_used());
    put16(&data[29], EECONFIG_USER_DATA_SIZE);
}
