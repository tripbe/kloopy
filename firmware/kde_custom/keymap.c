/* Copyright 2023-2026 Colin Lam (Ploopy Corporation)
 * Copyright 2020 Christopher Courtney, aka Drashna Jael're (@drashna)
 * Copyright 2026 Ploopy A+ KDE Configurator Custom Firmware
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include QMK_KEYBOARD_H

#include <math.h>
#include <string.h>
#include "rgblight.h"
#include "via.h"
#include "printf.h"

#include "tmag5273wheel.h" /* keyboards/ploopyco/common, on VPATH via aplus/post_rules.mk */
#include "pointing_device_gestures.h"
#include "pointing_device_accel.h"

/* =========================================================================
 * VIA Custom Channel 0x50 Constants & Persistent EEPROM Datablock
 * ========================================================================= */

#define PLOOPY_CUSTOM_CHANNEL 0x50
#define APLUS_EXT_MAGIC       0x50412B01UL /* 'P','A','+',0x01 */

/* Sub-operations carried in data[2] of id_custom_save on channel 0x50 */
#define SAVE_OP_BOOTLOADER     0xFD
#define SAVE_OP_RELOAD         0xFE
#define SAVE_OP_RESET_DEFAULTS 0xFF

/* Delay before jumping to the bootloader, so the VIA reply reaches the host first */
#define BOOTLOADER_JUMP_DELAY_MS 50

enum aplus_custom_value_id {
    VAL_INFO         = 0x01,
    VAL_WHEEL_GLOBAL = 0x10,
    VAL_WHEEL_LAYER  = 0x11,
    VAL_GESTURES     = 0x20,
    VAL_LEDS_LAYERS  = 0x30,
    VAL_HARDWARE     = 0x40,
};

enum aplus_wheel_mode {
    WHEEL_MODE_INHERIT      = 0,
    WHEEL_MODE_VERT_SCROLL  = 1,
    WHEEL_MODE_HORIZ_SCROLL = 2,
    WHEEL_MODE_VERT_ARROWS  = 3,
    WHEEL_MODE_HORIZ_ARROWS = 4,
    WHEEL_MODE_VOLUME       = 5,
    WHEEL_MODE_CUSTOM_KEYS  = 6,
    WHEEL_MODE_DISABLED     = 7,
};

typedef struct __attribute__((packed)) {
    uint8_t  left_mode;
    uint8_t  right_mode;
    uint16_t left_cw;
    uint16_t left_ccw;
    uint16_t right_cw;
    uint16_t right_ccw;
} wheel_layer_cfg_t;

typedef struct __attribute__((packed)) {
    uint32_t          magic;
    /* Wheels */
    uint8_t           vert_speed_div;
    uint8_t           horiz_speed_div;
    uint16_t          keycode_tick_size;
    uint16_t          volume_tick_size;
    uint16_t          deadzone;
    uint8_t           wheel_flags; /* bit0:inv_L, bit1:inv_R, bit2:suppress_pressed, bits3-4:hires_mode (0 auto, 1 smooth, 2 stepped = one notch per tick) */
    wheel_layer_cfg_t wheel_layers[8];
    /* Gestures */
    uint8_t           gesture_flags; /* bit0:enabled, bit1:blink, bit2:four_way_only */
    uint8_t           gesture_threshold;
    uint16_t          gesture_keycodes[8];
    /* LEDs */
    uint8_t           led_brightness;
    uint8_t           led_flags; /* bit0:enabled, bit1:blink_on_change, bit2:show_drag_scroll_color */
    uint8_t           led_idle_timeout_div10;
    uint8_t           layer_hs[8][2];
    uint8_t           gesture_hs[2];
    uint8_t           drag_scroll_hs[2];
    uint8_t           blink_hs[2];
    /* Hardware & Sensor */
    uint8_t           hw_flags; /* bit0:left_handed, bit1:drag_toggle, bit2:drag_inv_v, bit3:drag_inv_h, bit4:drag_v_only, bit5:accel_en */
    uint8_t           drag_scroll_div_v_x10;
    uint8_t           drag_scroll_div_h_x10;
    uint8_t           active_dpi_index;
    uint16_t          dpi_presets[5];
    uint16_t          sniper_dpi;
    int8_t            sensor_angle_deg;
    uint8_t           accel_takeoff_x10;
    uint8_t           accel_growth_x100;
    uint8_t           accel_offset_x10;
    uint8_t           accel_limit_x100;
} aplus_ext_config_t;

_Static_assert(sizeof(aplus_ext_config_t) <= EECONFIG_USER_DATA_SIZE, "aplus_ext_config_t exceeds EECONFIG_USER_DATA_SIZE");

static aplus_ext_config_t ext_cfg;

/* Runtime state */
static bool     custom_drag_scroll_active = false;
static bool     sniper_active             = false;
static bool     gesture_led_active        = false;
static float    custom_scroll_acc_h       = 0.0f;
static float    custom_scroll_acc_v       = 0.0f;
static float    sensor_cos                = 1.0f;
static float    sensor_sin                = 0.0f;
static uint32_t last_activity_timer       = 0;

/* Deferred bootloader jump requested over VIA */
static bool     bootloader_jump_pending = false;
static uint32_t bootloader_jump_timer   = 0;

/* Non-blocking LED blink state */
static uint8_t  blink_toggles_remaining = 0;
static bool     blink_phase_on          = false;
static uint32_t blink_step_timer        = 0;

/* Wheel state */
static uint16_t leftwheel_deadzone_center  = 0;
static uint16_t rightwheel_deadzone_center = 0;
static uint16_t leftwheel_current_position  = 0;
static uint16_t rightwheel_current_position = 0;
static uint32_t last_scroll_time            = 0;
static uint32_t leftwheel_timeout           = 0;
static uint32_t rightwheel_timeout          = 0;
static int32_t  leftwheel_tick_acc          = 0;
static int32_t  rightwheel_tick_acc         = 0;

/* Custom keycodes: keep 0x7E40..0x7E47 identical to stock firmware, add PKC_SNIPER at 0x7E48 */
enum my_keycodes {
    PKC_TGL_MIRROR = SAFE_RANGE,
    PKC_TGL_VERT_SCRL,
    PKC_TGL_HORIZ_SCRL,
    PKC_TGL_DRAG_SCRL,
    PKC_GESTURE,
    PKC_DRAG_SCROLL,
    PKC_ADJUST_LED_BRIGHTNESS,
    PKC_BLINKY_DPI_CONFIG,
    PKC_SNIPER
};

enum {
    LAYER_NAV_RIGHT_HANDED = 0,
    LAYER_NAV_LEFT_HANDED  = 1,
    LAYER_CONTROL          = 2
};

/* Required symbol for drashna/pointing_device_gestures module */
const uint16_t PROGMEM pointing_device_gestures[NUM_GESTURE_DIRECTIONS] =
    GESTURES_CARDINAL_AND_ORDINAL_DIRECTIONS(KC_NO, KC_NO, KC_NO, KC_NO, KC_NO, KC_NO, KC_NO, KC_NO);

const uint16_t PROGMEM keymaps[][MATRIX_ROWS][MATRIX_COLS] = {
    [LAYER_NAV_RIGHT_HANDED] = LAYOUT(
        MS_BTN4, MS_BTN5, PKC_DRAG_SCROLL, MS_BTN2,
        MS_BTN1, MS_BTN3,
        PKC_GESTURE, TG(LAYER_CONTROL)
    ),
    [LAYER_NAV_LEFT_HANDED] = LAYOUT(
        MS_BTN2, PKC_DRAG_SCROLL, MS_BTN4, MS_BTN5,
        MS_BTN3, MS_BTN1,
        TG(LAYER_CONTROL), PKC_GESTURE
    ),
    [LAYER_CONTROL] = LAYOUT(
        PKC_BLINKY_DPI_CONFIG, PKC_ADJUST_LED_BRIGHTNESS, PKC_TGL_VERT_SCRL, PKC_TGL_HORIZ_SCRL,
        PKC_TGL_MIRROR, PKC_TGL_DRAG_SCRL,
        TG(LAYER_CONTROL), TG(LAYER_CONTROL)
    ),
    [3] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
    [4] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
    [5] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
    [6] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______),
    [7] = LAYOUT(_______, _______, _______, _______, _______, _______, _______, _______)
};

/* =========================================================================
 * Helper Functions: Config Apply, LEDs, Blink, EEPROM
 * ========================================================================= */

static uint16_t read_u16_be(const uint8_t *p) {
    return ((uint16_t)p[0] << 8) | (uint16_t)p[1];
}

static void write_u16_be(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v >> 8);
    p[1] = (uint8_t)(v & 0xFF);
}

static void aplus_refresh_leds(void) {
    if (!(ext_cfg.led_flags & 0x01) || ext_cfg.led_brightness == 0) {
        rgblight_sethsv_noeeprom(0, 0, 0);
        return;
    }

    if (ext_cfg.led_idle_timeout_div10 > 0) {
        uint32_t timeout_ms = (uint32_t)ext_cfg.led_idle_timeout_div10 * 10000UL;
        if (timer_elapsed32(last_activity_timer) >= timeout_ms) {
            rgblight_sethsv_noeeprom(0, 0, 0);
            return;
        }
    }

    if (blink_toggles_remaining > 0) {
        if (blink_phase_on) {
            rgblight_sethsv_noeeprom(ext_cfg.blink_hs[0], ext_cfg.blink_hs[1], ext_cfg.led_brightness);
        } else {
            rgblight_sethsv_noeeprom(0, 0, 0);
        }
        return;
    }

    if (gesture_led_active) {
        rgblight_sethsv_noeeprom(ext_cfg.gesture_hs[0], ext_cfg.gesture_hs[1], ext_cfg.led_brightness);
        return;
    }

    if (custom_drag_scroll_active && (ext_cfg.led_flags & 0x04)) {
        rgblight_sethsv_noeeprom(ext_cfg.drag_scroll_hs[0], ext_cfg.drag_scroll_hs[1], ext_cfg.led_brightness);
        return;
    }

    uint8_t top_layer = get_highest_layer(layer_state);
    if (top_layer > 7) {
        top_layer = 0;
    }
    rgblight_sethsv_noeeprom(ext_cfg.layer_hs[top_layer][0], ext_cfg.layer_hs[top_layer][1], ext_cfg.led_brightness);
}

static void aplus_trigger_blink(uint8_t count) {
    if (!(ext_cfg.led_flags & 0x02) || !(ext_cfg.led_flags & 0x01) || count == 0) {
        return;
    }
    blink_toggles_remaining = count * 2;
    blink_phase_on          = true;
    blink_step_timer        = timer_read32();
    aplus_refresh_leds();
}

static void aplus_apply_runtime_config(void) {
    /* Sync 5 DPI presets + active CPI */
    for (uint8_t i = 0; i < 5; i++) {
        uint16_t d = ext_cfg.dpi_presets[i];
        if (d < 100) d = 100;
        if (d > 12000) d = 12000;
        dpi_array[i] = d;
    }
    if (ext_cfg.active_dpi_index > 4) {
        ext_cfg.active_dpi_index = 1;
    }
    keyboard_config.dpi_config = ext_cfg.active_dpi_index;
    pointing_device_set_cpi(sniper_active ? ext_cfg.sniper_dpi : dpi_array[keyboard_config.dpi_config]);

    /* Sync sensor rotation */
    float rad  = (float)ext_cfg.sensor_angle_deg * (float)(M_PI / 180.0);
    sensor_cos = cosf(rad);
    sensor_sin = sinf(rad);

    /* Sync gesture threshold */
    pointing_device_gestures_set_threshold(ext_cfg.gesture_threshold >= 10 ? ext_cfg.gesture_threshold : 40);

    /* Sync pointer acceleration module */
    g_pointing_device_accel_config.enabled     = (ext_cfg.hw_flags & 0x20) != 0;
    g_pointing_device_accel_config.takeoff     = (float)ext_cfg.accel_takeoff_x10 / 10.0f;
    g_pointing_device_accel_config.growth_rate = (float)ext_cfg.accel_growth_x100 / 100.0f;
    g_pointing_device_accel_config.offset      = (float)ext_cfg.accel_offset_x10 / 10.0f;
    g_pointing_device_accel_config.limit       = (float)ext_cfg.accel_limit_x100 / 100.0f;

    /* Sync handedness base layer */
    if (ext_cfg.hw_flags & 0x01) {
        layer_on(LAYER_NAV_LEFT_HANDED);
    } else {
        layer_off(LAYER_NAV_LEFT_HANDED);
    }

    /* Keep ploopyco.c's internal drag scroll off so we handle tunable drag scroll here */
    is_drag_scroll = false;

    aplus_refresh_leds();
}

static void aplus_set_factory_defaults(void) {
    memset(&ext_cfg, 0, sizeof(ext_cfg));
    ext_cfg.magic = APLUS_EXT_MAGIC;

    /* Wheels */
    ext_cfg.vert_speed_div    = TMAG5273_VERTICAL_WHEEL_SPEED_DIV;
    ext_cfg.horiz_speed_div   = TMAG5273_HORIZONAL_WHEEL_SPEED_DIV;
    ext_cfg.keycode_tick_size = TMAG5273_HORIZ_SCROLL_TICK_SIZE;
    ext_cfg.volume_tick_size  = TMAG5273_VOLUME_SCROLL_TICK_SIZE;
    ext_cfg.deadzone          = TMAG5273_WHEEL_DEADZONE;
    ext_cfg.wheel_flags       = 0x04; /* suppress_while_pressed = true, auto hi-res */

    ext_cfg.wheel_layers[0].left_mode  = WHEEL_MODE_VERT_SCROLL;
    ext_cfg.wheel_layers[0].right_mode = WHEEL_MODE_HORIZ_SCROLL;
    ext_cfg.wheel_layers[1].left_mode  = WHEEL_MODE_HORIZ_SCROLL;
    ext_cfg.wheel_layers[1].right_mode = WHEEL_MODE_VERT_SCROLL;
    ext_cfg.wheel_layers[2].left_mode  = WHEEL_MODE_VOLUME;
    ext_cfg.wheel_layers[2].right_mode = WHEEL_MODE_VOLUME;
    for (uint8_t i = 3; i < 8; i++) {
        ext_cfg.wheel_layers[i].left_mode  = WHEEL_MODE_INHERIT;
        ext_cfg.wheel_layers[i].right_mode = WHEEL_MODE_INHERIT;
    }

    /* KDE-friendly Linux Mouse Gestures out of the box */
    ext_cfg.gesture_flags       = 0x03; /* enabled + blink */
    ext_cfg.gesture_threshold   = POINTING_DEVICE_GESTURES_THRESHOLD;
    ext_cfg.gesture_keycodes[0] = LCG(KC_RGHT); /* East: Next Virtual Desktop */
    ext_cfg.gesture_keycodes[1] = C(KC_V);      /* SE:   Paste */
    ext_cfg.gesture_keycodes[2] = C(KC_C);      /* S:    Copy */
    ext_cfg.gesture_keycodes[3] = C(KC_X);      /* SW:   Cut */
    ext_cfg.gesture_keycodes[4] = LCG(KC_LEFT); /* West: Prev Virtual Desktop */
    ext_cfg.gesture_keycodes[5] = C(KC_Z);      /* NW:   Undo */
    ext_cfg.gesture_keycodes[6] = KC_MPLY;      /* N:    Play/Pause */
    ext_cfg.gesture_keycodes[7] = LCS(KC_Z);    /* NE:   Redo */

    /* LEDs */
    ext_cfg.led_brightness         = 252;
    ext_cfg.led_flags              = 0x07; /* enabled + blink + drag_scroll color */
    ext_cfg.led_idle_timeout_div10 = 0;
    const uint8_t default_hs[8][2] = {
        {150, 230}, /* L0 Blue */
        {85,  240}, /* L1 Green */
        {0,   245}, /* L2 Red */
        {195, 220}, /* L3 KDE Purple */
        {128, 240}, /* L4 Cyan */
        {28,  245}, /* L5 Amber */
        {115, 220}, /* L6 Teal */
        {230, 220}, /* L7 Pink */
    };
    memcpy(ext_cfg.layer_hs, default_hs, sizeof(default_hs));
    ext_cfg.gesture_hs[0]     = 28;
    ext_cfg.gesture_hs[1]     = 250;
    ext_cfg.drag_scroll_hs[0] = 128;
    ext_cfg.drag_scroll_hs[1] = 240;
    ext_cfg.blink_hs[0]       = 230;
    ext_cfg.blink_hs[1]       = 250;

    /* Hardware & Sensor */
    ext_cfg.hw_flags              = 0x06; /* drag_scroll_toggle=1 + drag_scroll_inv_v=1 */
    ext_cfg.drag_scroll_div_v_x10 = 3;    /* 0.3 */
    ext_cfg.drag_scroll_div_h_x10 = 10;   /* 1.0 */
    ext_cfg.active_dpi_index      = 1;    /* 900 DPI */
    ext_cfg.dpi_presets[0]        = 600;
    ext_cfg.dpi_presets[1]        = 900;
    ext_cfg.dpi_presets[2]        = 1200;
    ext_cfg.dpi_presets[3]        = 1600;
    ext_cfg.dpi_presets[4]        = 2400;
    ext_cfg.sniper_dpi            = 300;
    ext_cfg.sensor_angle_deg      = 0;
    ext_cfg.accel_takeoff_x10     = 20;
    ext_cfg.accel_growth_x100     = 25;
    ext_cfg.accel_offset_x10      = 22;
    ext_cfg.accel_limit_x100      = 20;
}

static void aplus_save_ext_config(void) {
    ext_cfg.magic = APLUS_EXT_MAGIC;
    eeconfig_update_user_datablock(&ext_cfg, 0, sizeof(ext_cfg));
    keyboard_config.dpi_config = ext_cfg.active_dpi_index;
    eeconfig_update_kb(keyboard_config.raw);
}

static void aplus_load_ext_config(void) {
    eeconfig_read_user_datablock(&ext_cfg, 0, sizeof(ext_cfg));
    if (ext_cfg.magic != APLUS_EXT_MAGIC) {
        aplus_set_factory_defaults();
        aplus_save_ext_config();
    }
    aplus_apply_runtime_config();
}

/* Prevent drashna/pointing_device_accel from trying to use VIA_EEPROM_CUSTOM_CONFIG_SIZE=0 */
void pointing_device_config_update(pointing_device_accel_config_t *config) {
    (void)config;
}
void pointing_device_config_read(pointing_device_accel_config_t *config) {
    (void)config;
}

/* =========================================================================
 * VIA Custom Channel 0x50 Handler
 * ========================================================================= */

void via_custom_value_command_kb(uint8_t *data, uint8_t length) {
    (void)length;
    uint8_t cmd_id     = data[0];
    uint8_t channel_id = data[1];
    uint8_t value_id   = data[2];

    if (channel_id != PLOOPY_CUSTOM_CHANNEL) {
        data[0] = id_unhandled;
        return;
    }

    if (cmd_id == id_custom_save) {
        if (value_id == SAVE_OP_RESET_DEFAULTS) {
            aplus_set_factory_defaults();
            aplus_save_ext_config();
            aplus_apply_runtime_config();
        } else if (value_id == SAVE_OP_BOOTLOADER) {
            /* Stock VIA has no bootloader command; defer so this reply is sent first */
            bootloader_jump_pending = true;
            bootloader_jump_timer   = timer_read32();
        } else if (value_id == SAVE_OP_RELOAD) {
            aplus_load_ext_config();
        } else {
            aplus_save_ext_config();
        }
        return;
    }

    if (cmd_id == id_custom_get_value) {
        switch (value_id) {
            case VAL_INFO: {
                data[3] = 'P';
                data[4] = 'A';
                data[5] = '+';
                data[6] = 0x01;
                data[7] = 0x0F; /* Wheels + Gestures + LEDs + Hardware */
                data[8] = get_highest_layer(layer_state);
                data[9] = (custom_drag_scroll_active ? 0x01 : 0) |
                          (sniper_active ? 0x02 : 0) |
                          (gesture_led_active ? 0x04 : 0) |
                          ((ext_cfg.hw_flags & 0x01) ? 0x08 : 0);
                data[10] = ext_cfg.active_dpi_index;
                uint16_t cur_cpi = sniper_active ? ext_cfg.sniper_dpi : dpi_array[ext_cfg.active_dpi_index];
                write_u16_be(&data[11], cur_cpi);
                break;
            }
            case VAL_WHEEL_GLOBAL: {
                data[3] = ext_cfg.vert_speed_div;
                data[4] = ext_cfg.horiz_speed_div;
                write_u16_be(&data[5], ext_cfg.keycode_tick_size);
                write_u16_be(&data[7], ext_cfg.volume_tick_size);
                write_u16_be(&data[9], ext_cfg.deadzone);
                data[11] = ext_cfg.wheel_flags;
                break;
            }
            case VAL_WHEEL_LAYER: {
                uint8_t idx = data[3] & 0x07;
                data[3]     = idx;
                data[4]     = ext_cfg.wheel_layers[idx].left_mode;
                write_u16_be(&data[5], ext_cfg.wheel_layers[idx].left_cw);
                write_u16_be(&data[7], ext_cfg.wheel_layers[idx].left_ccw);
                data[9] = ext_cfg.wheel_layers[idx].right_mode;
                write_u16_be(&data[10], ext_cfg.wheel_layers[idx].right_cw);
                write_u16_be(&data[12], ext_cfg.wheel_layers[idx].right_ccw);
                break;
            }
            case VAL_GESTURES: {
                data[3] = ext_cfg.gesture_flags;
                data[4] = ext_cfg.gesture_threshold;
                for (uint8_t i = 0; i < 8; i++) {
                    write_u16_be(&data[5 + i * 2], ext_cfg.gesture_keycodes[i]);
                }
                break;
            }
            case VAL_LEDS_LAYERS: {
                data[3] = ext_cfg.led_brightness;
                data[4] = ext_cfg.led_flags;
                data[5] = ext_cfg.led_idle_timeout_div10;
                for (uint8_t i = 0; i < 8; i++) {
                    data[6 + i * 2] = ext_cfg.layer_hs[i][0];
                    data[7 + i * 2] = ext_cfg.layer_hs[i][1];
                }
                data[22] = ext_cfg.gesture_hs[0];
                data[23] = ext_cfg.gesture_hs[1];
                data[24] = ext_cfg.drag_scroll_hs[0];
                data[25] = ext_cfg.drag_scroll_hs[1];
                data[26] = ext_cfg.blink_hs[0];
                data[27] = ext_cfg.blink_hs[1];
                break;
            }
            case VAL_HARDWARE: {
                data[3] = ext_cfg.hw_flags;
                data[4] = ext_cfg.drag_scroll_div_v_x10;
                data[5] = ext_cfg.drag_scroll_div_h_x10;
                data[6] = ext_cfg.active_dpi_index;
                for (uint8_t i = 0; i < 5; i++) {
                    write_u16_be(&data[7 + i * 2], ext_cfg.dpi_presets[i]);
                }
                write_u16_be(&data[17], ext_cfg.sniper_dpi);
                data[19] = (uint8_t)ext_cfg.sensor_angle_deg;
                data[20] = ext_cfg.accel_takeoff_x10;
                data[21] = ext_cfg.accel_growth_x100;
                data[22] = ext_cfg.accel_offset_x10;
                data[23] = ext_cfg.accel_limit_x100;
                break;
            }
            default:
                data[0] = id_unhandled;
                break;
        }
        return;
    }

    if (cmd_id == id_custom_set_value) {
        last_activity_timer = timer_read32();
        switch (value_id) {
            case VAL_WHEEL_GLOBAL: {
                ext_cfg.vert_speed_div    = data[3] >= 1 ? data[3] : 1;
                ext_cfg.horiz_speed_div   = data[4] >= 1 ? data[4] : 1;
                ext_cfg.keycode_tick_size = read_u16_be(&data[5]);
                if (ext_cfg.keycode_tick_size < 40) ext_cfg.keycode_tick_size = 40;
                ext_cfg.volume_tick_size = read_u16_be(&data[7]);
                if (ext_cfg.volume_tick_size < 40) ext_cfg.volume_tick_size = 40;
                ext_cfg.deadzone = read_u16_be(&data[9]);
                if (ext_cfg.deadzone < 36) ext_cfg.deadzone = 36;
                ext_cfg.wheel_flags = data[11];
                break;
            }
            case VAL_WHEEL_LAYER: {
                uint8_t idx = data[3] & 0x07;
                ext_cfg.wheel_layers[idx].left_mode  = data[4] & 0x07;
                ext_cfg.wheel_layers[idx].left_cw    = read_u16_be(&data[5]);
                ext_cfg.wheel_layers[idx].left_ccw   = read_u16_be(&data[7]);
                ext_cfg.wheel_layers[idx].right_mode = data[9] & 0x07;
                ext_cfg.wheel_layers[idx].right_cw   = read_u16_be(&data[10]);
                ext_cfg.wheel_layers[idx].right_ccw  = read_u16_be(&data[12]);
                break;
            }
            case VAL_GESTURES: {
                ext_cfg.gesture_flags     = data[3];
                ext_cfg.gesture_threshold = data[4] >= 10 ? data[4] : 10;
                for (uint8_t i = 0; i < 8; i++) {
                    ext_cfg.gesture_keycodes[i] = read_u16_be(&data[5 + i * 2]);
                }
                pointing_device_gestures_set_threshold(ext_cfg.gesture_threshold);
                break;
            }
            case VAL_LEDS_LAYERS: {
                ext_cfg.led_brightness         = data[3];
                ext_cfg.led_flags              = data[4];
                ext_cfg.led_idle_timeout_div10 = data[5];
                for (uint8_t i = 0; i < 8; i++) {
                    ext_cfg.layer_hs[i][0] = data[6 + i * 2];
                    ext_cfg.layer_hs[i][1] = data[7 + i * 2];
                }
                ext_cfg.gesture_hs[0]     = data[22];
                ext_cfg.gesture_hs[1]     = data[23];
                ext_cfg.drag_scroll_hs[0] = data[24];
                ext_cfg.drag_scroll_hs[1] = data[25];
                ext_cfg.blink_hs[0]       = data[26];
                ext_cfg.blink_hs[1]       = data[27];
                aplus_refresh_leds();
                break;
            }
            case VAL_HARDWARE: {
                ext_cfg.hw_flags              = data[3];
                ext_cfg.drag_scroll_div_v_x10 = data[4] >= 1 ? data[4] : 1;
                ext_cfg.drag_scroll_div_h_x10 = data[5] >= 1 ? data[5] : 1;
                ext_cfg.active_dpi_index      = data[6] <= 4 ? data[6] : 1;
                for (uint8_t i = 0; i < 5; i++) {
                    ext_cfg.dpi_presets[i] = read_u16_be(&data[7 + i * 2]);
                }
                for (uint8_t i = 0; i < 5; i++) {
                    if (ext_cfg.dpi_presets[i] < 100) ext_cfg.dpi_presets[i] = 100;
                    if (ext_cfg.dpi_presets[i] > 12000) ext_cfg.dpi_presets[i] = 12000;
                }
                ext_cfg.sniper_dpi        = read_u16_be(&data[17]);
                if (ext_cfg.sniper_dpi < 100) ext_cfg.sniper_dpi = 100;
                if (ext_cfg.sniper_dpi > 12000) ext_cfg.sniper_dpi = 12000;
                ext_cfg.sensor_angle_deg  = (int8_t)data[19];
                ext_cfg.accel_takeoff_x10 = data[20] >= 1 ? data[20] : 1;
                ext_cfg.accel_growth_x100 = data[21] >= 1 ? data[21] : 1;
                ext_cfg.accel_offset_x10  = data[22] >= 1 ? data[22] : 1;
                ext_cfg.accel_limit_x100  = data[23] >= 1 ? data[23] : 1;
                aplus_apply_runtime_config();
                break;
            }
            default:
                data[0] = id_unhandled;
                break;
        }
        return;
    }

    data[0] = id_unhandled;
}

/* =========================================================================
 * Gestures, Layer Changes, Lifecycle & Keycodes
 * ========================================================================= */

void pointing_device_gestures_trigger(uint8_t direction) {
    if (!(ext_cfg.gesture_flags & 0x01) || direction >= 8) {
        return;
    }
    /* Optional 4-way cardinal lock (ignores odd diagonal slices 1,3,5,7) */
    if ((ext_cfg.gesture_flags & 0x04) && (direction & 0x01)) {
        return;
    }
    uint16_t kc = ext_cfg.gesture_keycodes[direction];
    if (kc != KC_NO) {
        tap_code16(kc);
    }
    if (ext_cfg.gesture_flags & 0x02) {
        aplus_trigger_blink(1);
    }
}

layer_state_t layer_state_set_user(layer_state_t state) {
    (void)state;
    aplus_refresh_leds();
    return state;
}

void eeconfig_init_user(void) {
    aplus_set_factory_defaults();
    aplus_save_ext_config();
    aplus_apply_runtime_config();
}

void keyboard_pre_init_user(void) {
    gpio_set_pin_output_push_pull(TMAG5273_D0_PWR_PIN);
    gpio_set_pin_output_push_pull(TMAG5273_D1_PWR_PIN);
    gpio_write_pin_low(TMAG5273_D0_PWR_PIN);
    gpio_write_pin_low(TMAG5273_D1_PWR_PIN);
}

void keyboard_post_init_user(void) {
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

    last_activity_timer = timer_read32();
    aplus_load_ext_config();
}

void housekeeping_task_user(void) {
    if (bootloader_jump_pending && timer_elapsed32(bootloader_jump_timer) >= BOOTLOADER_JUMP_DELAY_MS) {
        bootloader_jump_pending = false;
        reset_keyboard();
    }

    if (blink_toggles_remaining > 0 && timer_elapsed32(blink_step_timer) >= OPTION_CHANGE_BLINK_TIMEOUT) {
        blink_step_timer = timer_read32();
        blink_toggles_remaining--;
        blink_phase_on = !blink_phase_on;
        aplus_refresh_leds();
    } else if (ext_cfg.led_idle_timeout_div10 > 0) {
        static uint32_t last_idle_check = 0;
        if (timer_elapsed32(last_idle_check) > 1000) {
            last_idle_check = timer_read32();
            aplus_refresh_leds();
        }
    }
}

/* ploopyco.c's process_record_kb() acts on the stock DPI_CONFIG and DRAG_SCROLL
 * keycodes before process_record_user() runs, so its own drag scroll and DPI
 * cycling would fight ours. Intercept them here, ahead of the kb layer, route them
 * to our handlers, and stop the event so ploopyco.c never sees it. */
bool pre_process_record_user(uint16_t keycode, keyrecord_t *record) {
    if (keycode == DRAG_SCROLL || keycode == DPI_CONFIG) {
        process_record_user(keycode, record);
        return false;
    }
    return true;
}

bool process_record_user(uint16_t keycode, keyrecord_t *record) {
    last_activity_timer = timer_read32();

    switch (keycode) {
        case PKC_TGL_MIRROR:
            if (record->event.pressed) {
                ext_cfg.hw_flags ^= 0x01;
                aplus_save_ext_config();
                aplus_apply_runtime_config();
                aplus_trigger_blink((ext_cfg.hw_flags & 0x01) ? 1 : 2);
            }
            return false;

        case PKC_TGL_VERT_SCRL:
            if (record->event.pressed) {
                bool lefty = (ext_cfg.hw_flags & 0x01) != 0;
                uint8_t *m = lefty ? &ext_cfg.wheel_layers[1].right_mode : &ext_cfg.wheel_layers[0].left_mode;
                *m = (*m == WHEEL_MODE_VERT_ARROWS) ? WHEEL_MODE_VERT_SCROLL : WHEEL_MODE_VERT_ARROWS;
                aplus_save_ext_config();
                aplus_trigger_blink((*m == WHEEL_MODE_VERT_ARROWS) ? 1 : 2);
            }
            return false;

        case PKC_TGL_HORIZ_SCRL:
            if (record->event.pressed) {
                bool lefty = (ext_cfg.hw_flags & 0x01) != 0;
                uint8_t *m = lefty ? &ext_cfg.wheel_layers[1].left_mode : &ext_cfg.wheel_layers[0].right_mode;
                *m = (*m == WHEEL_MODE_HORIZ_ARROWS) ? WHEEL_MODE_HORIZ_SCROLL : WHEEL_MODE_HORIZ_ARROWS;
                aplus_save_ext_config();
                aplus_trigger_blink((*m == WHEEL_MODE_HORIZ_ARROWS) ? 1 : 2);
            }
            return false;

        case PKC_TGL_DRAG_SCRL:
            if (record->event.pressed) {
                ext_cfg.hw_flags ^= 0x02;
                custom_drag_scroll_active = false;
                aplus_save_ext_config();
                aplus_refresh_leds();
                aplus_trigger_blink((ext_cfg.hw_flags & 0x02) ? 1 : 2);
            }
            return false;

        case PKC_GESTURE:
            if (ext_cfg.gesture_flags & 0x01) {
                if (record->event.pressed) {
                    pointing_device_gestures_start();
                    gesture_led_active = true;
                } else {
                    pointing_device_gestures_end();
                    gesture_led_active = false;
                }
                aplus_refresh_leds();
            }
            return false;

        case PKC_DRAG_SCROLL:
        case DRAG_SCROLL:
            if (ext_cfg.hw_flags & 0x02) {
                if (record->event.pressed) {
                    custom_drag_scroll_active = !custom_drag_scroll_active;
                    aplus_refresh_leds();
                }
            } else {
                custom_drag_scroll_active = record->event.pressed;
                aplus_refresh_leds();
            }
            return false;

        case PKC_ADJUST_LED_BRIGHTNESS:
            if (record->event.pressed) {
                uint16_t next = (uint16_t)ext_cfg.led_brightness + 63;
                ext_cfg.led_brightness = (next > 255) ? 0 : (uint8_t)next;
                if (ext_cfg.led_brightness > 248) ext_cfg.led_brightness = 252;
                aplus_save_ext_config();
                aplus_refresh_leds();
            }
            return false;

        case PKC_BLINKY_DPI_CONFIG:
        case DPI_CONFIG:
            if (record->event.pressed) {
                ext_cfg.active_dpi_index = (ext_cfg.active_dpi_index + 1) % 5;
                aplus_save_ext_config();
                aplus_apply_runtime_config();
                aplus_trigger_blink(ext_cfg.active_dpi_index + 1);
            }
            return false;

        case PKC_SNIPER:
            sniper_active = record->event.pressed;
            pointing_device_set_cpi(sniper_active ? ext_cfg.sniper_dpi : dpi_array[ext_cfg.active_dpi_index]);
            return false;

        default:
            return true;
    }
}

/* =========================================================================
 * Scroll Wheels + Tunable Drag Scroll + Sensor Angle Rotation
 * ========================================================================= */

/* Wheel units for one classic notch in stepped mode. The USB descriptor always
 * advertises the hi-res Resolution Multiplier (120); Linux and Windows honour it and
 * read 1 unit as 1/120 notch, so a stepped tick must send the full 120. macOS ignores
 * the multiplier, and for an unknown host we keep the stock behaviour of 1 unit. */
static int16_t stepped_notch_units(void) {
    os_variant_t os = detected_host_os();
    if (os == OS_LINUX || os == OS_WINDOWS) {
        return (int16_t)pointing_device_get_hires_scroll_resolution();
    }
    return 1;
}

static bool use_hires_scroll(void) {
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
            if (dir > 0) {
                if (cw_kc != KC_NO) tap_code16(cw_kc);
            } else if (dir < 0) {
                if (ccw_kc != KC_NO) tap_code16(ccw_kc);
            }
            break;
        }

        default:
            break;
    }
}

report_mouse_t pointing_device_task_user(report_mouse_t mouse_report) {
    if (mouse_report.x != 0 || mouse_report.y != 0) {
        last_activity_timer = timer_read32();

        /* 1. Optional ergonomic sensor rotation */
        if (ext_cfg.sensor_angle_deg != 0) {
            float rx       = (float)mouse_report.x * sensor_cos - (float)mouse_report.y * sensor_sin;
            float ry       = (float)mouse_report.x * sensor_sin + (float)mouse_report.y * sensor_cos;
            mouse_report.x = (mouse_xy_report_t)lrintf(rx);
            mouse_report.y = (mouse_xy_report_t)lrintf(ry);
        }

        /* 2. Runtime-tunable Drag Scroll */
        if (custom_drag_scroll_active) {
            float div_h = (float)ext_cfg.drag_scroll_div_h_x10 / 10.0f;
            float div_v = (float)ext_cfg.drag_scroll_div_v_x10 / 10.0f;
            if (div_h < 0.1f) div_h = 0.1f;
            if (div_v < 0.1f) div_v = 0.1f;

            custom_scroll_acc_h += (float)mouse_report.x / div_h;
            custom_scroll_acc_v += (float)mouse_report.y / div_v;

            int16_t out_h = (int16_t)custom_scroll_acc_h;
            int16_t out_v = (int16_t)custom_scroll_acc_v;
            custom_scroll_acc_h -= (float)out_h;
            custom_scroll_acc_v -= (float)out_v;

            if (ext_cfg.hw_flags & 0x10) {
                out_h               = 0; /* Vertical-only lock */
                custom_scroll_acc_h = 0.0f;
            } else if (ext_cfg.hw_flags & 0x08) {
                out_h = -out_h;
            }
            if (ext_cfg.hw_flags & 0x04) {
                out_v = -out_v;
            }

            mouse_report.h = (mouse_xy_report_t)out_h;
            mouse_report.v = (mouse_xy_report_t)out_v;
            mouse_report.x = 0;
            mouse_report.y = 0;
        }
    }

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
            leftwheel_timeout   = 0;
            last_activity_timer = last_scroll_time;
        } else if (leftwheel_timeout < TMAG5273_DEADZONE_PROTECTOR_TIMEOUT) {
            leftwheel_timeout += dt;
        }

        if (abs(rw_delta) > 2) {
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
        uint8_t base_layer = (ext_cfg.hw_flags & 0x01) ? LAYER_NAV_LEFT_HANDED : LAYER_NAV_RIGHT_HANDED;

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

        if (!lw_muted) {
            execute_wheel_action(l_mode, l_cw, l_ccw, lw_delta, lw_dz, &leftwheel_tick_acc, &mouse_report);
        }
        if (!rw_muted) {
            execute_wheel_action(r_mode, r_cw, r_ccw, rw_delta, rw_dz, &rightwheel_tick_acc, &mouse_report);
        }
    }

    return mouse_report;
}
