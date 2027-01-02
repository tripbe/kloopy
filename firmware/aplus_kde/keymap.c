/* Copyright 2023-2026 Colin Lam (Ploopy Corporation)
 * Copyright 2020 Christopher Courtney, aka Drashna Jael're (@drashna)
 * Copyright 2026 Ploopy A+ KDE Configurator Custom Firmware
 *
 * Ploopy A+ device layer on top of firmware/common/ploopy_kde.c: keymaps,
 * TMAG5273 magnetic scroll wheels, handedness mirror layer and A+ keycodes.
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include QMK_KEYBOARD_H

#include <stdlib.h>
#include "ploopy_kde.h"
#include "pk_taphold.h"
#include "pk_events.h"
#include "tmag5273wheel.h" /* keyboards/ploopyco/common, on VPATH via aplus/post_rules.mk */

/* L0 right-handed, L1 left-handed mirror and L2 control layer are required */
_Static_assert(PK_OPT_LAYER_COUNT >= 3, "The A+ keymap needs at least 3 layers");

#ifdef RGBLIGHT_ENABLE
#    include "rgblight.h"
#endif

enum {
    LAYER_NAV_RIGHT_HANDED = 0,
    LAYER_NAV_LEFT_HANDED  = 1,
    LAYER_CONTROL          = 2
};

/* Gestures per layer (config.h): PK_KEYS takes the buttons in LAYOUT order, then the 8
 * gesture cells, and puts them in matrix order like QMK's LAYOUT (info.json: the 5th entry
 * is matrix column 0). Without the option it is LAYOUT itself and the cells are dropped.
 * Layer 0 holds the default gestures; the left-handed layer 1 sits on top of it, so its
 * transparent cells give the same gestures. */
#if PK_OPT_LAYER_GESTURES
#    define PK_KEYS(k0B, k0C, k0D, k0E, k0A, k0F, k0G, k0H, ...) \
        { { k0A, k0B, k0C, k0D, k0E, k0F, k0G, k0H, __VA_ARGS__ } }
#else
#    define PK_KEYS(k0B, k0C, k0D, k0E, k0A, k0F, k0G, k0H, ...) LAYOUT(k0B, k0C, k0D, k0E, k0A, k0F, k0G, k0H)
#endif

const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [LAYER_NAV_RIGHT_HANDED] = PK_KEYS(
        MS_BTN4, MS_BTN5, PKC_DRAG_SCROLL, MS_BTN2,
        MS_BTN1, MS_BTN3,
        PKC_GESTURE, TG(LAYER_CONTROL),
        PK_GESTURE_CELLS_DEFAULT
    ),
    /* a normal, empty layer; the base layer only with the older HW_FLAG_LEFT_HANDED. For the left
     * hand, Kloopy mirrors the button map instead. */
    [LAYER_NAV_LEFT_HANDED] = PK_KEYS(_______, _______, _______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
    [LAYER_CONTROL] = PK_KEYS(
        PKC_BLINKY_DPI_CONFIG, PKC_ADJUST_LED_BRIGHTNESS, PKC_TGL_VERT_SCRL, PKC_TGL_HORIZ_SCRL,
        XXXXXXX, PKC_TGL_DRAG_SCRL,
        TG(LAYER_CONTROL), TG(LAYER_CONTROL),
        PK_GESTURE_CELLS_TRNS
    ),
    /* layers 3.. exist only up to the build-time layer count (Build & Flash dialog) */
#if PK_OPT_LAYER_COUNT > 3
    [3] = PK_KEYS(_______, _______, _______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 4
    [4] = PK_KEYS(_______, _______, _______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 5
    [5] = PK_KEYS(_______, _______, _______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 6
    [6] = PK_KEYS(_______, _______, _______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
#if PK_OPT_LAYER_COUNT > 7
    [7] = PK_KEYS(_______, _______, _______, _______, _______, _______, _______, _______, PK_GESTURE_CELLS_TRNS),
#endif
};

/* Wheel state */
static uint16_t leftwheel_deadzone_center   = 0;
static uint16_t rightwheel_deadzone_center  = 0;
static uint16_t leftwheel_current_position  = 0;
static uint16_t rightwheel_current_position = 0;
static uint32_t last_scroll_time            = 0;
static uint32_t leftwheel_timeout           = 0;
static uint32_t rightwheel_timeout          = 0;
static int32_t  leftwheel_tick_acc          = 0;
static int32_t  rightwheel_tick_acc         = 0;

/* =========================================================================
 * Device hooks
 * ========================================================================= */

void pk_device_set_defaults(pk_config_t *cfg) {
    cfg->vert_speed_div    = TMAG5273_VERTICAL_WHEEL_SPEED_DIV;
    cfg->horiz_speed_div   = TMAG5273_HORIZONAL_WHEEL_SPEED_DIV;
    cfg->keycode_tick_size = TMAG5273_HORIZ_SCROLL_TICK_SIZE;
    cfg->volume_tick_size  = TMAG5273_VOLUME_SCROLL_TICK_SIZE;
    cfg->deadzone          = TMAG5273_WHEEL_DEADZONE;

    cfg->wheel_layers[0].left_mode  = WHEEL_MODE_VERT_SCROLL;
    cfg->wheel_layers[0].right_mode = WHEEL_MODE_HORIZ_SCROLL;
    cfg->wheel_layers[1].left_mode  = WHEEL_MODE_INHERIT;
    cfg->wheel_layers[1].right_mode = WHEEL_MODE_INHERIT;
    cfg->wheel_layers[2].left_mode  = WHEEL_MODE_VOLUME;
    cfg->wheel_layers[2].right_mode = WHEEL_MODE_VOLUME;
    for (uint8_t i = 3; i < 8; i++) {
        cfg->wheel_layers[i].left_mode  = WHEEL_MODE_INHERIT;
        cfg->wheel_layers[i].right_mode = WHEEL_MODE_INHERIT;
    }
}

uint8_t pk_device_first_layer(void) {
    return (ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) ? LAYER_NAV_LEFT_HANDED + 1 : 1;
}

/* Sync handedness base layer. Without the flag layer 1 is a normal layer: only take it away when the
 * flag has just been cleared, not whenever a setting changes while the user is on it. */
void pk_device_apply_runtime(void) {
    static bool is_base = false;
    bool        left    = (ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) != 0;
    if (left) {
        layer_on(LAYER_NAV_LEFT_HANDED);
    } else if (is_base) {
        layer_off(LAYER_NAV_LEFT_HANDED);
    }
    is_base = left;
}

void keyboard_pre_init_user(void) {
    gpio_set_pin_output_push_pull(TMAG5273_D0_PWR_PIN);
    gpio_set_pin_output_push_pull(TMAG5273_D1_PWR_PIN);
    gpio_write_pin_low(TMAG5273_D0_PWR_PIN);
    gpio_write_pin_low(TMAG5273_D1_PWR_PIN);
}

void pk_device_post_init(void) {
    /* Start up both magnetic scroll wheels */
    tmag5273_init();

    gpio_write_pin_high(TMAG5273_D0_PWR_PIN);
    wait_us(370);
    tmag5273_init_device(TMAG5273_D0_I2C_ADDRESS);
    wait_ms(20);
    leftwheel_current_position = tmag5273_get_angle(TMAG5273_D0_I2C_ADDRESS);
    leftwheel_deadzone_center  = leftwheel_current_position;

    gpio_write_pin_high(TMAG5273_D1_PWR_PIN);
    wait_us(370);
    tmag5273_init_device(TMAG5273_D1_I2C_ADDRESS);
    wait_ms(20);
    rightwheel_current_position = tmag5273_get_angle(TMAG5273_D1_I2C_ADDRESS);
    rightwheel_deadzone_center  = rightwheel_current_position;

    /* Enable RGB driver in static mode */
    rgblight_enable_noeeprom();
    rgblight_mode_noeeprom(RGBLIGHT_MODE_STATIC_LIGHT);
}

bool pk_device_process_record(uint16_t keycode, keyrecord_t *record) {
    switch (keycode) {
        case PKC_TGL_MIRROR:
            if (record->event.pressed) {
                ext_cfg.hw_flags ^= HW_FLAG_LEFT_HANDED;
                pk_save_config();
                pk_apply_runtime_config();
                pk_trigger_blink((ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) ? 1 : 2);
            }
            return false;

        case PKC_TGL_VERT_SCRL:
            if (record->event.pressed) {
                bool     lefty = (ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) != 0;
                uint8_t *m     = lefty ? &ext_cfg.wheel_layers[1].right_mode : &ext_cfg.wheel_layers[0].left_mode;
                *m             = (*m == WHEEL_MODE_VERT_ARROWS) ? WHEEL_MODE_VERT_SCROLL : WHEEL_MODE_VERT_ARROWS;
                pk_save_config();
                pk_trigger_blink((*m == WHEEL_MODE_VERT_ARROWS) ? 1 : 2);
            }
            return false;

        case PKC_TGL_HORIZ_SCRL:
            if (record->event.pressed) {
                bool     lefty = (ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) != 0;
                uint8_t *m     = lefty ? &ext_cfg.wheel_layers[1].left_mode : &ext_cfg.wheel_layers[0].right_mode;
                *m             = (*m == WHEEL_MODE_HORIZ_ARROWS) ? WHEEL_MODE_HORIZ_SCROLL : WHEEL_MODE_HORIZ_ARROWS;
                pk_save_config();
                pk_trigger_blink((*m == WHEEL_MODE_HORIZ_ARROWS) ? 1 : 2);
            }
            return false;

        case PKC_ADJUST_LED_BRIGHTNESS:
            if (record->event.pressed) {
                uint16_t next          = (uint16_t)ext_cfg.led_brightness + 63;
                ext_cfg.led_brightness = (next > 255) ? 0 : (uint8_t)next;
                if (ext_cfg.led_brightness > 248) ext_cfg.led_brightness = 252;
                pk_save_config();
                pk_refresh_leds();
            }
            return false;

        default:
            return true;
    }
}

/* =========================================================================
 * TMAG5273 Magnetic Scroll Wheels
 * ========================================================================= */

/* Wheel units for one classic notch in stepped mode. The USB descriptor always
 * advertises the hi-res Resolution Multiplier (120); Linux and Windows honour it and
 * read 1 unit as 1/120 notch, so a stepped tick must send the full 120. macOS ignores
 * the multiplier, and for an unknown host we keep the stock behaviour of 1 unit. */
static int16_t stepped_notch_units(void) {
#ifndef POINTING_DEVICE_HIRES_SCROLL_ENABLE
    return 1; /* hi-res disabled at build time: the host reads plain notches */
#endif
    os_variant_t os = detected_host_os();
    if (os == OS_LINUX || os == OS_WINDOWS) {
#ifdef POINTING_DEVICE_HIRES_SCROLL_ENABLE
        return (int16_t)pointing_device_get_hires_scroll_resolution();
#endif
    }
    return 1;
}

static bool use_hires_scroll(void) {
#ifndef POINTING_DEVICE_HIRES_SCROLL_ENABLE
    return false; /* hi-res disabled at build time */
#endif
    uint8_t mode = (ext_cfg.wheel_flags >> 3) & 0x03;
    if (mode == 1) return true;
    if (mode == 2) return false;
    os_variant_t os = detected_host_os();
    return (os == OS_WINDOWS || os == OS_LINUX);
}

/* Accumulate wheel movement and emit at most one detent-like step per poll.
 * The leftover past the step is kept (instead of being zeroed) so step spacing
 * stays even; it is capped at one step so a fast spin can't queue a long burst. */
static int8_t tick_step(int16_t delta, int32_t step, int32_t *acc) {
    if (step < 1) step = 1;
    *acc += delta;
    int8_t dir = 0;
    if (*acc >= step) {
        *acc -= step;
        dir = 1;
    } else if (*acc <= -step) {
        *acc += step;
        dir = -1;
    }
    if (*acc >= step) *acc = step - 1;
    if (*acc <= -step) *acc = -(step - 1);
    return dir;
}

/* Hi-res scroll: divide by the speed divisor, carrying the remainder to the next
 * poll so slow turns still scroll. */
static int16_t hires_scroll_step(int16_t delta, uint8_t div, int32_t *acc) {
    if (div < 1) div = 1;
    *acc += delta;
    int32_t out = *acc / div; /* truncates toward zero, so the remainder keeps its sign */
    *acc -= out * div;
    return (int16_t)out;
}

static void execute_wheel_action(
    uint8_t         mode,
    uint16_t        cw_kc,
    uint16_t        ccw_kc,
    int16_t         delta,
    int16_t         dz_dist,
    int32_t        *tick_acc,
    report_mouse_t *mouse_report
) {
    if (mode == WHEEL_MODE_DISABLED || delta == 0) {
        return;
    }

    int16_t dz_gate = (int16_t)ext_cfg.deadzone - 10;
    if (dz_gate < 20) dz_gate = 20;
    bool outside_dz = (dz_dist > dz_gate) || (dz_dist < -dz_gate);

    switch (mode) {
        case WHEEL_MODE_VERT_SCROLL:
            if (use_hires_scroll()) {
                if (outside_dz) {
                    mouse_report->v -= hires_scroll_step(delta, ext_cfg.vert_speed_div, tick_acc);
                }
            } else {
                mouse_report->v -= tick_step(delta, TMAG5273_LOWRES_TICK_SIZE, tick_acc) * stepped_notch_units();
            }
            break;

        case WHEEL_MODE_HORIZ_SCROLL:
            if (use_hires_scroll()) {
                if (outside_dz) {
                    mouse_report->h += hires_scroll_step(delta, ext_cfg.horiz_speed_div, tick_acc);
                }
            } else {
                mouse_report->h += tick_step(delta, TMAG5273_LOWRES_TICK_SIZE, tick_acc) * stepped_notch_units();
            }
            break;

        case WHEEL_MODE_VERT_ARROWS: {
            int8_t dir = tick_step(delta, ext_cfg.keycode_tick_size, tick_acc);
            if (dir > 0) {
                tap_code(KC_DOWN);
            } else if (dir < 0) {
                tap_code(KC_UP);
            }
            break;
        }

        case WHEEL_MODE_HORIZ_ARROWS: {
            int8_t dir = tick_step(delta, ext_cfg.keycode_tick_size, tick_acc);
            if (dir > 0) {
                tap_code(KC_RGHT);
            } else if (dir < 0) {
                tap_code(KC_LEFT);
            }
            break;
        }

        case WHEEL_MODE_VOLUME: {
            int8_t dir = tick_step(delta, ext_cfg.volume_tick_size, tick_acc);
            if (dir > 0) {
                tap_code(KC_VOLU);
            } else if (dir < 0) {
                tap_code(KC_VOLD);
            }
            break;
        }

        case WHEEL_MODE_CUSTOM_KEYS: {
            int8_t dir = tick_step(delta, ext_cfg.keycode_tick_size, tick_acc);
            if (dir != 0) pk_events_wheel(); /* so a layer change can be told apart */
            if (dir > 0) {
                if (cw_kc != KC_NO) pk_tap_action(cw_kc);
            } else if (dir < 0) {
                if (ccw_kc != KC_NO) pk_tap_action(ccw_kc);
            }
            break;
        }

        default:
            break;
    }
}

report_mouse_t pk_device_pointing_task(report_mouse_t mouse_report) {
    /* 3. TMAG5273 Magnetic Scroll Wheels (polled every 10ms) */
    if (timer_elapsed32(last_scroll_time) > 10) {
        uint16_t lw_raw = tmag5273_get_angle(TMAG5273_D0_I2C_ADDRESS);
        uint16_t rw_raw = tmag5273_get_angle(TMAG5273_D1_I2C_ADDRESS);

        int16_t lw_dz = calculate_deadzone_distance(lw_raw, &leftwheel_deadzone_center);
        int16_t rw_dz = calculate_deadzone_distance(rw_raw, &rightwheel_deadzone_center);

        int16_t lw_delta           = calculate_wheel_delta(lw_raw, leftwheel_current_position);
        leftwheel_current_position = lw_raw;

        int16_t rw_delta            = calculate_wheel_delta(rw_raw, rightwheel_current_position);
        rightwheel_current_position = rw_raw;

        uint32_t dt = timer_elapsed32(last_scroll_time);
        last_scroll_time = timer_read32();

        if (abs(lw_delta) > 2) {
            pk_taphold_used(); /* any wheel mode (scroll, volume, keys) counts as use */
            leftwheel_timeout   = 0;
            last_activity_timer = last_scroll_time;
        } else if (leftwheel_timeout < TMAG5273_DEADZONE_PROTECTOR_TIMEOUT) {
            leftwheel_timeout += dt;
        }

        if (abs(rw_delta) > 2) {
            pk_taphold_used();
            rightwheel_timeout  = 0;
            last_activity_timer = last_scroll_time;
        } else if (rightwheel_timeout < TMAG5273_DEADZONE_PROTECTOR_TIMEOUT) {
            rightwheel_timeout += dt;
        }

        if (leftwheel_timeout >= TMAG5273_DEADZONE_PROTECTOR_TIMEOUT &&
            leftwheel_timeout < TMAG5273_DEADZONE_PROTECTOR_TIMEOUT * 2) {
            leftwheel_deadzone_center = leftwheel_current_position;
            leftwheel_timeout         = TMAG5273_DEADZONE_PROTECTOR_TIMEOUT * 4;
        }
        if (rightwheel_timeout >= TMAG5273_DEADZONE_PROTECTOR_TIMEOUT &&
            rightwheel_timeout < TMAG5273_DEADZONE_PROTECTOR_TIMEOUT * 2) {
            rightwheel_deadzone_center = rightwheel_current_position;
            rightwheel_timeout         = TMAG5273_DEADZONE_PROTECTOR_TIMEOUT * 4;
        }

        /* Apply optional per-wheel direction inversion */
        if (ext_cfg.wheel_flags & 0x01) lw_delta = -lw_delta;
        if (ext_cfg.wheel_flags & 0x02) rw_delta = -rw_delta;

        /* Suppress scroll while wheel button is physically held down */
        bool suppress = (ext_cfg.wheel_flags & 0x04) != 0;
        bool lw_muted = suppress && matrix_is_on(0, 6);
        bool rw_muted = suppress && matrix_is_on(0, 7);

        uint8_t top_layer  = get_highest_layer(layer_state);
        if (top_layer > 7) top_layer = 0;
        uint8_t base_layer = (ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) ? LAYER_NAV_LEFT_HANDED : LAYER_NAV_RIGHT_HANDED;

        uint8_t  l_mode = ext_cfg.wheel_layers[top_layer].left_mode;
        uint16_t l_cw   = ext_cfg.wheel_layers[top_layer].left_cw;
        uint16_t l_ccw  = ext_cfg.wheel_layers[top_layer].left_ccw;
        if (l_mode == WHEEL_MODE_INHERIT) {
            l_mode = ext_cfg.wheel_layers[base_layer].left_mode;
            l_cw   = ext_cfg.wheel_layers[base_layer].left_cw;
            l_ccw  = ext_cfg.wheel_layers[base_layer].left_ccw;
        }

        uint8_t  r_mode = ext_cfg.wheel_layers[top_layer].right_mode;
        uint16_t r_cw   = ext_cfg.wheel_layers[top_layer].right_cw;
        uint16_t r_ccw  = ext_cfg.wheel_layers[top_layer].right_ccw;
        if (r_mode == WHEEL_MODE_INHERIT) {
            r_mode = ext_cfg.wheel_layers[base_layer].right_mode;
            r_cw   = ext_cfg.wheel_layers[base_layer].right_cw;
            r_ccw  = ext_cfg.wheel_layers[base_layer].right_ccw;
        }

        pk_ball_wheel(false, &l_mode, &l_cw, &l_ccw);
        pk_ball_wheel(true, &r_mode, &r_cw, &r_ccw);

        if (!lw_muted) {
            execute_wheel_action(l_mode, l_cw, l_ccw, lw_delta, lw_dz, &leftwheel_tick_acc, &mouse_report);
        }
        if (!rw_muted) {
            execute_wheel_action(r_mode, r_cw, r_ccw, rw_delta, rw_dz, &rightwheel_tick_acc, &mouse_report);
        }
    }

    return mouse_report;
}
