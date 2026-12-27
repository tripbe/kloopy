/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Guard for the app-requested bootloader jump (SAVE_OP_BOOTLOADER on channel 0x50).
 *
 * Any program running as the user can talk to the trackball's raw HID interface. Without
 * a guard it could reboot the trackball into the UF2 bootloader and flash its own firmware.
 * So the jump is a build option (PK_OPT_BOOTLOADER_JUMP, on by default), and when it is on
 * the request only *arms* a window: the user confirms by holding any trackball button for
 * PK_BOOT_HOLD_MS with the ball still. Normal clicks are shorter and drags move the ball,
 * so a program timing its request to the user's clicks can't get a confirmation. It reboots
 * once every button is let go, so that none is held when the new firmware starts. Every
 * press during the window is swallowed (never sent to the computer).
 *
 * Bootloader / reboot / clear-EEPROM keycodes in the (VIA-writable) keymap are ignored:
 * otherwise a program could put QK_BOOT on a button and wait for the next click.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#include "action.h"

#ifndef PK_OPT_BOOTLOADER_JUMP
#    define PK_OPT_BOOTLOADER_JUMP 1
#endif

#define PK_BOOT_WINDOW_MS 10000 /* time to start the confirming hold */
#define PK_BOOT_HOLD_MS 2000    /* hold length that confirms */
#define PK_BOOT_MOVE_COUNTS 30  /* ball movement during the hold that cancels it */
#define PK_BOOT_RELEASE_WAIT_MS 10000 /* confirmed, but the button is never let go: give up */

/* VAL_INFO data[24]: second capability byte (zero on older firmware) */
#define PK_CAP2_BOOT_JUMP 0x01    /* SAVE_OP_BOOTLOADER is accepted */
#define PK_CAP2_BOOT_CONFIRM 0x02 /* ... and needs the hold on the trackball */
#define PK_CAP2_VALID 0x80        /* this byte is reported (older firmware leaves 0) */

/* VAL_INFO data[25]: state of the confirmation window */
enum pk_boot_state {
    PK_BOOT_IDLE      = 0,
    PK_BOOT_ARMED     = 1, /* waiting for the hold */
    PK_BOOT_HOLDING   = 2, /* a button is held, ball still */
    PK_BOOT_CONFIRMED = 3, /* reboots as soon as every button is let go */
    PK_BOOT_TIMED_OUT = 4, /* window ended without a hold */
    PK_BOOT_DISABLED  = 5, /* request refused: built with PK_OPT_BOOTLOADER_JUMP 0 */
};

uint8_t pk_bootguard_caps(void);
uint8_t pk_bootguard_state(void);
void    pk_bootguard_request(void);
bool    pk_bootguard_process(uint16_t keycode, keyrecord_t *record); /* false = swallowed */
void    pk_bootguard_motion(int16_t x, int16_t y);
void    pk_bootguard_housekeeping(void);
void    pk_bootguard_cancel(void); /* keymap/macros/slots changed while the window was open */
