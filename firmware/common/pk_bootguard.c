/* SPDX-License-Identifier: GPL-2.0-or-later
 * Bootloader jump guard; see pk_bootguard.h. */
#include "pk_bootguard.h"

#include <stdlib.h>

#include "quantum.h"
#include "ploopy_kde.h"
#include "pk_taphold.h"

/* no button down for this long before rebooting; also lets the HID reply leave */
#define PK_BOOT_RELEASED_MS 100

static uint8_t  boot_state   = PK_BOOT_IDLE;
static uint32_t window_timer = 0;
static uint32_t hold_timer   = 0;
static uint32_t blink_timer  = 0;
static int32_t  hold_move    = 0;
/* matrix positions pressed during the window: their releases are swallowed too, while a
 * button held from before the window still gets its release (no stuck clicks) */
static uint32_t swallowed = 0;

uint8_t pk_bootguard_caps(void) {
#if PK_OPT_BOOTLOADER_JUMP
    return PK_CAP2_VALID | PK_CAP2_BOOT_JUMP | PK_CAP2_BOOT_CONFIRM;
#else
    return PK_CAP2_VALID;
#endif
}

uint8_t pk_bootguard_state(void) {
    return boot_state;
}

void pk_bootguard_request(void) {
#if PK_OPT_BOOTLOADER_JUMP
    if (boot_state == PK_BOOT_CONFIRMED) {
        return;
    }
    boot_state   = PK_BOOT_ARMED;
    window_timer = timer_read32();
    blink_timer  = window_timer;
    hold_move    = 0;
    pk_trigger_blink(2);
#else
    boot_state = PK_BOOT_DISABLED;
#endif
}

static bool window_open(void) {
    return boot_state == PK_BOOT_ARMED || boot_state == PK_BOOT_HOLDING;
}

static uint32_t key_bit(keyrecord_t *record) {
    uint8_t idx = record->event.key.row * MATRIX_COLS + record->event.key.col;
    return idx < 32 ? (1UL << idx) : 0;
}

static bool is_boot_keycode(uint16_t keycode) {
    switch (keycode) {
        case QK_BOOTLOADER:
        case QK_REBOOT:
        case QK_CLEAR_EEPROM:
        case QK_MAKE:
            return true;
        default:
            return false;
    }
}

bool pk_bootguard_process(uint16_t keycode, keyrecord_t *record) {
    if (is_boot_keycode(keycode)) {
        return false; /* see pk_bootguard.h: never from the keymap */
    }
    if (pk_taphold_is_dispatching()) {
        return true; /* a tap/hold slot's synthetic event is not a button press */
    }
    uint32_t bit = key_bit(record);
    if ((window_open() || boot_state == PK_BOOT_CONFIRMED) && record->event.pressed) {
        swallowed |= bit;
        if (boot_state == PK_BOOT_ARMED) {
            boot_state = PK_BOOT_HOLDING;
            hold_timer = timer_read32();
            hold_move  = 0;
        }
        return false;
    }
    if (!record->event.pressed && (swallowed & bit)) {
        swallowed &= ~bit;
        if (boot_state == PK_BOOT_HOLDING && !swallowed) {
            boot_state = PK_BOOT_ARMED; /* let go too early: wait for another hold */
        }
        return false;
    }
    return true;
}

void pk_bootguard_motion(int16_t x, int16_t y) {
    if (boot_state != PK_BOOT_HOLDING) {
        return;
    }
    hold_move += abs(x) + abs(y);
    if (hold_move > PK_BOOT_MOVE_COUNTS) {
        boot_state = PK_BOOT_ARMED; /* moved: needs a fresh press (releases stay swallowed) */
        hold_move  = 0;
    }
}

void pk_bootguard_cancel(void) {
    if (window_open() || boot_state == PK_BOOT_CONFIRMED) {
        boot_state = PK_BOOT_TIMED_OUT;
    }
}

/* Is any button pressed during the window still physically down? */
static bool swallowed_still_down(void) {
    for (uint8_t idx = 0; idx < 32 && idx < MATRIX_ROWS * MATRIX_COLS; idx++) {
        if ((swallowed & (1UL << idx)) && matrix_is_on(idx / MATRIX_COLS, idx % MATRIX_COLS)) {
            return true;
        }
    }
    return false;
}

static bool any_button_down(void) {
    for (uint8_t row = 0; row < MATRIX_ROWS; row++) {
        for (uint8_t col = 0; col < MATRIX_COLS; col++) {
            if (matrix_is_on(row, col)) {
                return true;
            }
        }
    }
    return false;
}

void pk_bootguard_housekeeping(void) {
    static uint32_t confirm_timer  = 0;
    static uint32_t released_timer = 0;
    switch (boot_state) {
        case PK_BOOT_ARMED:
            if (timer_elapsed32(window_timer) >= PK_BOOT_WINDOW_MS) {
                boot_state = PK_BOOT_TIMED_OUT;
                return;
            }
            break;
        case PK_BOOT_HOLDING:
            if (timer_elapsed32(window_timer) >= PK_BOOT_WINDOW_MS + PK_BOOT_HOLD_MS) {
                boot_state = PK_BOOT_TIMED_OUT; /* overall deadline, also while holding */
                return;
            }
            if (!swallowed_still_down()) {
                boot_state = PK_BOOT_ARMED; /* no button really held (missed release) */
                swallowed  = 0;
                break;
            }
            if (timer_elapsed32(hold_timer) >= PK_BOOT_HOLD_MS) {
                boot_state     = PK_BOOT_CONFIRMED;
                confirm_timer  = timer_read32();
                released_timer = confirm_timer;
                return;
            }
            break;
        case PK_BOOT_CONFIRMED:
            /* Not while a button is down: flashing takes a second or two, and QMK's bootmagic
             * erases all settings and starts the bootloader again if its button (the Nano 2's
             * only one) is still held when the new firmware starts. */
            if (any_button_down()) {
                released_timer = timer_read32();
                if (timer_elapsed32(confirm_timer) >= PK_BOOT_RELEASE_WAIT_MS) {
                    boot_state = PK_BOOT_TIMED_OUT; /* a stuck button */
                }
            } else if (timer_elapsed32(released_timer) >= PK_BOOT_RELEASED_MS) {
                reset_keyboard();
            }
            return;
        default:
            return;
    }
    if (timer_elapsed32(blink_timer) >= 1000) { /* keep blinking while waiting (LED models) */
        blink_timer = timer_read32();
        pk_trigger_blink(2);
    }
}
