/* SPDX-License-Identifier: GPL-2.0-or-later
 * Kloopy's custom VIA channel: the app reads and writes the settings with it. Value ids and byte
 * offsets are shared with kloopy/kloopy/custom_channel.py; change both sides together. */
#include "ploopy_kde.h"

#include "via.h"
#include "version.h" /* QMK_BUILDDATE, reported in VAL_INFO */

#include "pk_bootguard.h"
#include "pk_core.h"
#include "pk_events.h"
#include "pk_gestures.h"
#include "pk_midi.h"
#include "pk_pointer.h"
#include "pk_taphold.h"
#include "pk_terminal.h"

#ifdef PK_HAS_WHEELS
#    define PK_CAP_WHEELS_BIT PK_CAP_WHEELS
#else
#    define PK_CAP_WHEELS_BIT 0
#endif
#ifdef RGBLIGHT_ENABLE
#    define PK_CAP_LEDS_BIT PK_CAP_LEDS
#else
#    define PK_CAP_LEDS_BIT 0
#endif
#define PK_CAPABILITIES (PK_CAP_WHEELS_BIT | PK_CAP_GESTURES | PK_CAP_LEDS_BIT | PK_CAP_HARDWARE | PK_CAP_EXTRAS | PK_CAP_RUNTIME | PK_CAP_TAPHOLD | PK_CAP_SYSINFO)

/* The A+ must keep its full feature set: fail the build if wheels or LEDs drop out */
#if PK_DEVICE_TYPE == PK_DEVICE_APLUS
#    if !defined(PK_HAS_WHEELS) || !defined(RGBLIGHT_ENABLE)
#        error "A+ build lost wheels or LEDs (check keymap config.h / RGBLIGHT_ENABLE)"
#    endif
_Static_assert(PK_CAPABILITIES == 0xFF, "A+ must report every capability");
#endif

static uint16_t read_u16_be(const uint8_t *p) {
    return ((uint16_t)p[0] << 8) | (uint16_t)p[1];
}

static void write_u16_be(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v >> 8);
    p[1] = (uint8_t)(v & 0xFF);
}

/* The recipe fingerprint once more as a constant next to a marker ("KLRI", then the id,
 * little-endian), so tools can read it from a firmware file without flashing it
 * (kloopy firmware_variants.uf2_recipe_id). VAL_INFO reads it from here; volatile, so the
 * compiler can't fold the constant into the code and the linker keeps the array. */
const volatile uint32_t pk_recipe_marker[2] __attribute__((used)) = {0x49524C4BUL, (uint32_t)(PK_OPT_RECIPE_ID)};
/* When it was built, the same way (kloopy firmware_variants.uf2_built): tells two builds of one recipe apart. */
const volatile char pk_build_marker[] __attribute__((used)) = "KLBD" QMK_BUILDDATE;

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
            pk_set_factory_defaults();
            ext_cfg.keymap_layers = PK_KEYMAP_SHAPE; /* the button map stays, so its shape is still known */
            pk_taphold_reset();
#if PK_OPT_MORE_SETTINGS
            pk_more_reset();
#endif
            pk_save_config();
            pk_apply_runtime_config();
        } else if (value_id == SAVE_OP_BOOTLOADER) {
            /* Stock VIA has no bootloader command. Arms the on-device confirmation (or is
             * refused when built without the jump); see pk_bootguard.h */
            pk_bootguard_request();
        } else if (value_id == SAVE_OP_RELOAD) {
            pk_load_config();
            pk_taphold_load();
#if PK_OPT_MORE_SETTINGS
            pk_more_load();
#endif
        } else if (value_id == SAVE_OP_COMMIT) {
            pk_save_config();
        } else {
            data[0] = id_unhandled;
        }
        return;
    }

    if (cmd_id == id_custom_get_value) {
        switch (value_id) {
            case VAL_CAPS:
                memset(&data[3], 0, length - 3);
                data[3] = PK_CAP5_MIDI_IF_BUILT;
                break;
            case VAL_INFO: {
                data[3] = 'P';
                data[4] = 'A';
                data[5] = '+';
                data[6] = PK_PROTOCOL_VERSION;
                data[7] = PK_CAPABILITIES;
                data[8] = get_highest_layer(layer_state);
                data[9] = (custom_drag_scroll_active ? 0x01 : 0) |
                          (sniper_active ? 0x02 : 0) |
                          (gesture_led_active ? 0x04 : 0) | (pk_ball_mode() << 4) |
                          ((ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) ? 0x08 : 0);
                data[10] = ext_cfg.active_dpi_index;
                write_u16_be(&data[11], pk_current_cpi());
                /* v2 additions */
                data[13] = PK_DEVICE_TYPE;
                write_u16_be(&data[14], PK_DPI_MIN);
                write_u16_be(&data[16], PK_DPI_MAX);
                /* build-time options (Build & Flash dialog) */
                data[18] = PK_CAP4_BUTTON_ENDS_GESTURES | PK_CAP4_POINTER | PK_CAP4_BUTTON_EVENTS_IF_BUILT | PK_CAP4_TERMINAL_IF_BUILT
#ifdef POINTING_DEVICE_HIRES_SCROLL_ENABLE
                           | 0x01
#endif
#ifdef VIA_INSECURE
                           | 0x02
#endif
#ifdef NKRO_ENABLE
                           | 0x04
#endif
#ifdef CONSOLE_ENABLE
                           | 0x08
#endif
                    ;
                data[19] = DYNAMIC_KEYMAP_LAYER_COUNT;
                /* recipe fingerprint (firmware manager); 0 = built without a recipe */
                data[20] = (uint8_t)(pk_recipe_marker[1] >> 24);
                data[21] = (uint8_t)(pk_recipe_marker[1] >> 16);
                data[22] = (uint8_t)(pk_recipe_marker[1] >> 8);
                data[23] = (uint8_t)(pk_recipe_marker[1]);
                /* second capability byte and bootloader confirmation state (pk_bootguard.h) */
                data[24] = pk_bootguard_caps() | PK_CAP2_EVENTS_IF_BUILT | PK_CAP2_LAYER_GESTURES_IF_BUILT | PK_CAP2_LED_FADE_IF_BUILT | PK_CAP2_SET_LAYER;
                data[25] = pk_bootguard_state();
                data[26] = PK_CAP3;
                {
                    const volatile char *p = &pk_build_marker[4]; /* "2019-11-05-11:29:54", as VIA reads it */
                    data[27]      = ((p[2] & 0x0F) << 4) | (p[3] & 0x0F);
                    data[28]      = ((p[5] & 0x0F) << 4) | (p[6] & 0x0F);
                    data[29]      = ((p[8] & 0x0F) << 4) | (p[9] & 0x0F);
                    data[30]      = 0x80 | ((p[11] & 0x0F) << 4) | (p[12] & 0x0F); /* 0x80: the time is there */
                    data[31]      = ((p[14] & 0x0F) << 4) | (p[15] & 0x0F);
                }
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
                uint8_t idx = data[3];
                if (idx > 7) {
                    data[0] = id_unhandled;
                    break;
                }
                data[4] = ext_cfg.wheel_layers[idx].left_mode;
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
                data[28] = ext_cfg.led_pulse;
                break;
            }
#ifdef RGBLIGHT_ENABLE
            case VAL_LEDS_EXT: {
                data[3] = ext_cfg.led_ext;
                data[4] = ext_cfg.sniper_hs[0];
                data[5] = ext_cfg.sniper_hs[1];
                data[6] = ext_cfg.caps_hs[0];
                data[7] = ext_cfg.caps_hs[1];
                for (uint8_t i = 0; i < 8; i++) data[8 + i] = pk_layer_fx_get(i);
                data[16] = ext_cfg.dir_colors[0];
                data[17] = ext_cfg.dir_colors[1];
                break;
            }
#endif
            case VAL_HARDWARE: {
                data[3] = ext_cfg.hw_flags;
                data[4] = ext_cfg.drag_scroll_div_v_x10;
                data[5] = ext_cfg.drag_scroll_div_h_x10;
                data[6] = ext_cfg.active_dpi_index;
                for (uint8_t i = 0; i < 5; i++) {
                    write_u16_be(&data[7 + i * 2], ext_cfg.dpi_presets[i]);
                }
                write_u16_be(&data[17], ext_cfg.sniper_dpi);
                data[19] = (uint8_t)pk_angle_int8();
                data[20] = ext_cfg.accel_takeoff_x10;
                data[21] = ext_cfg.accel_growth_x100;
                data[22] = ext_cfg.accel_offset_x10;
                data[23] = ext_cfg.accel_limit_x100;
                break;
            }
            case VAL_TAPHOLD:
                pk_taphold_get(data);
                break;
#if PK_OPT_GESTURE_EVENTS
            case VAL_EVENTS:
                pk_events_request(data);
                break;
#endif
#if PK_OPT_TERMINAL
            case VAL_TERMINAL:
                pk_terminal_request(data);
                break;
#endif
            case VAL_SYSINFO:
                pk_sysinfo_get(data);
                break;
#if PK_OPT_MORE_SETTINGS
            case VAL_MORE:
                pk_more_get(data);
                break;
#endif
#if PK_OPT_MIDI
            case VAL_MIDI:
                if (!pk_midi_get(data)) {
                    data[0] = id_unhandled;
                }
                break;
#endif
#if PK_LONG_FLICKS
            case VAL_LONG:
                if (!pk_long_get(data)) {
                    data[0] = id_unhandled;
                }
                break;
#endif
            case VAL_EXTRAS: {
                data[3] = ext_cfg.ds2_flags;
                data[4] = ext_cfg.ds_straighten_pct;
                data[5] = ext_cfg.ds_lock_trigger;
                data[6] = ext_cfg.ds_layer_a;
                data[7] = ext_cfg.ds_layer_b;
                for (uint8_t i = 0; i < 4; i++) {
                    write_u16_be(&data[8 + i * 2], ext_cfg.dragact_keys[i]);
                }
                data[16] = ext_cfg.dragact_step;
                data[17] = ext_cfg.ts_mods;
                write_u16_be(&data[18], ext_cfg.ts_key);
                data[20] = ext_cfg.ts_hold_x10ms;
                write_u16_be(&data[21], (uint16_t)ext_cfg.sensor_angle_full);
                data[23] = ext_cfg.mode_idle; /* PK_CAP3_MODES */
                data[24] = pk_pointer_vertical_pct(); /* PK_CAP4_POINTER */
                data[25] = pk_pointer_smooth_ms();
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
                ext_cfg.vert_speed_div    = data[3];
                ext_cfg.horiz_speed_div   = data[4];
                ext_cfg.keycode_tick_size = read_u16_be(&data[5]);
                ext_cfg.volume_tick_size  = read_u16_be(&data[7]);
                ext_cfg.deadzone          = read_u16_be(&data[9]);
                ext_cfg.wheel_flags       = data[11];
                pk_clamp_config();
                break;
            }
            case VAL_WHEEL_LAYER: {
                uint8_t idx = data[3];
                if (idx > 7) {
                    data[0] = id_unhandled;
                    break;
                }
                ext_cfg.wheel_layers[idx].left_mode  = data[4];
                ext_cfg.wheel_layers[idx].left_cw    = read_u16_be(&data[5]);
                ext_cfg.wheel_layers[idx].left_ccw   = read_u16_be(&data[7]);
                ext_cfg.wheel_layers[idx].right_mode = data[9];
                ext_cfg.wheel_layers[idx].right_cw   = read_u16_be(&data[10]);
                ext_cfg.wheel_layers[idx].right_ccw  = read_u16_be(&data[12]);
                pk_clamp_config();
                break;
            }
            case VAL_GESTURES: {
                ext_cfg.gesture_flags     = data[3];
                ext_cfg.gesture_threshold = data[4];
                for (uint8_t i = 0; i < 8; i++) {
                    ext_cfg.gesture_keycodes[i] = read_u16_be(&data[5 + i * 2]);
                }
                pk_clamp_config();
                pk_gesture_set_threshold(ext_cfg.gesture_threshold);
                pk_gesture_set_idle(pk_gesture_idle_seconds());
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
                ext_cfg.led_pulse         = data[28];
                pk_refresh_leds();
                break;
            }
#ifdef RGBLIGHT_ENABLE
            case VAL_LEDS_EXT: {
                /* 0xFF would read as "never written": speed 3 doesn't exist, so it can't be */
                if ((data[3] & LED_EXT_SPEED_MASK) == LED_EXT_SPEED_MASK) data[3] &= ~LED_EXT_SPEED_MASK;
                ext_cfg.led_ext = (data[3] & (LED_EXT_SNIPER | LED_EXT_DIM | LED_EXT_CAPS | LED_EXT_SPEED_MASK)) |
                                  LED_EXT_SET | LED_EXT_LAYER_FX | LED_EXT_DIRS;
                ext_cfg.sniper_hs[0] = data[4];
                ext_cfg.sniper_hs[1] = data[5];
                ext_cfg.caps_hs[0]   = data[6];
                ext_cfg.caps_hs[1]   = data[7];
                /* an app that doesn't know them leaves the bit out: keep them */
                if (data[3] & LED_EXT_LAYER_FX) pk_layer_fx_put(&data[8]);
                if (data[3] & LED_EXT_DIRS) {
                    ext_cfg.dir_colors[0] = data[16];
                    ext_cfg.dir_colors[1] = data[17];
                }
                pk_refresh_leds();
                break;
            }
#endif
            case VAL_HARDWARE: {
                ext_cfg.hw_flags              = data[3];
                ext_cfg.drag_scroll_div_v_x10 = data[4];
                ext_cfg.drag_scroll_div_h_x10 = data[5];
                ext_cfg.active_dpi_index      = data[6];
                for (uint8_t i = 0; i < 5; i++) {
                    ext_cfg.dpi_presets[i] = read_u16_be(&data[7 + i * 2]);
                }
                ext_cfg.sniper_dpi        = read_u16_be(&data[17]);
                if ((int8_t)data[19] != pk_angle_int8()) { /* else keep the full angle, which this byte can't say */
                    ext_cfg.sensor_angle_full = (int8_t)data[19];
                }
                ext_cfg.accel_takeoff_x10 = data[20];
                ext_cfg.accel_growth_x100 = data[21];
                ext_cfg.accel_offset_x10  = data[22];
                ext_cfg.accel_limit_x100  = data[23];
                pk_clamp_config();
                pk_apply_runtime_config();
                break;
            }
            case VAL_RUNTIME: {
                bool on;
                if (data[3] == RT_TARGET_LAYER) {
                    if (data[4] >= DYNAMIC_KEYMAP_LAYER_COUNT) {
                        data[0] = id_unhandled;
                        break;
                    }
                    /* only this layer, on top of the base layer for the handedness */
                    layer_clear();
                    pk_device_apply_runtime();
                    pk_gesture_auto_off(); /* the way back to a pointer, too */
                    pk_ball_mode_set(PK_BALL_POINTER);
                    if (data[4] > 0) {
                        layer_on(data[4]);
                    }
                    break;
                }
                if (data[3] == RT_TARGET_GESTURES) {
                    if (data[4] == PK_GESTURE_AUTO_OFF) {
                        pk_gesture_auto_off();
                    } else if ((data[4] == PK_GESTURE_AUTO_LEARN || data[4] == PK_GESTURE_AUTO_PRACTICE) &&
                               pk_events_active() && (ext_cfg.gesture_flags & 0x01)) {
                        pk_ball_mode_set(PK_BALL_POINTER);
                        pk_gesture_auto_set((pk_gesture_auto_t)data[4]);
                    } else {
                        data[0] = id_unhandled;
                    }
                    break;
                }
                if (data[3] == RT_TARGET_BALL_MODE) {
                    if (!pk_ball_mode_set(data[4])) {
                        data[0] = id_unhandled;
                    }
                    break;
                }
                if (data[3] == RT_TARGET_DRAG_SCROLL) {
                    pk_ball_mode_set(PK_BALL_POINTER);
                    on = data[4] == RT_ACTION_TOGGLE ? !pk_ds_key_is_on() : data[4] == RT_ACTION_ON;
                    pk_ds_key_set(on);
                } else if (data[3] == RT_TARGET_SNIPER) {
                    on            = data[4] == RT_ACTION_TOGGLE ? !sniper_active : data[4] == RT_ACTION_ON;
                    sniper_active = on;
                    pk_apply_cpi();
                } else {
                    data[0] = id_unhandled;
                    break;
                }
                pk_trigger_blink(on ? 1 : 2);
                break;
            }
            case VAL_TAPHOLD:
                pk_taphold_set(data);
                break;
#if PK_OPT_MORE_SETTINGS
            case VAL_MORE:
                pk_more_set(data);
                break;
#endif
#if PK_OPT_MIDI
            case VAL_MIDI:
                if (!pk_midi_set(data)) {
                    data[0] = id_unhandled;
                }
                break;
#endif
#if PK_LONG_FLICKS
            case VAL_LONG:
                if (!pk_long_set(data)) {
                    data[0] = id_unhandled;
                }
                break;
#endif
            case VAL_EXTRAS: {
                ext_cfg.ds2_flags         = data[3];
                ext_cfg.ds_straighten_pct = data[4];
                ext_cfg.ds_lock_trigger   = data[5];
                ext_cfg.ds_layer_a        = data[6];
                ext_cfg.ds_layer_b        = data[7];
                for (uint8_t i = 0; i < 4; i++) {
                    ext_cfg.dragact_keys[i] = read_u16_be(&data[8 + i * 2]);
                }
                ext_cfg.dragact_step  = data[16];
                ext_cfg.ts_mods       = data[17];
                ext_cfg.ts_key        = read_u16_be(&data[18]);
                ext_cfg.ts_hold_x10ms = data[20];
                ext_cfg.mode_idle     = data[23];
                if (data[24] != 0) { /* 0: an app that doesn't know these two; keep them */
                    pk_th_table.vertical_pct    = data[24] < PK_VERTICAL_MIN   ? PK_VERTICAL_MIN
                                              : data[24] > PK_VERTICAL_MAX ? PK_VERTICAL_MAX
                                                                           : data[24];
                    pk_th_table.accel_smooth_ms = data[25] > PK_ACCEL_SMOOTH_MAX_MS ? PK_ACCEL_SMOOTH_MAX_MS : data[25];
                }
                ext_cfg.sensor_angle_full = (int16_t)read_u16_be(&data[21]);
                pk_clamp_config();
                pk_apply_runtime_config();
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
