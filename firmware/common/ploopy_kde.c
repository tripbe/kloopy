/* Copyright 2023-2026 Colin Lam (Ploopy Corporation)
 * Copyright 2020 Christopher Courtney, aka Drashna Jael're (@drashna)
 * Copyright 2026 Ploopy KDE Configurator Custom Firmware
 *
 * SPDX-License-Identifier: GPL-2.0-or-later
 */
#include "ploopy_kde.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "via.h"
#include "dynamic_keymap.h"

#include "pk_core.h"
#include "pk_gestures.h"
#include "pk_events.h"
#include "pk_pointer.h"
#include "pk_taphold.h"
#include "pk_terminal.h"
#include "pk_midi.h"
#include "pk_layers.h"
#include "pk_bootguard.h"
#include "pointing_device_accel.h"
#include "dragscroll_straighten.h"
#include "task_switch.h"

#ifndef POINTING_DEVICE_GESTURES_THRESHOLD
#    define POINTING_DEVICE_GESTURES_THRESHOLD 40
#endif

pk_config_t ext_cfg;

bool     custom_drag_scroll_active = false;
bool     sniper_active             = false;
bool     gesture_led_active        = false;
uint32_t last_activity_timer       = 0;

static float custom_scroll_acc_h = 0.0f;
static float custom_scroll_acc_v = 0.0f;
static float sensor_cos          = 1.0f;
static float sensor_sin          = 0.0f;
/* Sub-count remainders of the rotated motion, carried to the next report so slow
 * movement at angles other than multiples of 90 degrees keeps its direction. */
static float rot_acc_x           = 0.0f;
static float rot_acc_y           = 0.0f;

/* Drag scroll sources: a button (momentary / toggle / tap-dance) or automatic
 * (lock LED / layer). custom_drag_scroll_active is their OR. */
static bool     ds_key_active        = false;
static bool     ds_auto_active       = false;
static bool     ds_lock_on           = false;
static bool     ds_layer_on          = false;
static bool     ds_td_locked         = false;
static bool     ds_td_ignore_release = false;
static uint32_t ds_td_press_time     = 0;
static uint32_t ds_td_last_tap       = 0;
static bool     ds_td_have_tap       = false;

/* Drag action: ball movement becomes key taps while PKC_DRAG_ACTION is held */
static bool     dragact_active      = false;
static uint8_t  dragact_set         = 0; /* 1: the second set (pk_more.h) */
static uint32_t dragact_pause_until = 0; /* with dragact_paused */
static bool     dragact_paused      = false;

/* Zoom: while PKC_ZOOM(_CMD) is held, rolling up and down scrolls with this modifier. It is
 * pressed with the first movement, so a short press sends nothing. */
static uint8_t zoom_mod      = 0; /* 0 = not zooming */
static bool    zoom_mod_down = false;
static int32_t dragact_acc_x  = 0;
static int32_t dragact_acc_y  = 0;

/* A ball mode (PK_BALL_*): the same three, but switched on instead of held. */
#define BALL_STILL_MS 40      /* the flick that switched it on must not scroll ... */
#define BALL_STILL_MAX_MS 600 /* ... but a ball that never rests may, after this long */
#define ZOOM_LET_GO_MS 300    /* nobody holds a button: don't keep Ctrl down for the keyboard */
static uint8_t  ball_mode       = PK_BALL_POINTER;
static bool     ball_wait_still = false;
static uint32_t ball_since      = 0;
static uint32_t ball_last_move  = 0;

/* Started by PKC_BALL_KNOB_* or PKC_BALL_SCROLL: stays until that key comes again or the layer is left. */
#define BALL_ROLLED 40 /* counts: the key was held to roll, not pressed to switch on */
static bool     ball_stays     = false;
static uint8_t  ball_knob      = 0; /* the MIDI control, with PK_BALL_KNOB */
static bool     ball_sideways  = false;
static uint8_t  ball_layer     = 0; /* where it was started */
static uint16_t ball_key       = KC_NO; /* held since it started the mode */
static uint32_t ball_key_since = 0;
static uint32_t ball_rolled    = 0; /* counts since then */

#ifndef PK_TAPPING_TERM
#    define PK_TAPPING_TERM 200
#endif

/* =========================================================================
 * Weak device hooks
 * ========================================================================= */

__attribute__((weak)) void pk_device_set_defaults(pk_config_t *cfg) {
    (void)cfg;
}
__attribute__((weak)) void pk_device_apply_runtime(void) {}
__attribute__((weak)) uint8_t pk_device_first_layer(void) {
    return 1;
}
__attribute__((weak)) void pk_device_post_init(void) {}
__attribute__((weak)) bool pk_device_process_record(uint16_t keycode, keyrecord_t *record) {
    (void)keycode;
    (void)record;
    return true;
}
__attribute__((weak)) report_mouse_t pk_device_pointing_task(report_mouse_t mouse_report) {
    return mouse_report;
}
__attribute__((weak)) uint8_t pk_device_led_layer(void) {
    return get_highest_layer(layer_state);
}

/* =========================================================================
 * Helpers: drag scroll, DPI, EEPROM
 * ========================================================================= */

uint16_t pk_clamp_dpi(uint16_t d) {
    if (d < PK_DPI_MIN) return PK_DPI_MIN;
    if (d > PK_DPI_MAX) return PK_DPI_MAX;
    return d;
}

static void pk_update_drag_scroll(void) {
    ds_auto_active = ds_lock_on || ds_layer_on;
    bool active    = ds_key_active || ds_auto_active || ball_mode == PK_BALL_DRAG_SCROLL;
    if (active && !custom_drag_scroll_active) {
        custom_scroll_acc_h = 0.0f;
        custom_scroll_acc_v = 0.0f;
        drgstraight_reset();
    }
    custom_drag_scroll_active = active;
    pk_leds_dirty                = true;
}

void pk_ds_key_set(bool on) {
    ds_key_active = on;
    if (!on) {
        ds_td_locked = false;
    }
    pk_update_drag_scroll();
}

bool pk_ds_key_is_on(void) {
    return ds_key_active;
}

/* 2-bit lock trigger: 0 off, 1 while lit, 2 while unlit */
static bool lock_trigger_hit(uint8_t mode, bool lit) {
    return (mode == 1 && lit) || (mode == 2 && !lit);
}

/* Before the settings are loaded the extras are zero, which would read as
 * "drag scroll on layer 0": keep automatic triggers off until then. */
static bool pk_extras_valid(void) {
    return ext_cfg.magic == PK_CONFIG_MAGIC && ext_cfg.ext2_version == PK_EXT2_VERSION;
}

static void pk_update_lock_trigger(led_t leds) {
    if (!pk_extras_valid()) {
        ds_lock_on = false;
        return;
    }
    uint8_t t  = ext_cfg.ds_lock_trigger;
    ds_lock_on = lock_trigger_hit(t & 0x03, leds.caps_lock) ||
                 lock_trigger_hit((t >> 2) & 0x03, leds.num_lock) ||
                 lock_trigger_hit((t >> 4) & 0x03, leds.scroll_lock);
}

static void pk_update_layer_trigger(layer_state_t state) {
    if (!pk_extras_valid()) {
        ds_layer_on = false;
        return;
    }
    uint8_t top = get_highest_layer(state | default_layer_state);
    ds_layer_on = (ext_cfg.ds_layer_a != DS_LAYER_OFF && ext_cfg.ds_layer_a == top) ||
                  (ext_cfg.ds_layer_b != DS_LAYER_OFF && ext_cfg.ds_layer_b == top);
}

uint16_t pk_current_cpi(void) {
    return sniper_active ? ext_cfg.sniper_dpi : dpi_array[ext_cfg.active_dpi_index];
}

/* Software scale for CPIs below what the sensor supports (e.g. a 300 DPI sniper on
 * the Nano 2's PAW3222, whose minimum is 480): run the sensor at its minimum and
 * scale movement by wanted/minimum, carrying the remainder. */
static float sw_cpi_scale = 1.0f;
static float sw_cpi_acc_x = 0.0f;
static float sw_cpi_acc_y = 0.0f;

void pk_apply_cpi(void) {
    pk_leds_dirty = true; /* the sniper pulse follows sniper_active */
    uint16_t cpi = pk_current_cpi();
    if (cpi < PK_DPI_MIN) {
        sw_cpi_scale = (float)cpi / (float)PK_DPI_MIN;
        cpi          = PK_DPI_MIN;
    } else {
        sw_cpi_scale = 1.0f;
    }
    sw_cpi_acc_x = 0.0f;
    sw_cpi_acc_y = 0.0f;
    pointing_device_set_cpi(cpi);
}

uint16_t pk_clamp_sniper(uint16_t d) {
    if (d < PK_SNIPER_MIN) return PK_SNIPER_MIN;
    if (d > PK_DPI_MAX) return PK_DPI_MAX;
    return d;
}

uint8_t pk_gesture_idle_seconds(void) {
    uint8_t n = ext_cfg.gesture_flags >> 3;
    return n == 0 ? 3 : n == 31 ? 0 : n;
}

void pk_apply_runtime_config(void) {
    /* Sync 5 DPI presets + active CPI */
    for (uint8_t i = 0; i < 5; i++) {
        dpi_array[i] = pk_clamp_dpi(ext_cfg.dpi_presets[i]);
    }
    if (ext_cfg.active_dpi_index > 4) {
        ext_cfg.active_dpi_index = 1;
    }
    keyboard_config.dpi_config = ext_cfg.active_dpi_index;
    pk_apply_cpi();

    /* Sync sensor rotation */
    float rad  = (float)ext_cfg.sensor_angle_full * (float)(M_PI / 180.0);
    sensor_cos = cosf(rad);
    sensor_sin = sinf(rad);
    rot_acc_x  = 0.0f;
    rot_acc_y  = 0.0f;

    /* Sync gesture threshold */
    pk_gesture_set_threshold(ext_cfg.gesture_threshold >= 10 ? ext_cfg.gesture_threshold : 40);
    pk_gesture_set_idle(pk_gesture_idle_seconds());

    pk_pointer_apply(); /* acceleration and vertical speed */

    /* Keep ploopyco.c's internal drag scroll off so we handle tunable drag scroll here */
    is_drag_scroll = false;

    /* Extras */
    drgstraight_set_sensitivity(ext_cfg.ds_straighten_pct);
    taskswitch_configure(ext_cfg.ts_mods, ext_cfg.ts_key, (uint16_t)ext_cfg.ts_hold_x10ms * 10);
    pk_update_lock_trigger(host_keyboard_led_state());
    pk_update_layer_trigger(layer_state);
    pk_update_drag_scroll();

    pk_device_apply_runtime();
    pk_refresh_leds();
}

static void pk_set_ext2_defaults(void) {
    ext_cfg.ext2_version      = PK_EXT2_VERSION;
    ext_cfg.ds2_flags         = 0;
    ext_cfg.ds_straighten_pct = 0;
    ext_cfg.ds_lock_trigger   = 0;
    ext_cfg.ds_layer_a        = DS_LAYER_OFF;
    ext_cfg.ds_layer_b        = DS_LAYER_OFF;
    ext_cfg.dragact_keys[0]   = KC_VOLU;      /* up */
    ext_cfg.dragact_keys[1]   = KC_VOLD;      /* down */
    ext_cfg.dragact_keys[2]   = LCG(KC_LEFT); /* left:  KDE previous desktop */
    ext_cfg.dragact_keys[3]   = LCG(KC_RGHT); /* right: KDE next desktop */
    ext_cfg.dragact_step      = 60;
    ext_cfg.ts_mods           = MOD_LALT;
    ext_cfg.ts_key            = KC_TAB;
    ext_cfg.ts_hold_x10ms     = 100; /* 1 s */
    ext_cfg.sensor_angle_full = ext_cfg.sensor_angle_deg;
    ext_cfg.mode_idle         = 0;
}

static void pk_set_led_ext_defaults(void) {
    ext_cfg.led_ext      = LED_EXT_SET | LED_EXT_LAYER_FX | LED_EXT_DIRS;
    memset(ext_cfg.dir_colors, 0, sizeof(ext_cfg.dir_colors)); /* DIR_COLOR_LAYER */
    memset(ext_cfg.layer_fx, 0, sizeof(ext_cfg.layer_fx)); /* LAYER_FX_AUTO */
    ext_cfg.sniper_hs[0] = 0; /* white */
    ext_cfg.sniper_hs[1] = 0;
    ext_cfg.caps_hs[0]   = 43; /* yellow */
    ext_cfg.caps_hs[1]   = 255;
}

void pk_set_factory_defaults(void) {
    memset(&ext_cfg, 0, sizeof(ext_cfg));
    ext_cfg.magic = PK_CONFIG_MAGIC;

    /* Wheels: all layers inherit; devices with wheels override in pk_device_set_defaults() */
    ext_cfg.vert_speed_div    = 4;
    ext_cfg.horiz_speed_div   = 2;
    ext_cfg.keycode_tick_size = 360;
    ext_cfg.volume_tick_size  = 200;
    ext_cfg.deadzone          = 128;
    ext_cfg.wheel_flags       = 0x04; /* suppress_while_pressed = true, auto hi-res */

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
    ext_cfg.led_flags              = 0x0F; /* enabled + blink + drag_scroll color + fade */
    ext_cfg.led_idle_timeout_div10 = 0;
    const uint8_t default_hs[8][2] = {
        {150, 230}, /* L0 Blue */
        {85, 240},  /* L1 Green */
        {0, 245},   /* L2 Red */
        {195, 220}, /* L3 KDE Purple */
        {128, 240}, /* L4 Cyan */
        {28, 245},  /* L5 Amber */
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

    pk_set_led_ext_defaults();

    /* Hardware & Sensor */
    ext_cfg.hw_flags              = HW_FLAG_DRAG_TOGGLE | HW_FLAG_DRAG_INV_V;
    ext_cfg.drag_scroll_div_v_x10 = 3;  /* 0.3 */
    ext_cfg.drag_scroll_div_h_x10 = 10; /* 1.0 */
    ext_cfg.active_dpi_index      = 1;  /* 900 DPI */
    ext_cfg.dpi_presets[0]        = pk_clamp_dpi(600);
    ext_cfg.dpi_presets[1]        = pk_clamp_dpi(900);
    ext_cfg.dpi_presets[2]        = pk_clamp_dpi(1200);
    ext_cfg.dpi_presets[3]        = pk_clamp_dpi(1600);
    ext_cfg.dpi_presets[4]        = pk_clamp_dpi(2400);
    ext_cfg.sniper_dpi            = pk_clamp_sniper(300);
    ext_cfg.sensor_angle_deg      = 0;
    ext_cfg.accel_takeoff_x10     = 20;
    ext_cfg.accel_growth_x100     = 25;
    ext_cfg.accel_offset_x10      = 22;
    ext_cfg.accel_limit_x100      = 20;

    pk_set_ext2_defaults();
    pk_device_set_defaults(&ext_cfg);
}

void pk_save_config(void) {
    pk_taphold_save();
#if PK_OPT_MORE_SETTINGS
    pk_more_save();
#endif
    ext_cfg.magic = PK_CONFIG_MAGIC;
    eeconfig_update_user_datablock(&ext_cfg, 0, sizeof(ext_cfg));
    keyboard_config.dpi_config = ext_cfg.active_dpi_index;
    eeconfig_update_kb(keyboard_config.raw);
}

static uint16_t at_least(uint16_t v, uint16_t min) {
    return v < min ? min : v;
}

/* For what the computer sends and for what is stored: a Sniper DPI of 0 would freeze the pointer,
 * an acceleration takeoff of 0 divides by zero. Changes nothing in the storage. */
void pk_clamp_config(void) {
    ext_cfg.vert_speed_div    = at_least(ext_cfg.vert_speed_div, 1);
    ext_cfg.horiz_speed_div   = at_least(ext_cfg.horiz_speed_div, 1);
    ext_cfg.keycode_tick_size = at_least(ext_cfg.keycode_tick_size, 40);
    ext_cfg.volume_tick_size  = at_least(ext_cfg.volume_tick_size, 40);
    ext_cfg.deadzone          = at_least(ext_cfg.deadzone, 36);
    if (ext_cfg.deadzone > PK_DEADZONE_MAX) ext_cfg.deadzone = PK_DEADZONE_MAX;
    for (uint8_t i = 0; i < 8; i++) {
        ext_cfg.wheel_layers[i].left_mode &= 0x07;
        ext_cfg.wheel_layers[i].right_mode &= 0x07;
    }
    ext_cfg.gesture_threshold = at_least(ext_cfg.gesture_threshold, 10);

    ext_cfg.drag_scroll_div_v_x10 = at_least(ext_cfg.drag_scroll_div_v_x10, 1);
    ext_cfg.drag_scroll_div_h_x10 = at_least(ext_cfg.drag_scroll_div_h_x10, 1);
    if (ext_cfg.active_dpi_index > 4) ext_cfg.active_dpi_index = 1;
    for (uint8_t i = 0; i < 5; i++) {
        ext_cfg.dpi_presets[i] = pk_clamp_dpi(ext_cfg.dpi_presets[i]);
    }
    ext_cfg.sniper_dpi        = pk_clamp_sniper(ext_cfg.sniper_dpi);
    ext_cfg.accel_takeoff_x10 = at_least(ext_cfg.accel_takeoff_x10, 1);
    ext_cfg.accel_growth_x100 = at_least(ext_cfg.accel_growth_x100, 1);
    ext_cfg.accel_offset_x10  = at_least(ext_cfg.accel_offset_x10, 1);
    ext_cfg.accel_limit_x100  = at_least(ext_cfg.accel_limit_x100, 1);

    if (ext_cfg.ds_straighten_pct > 100) ext_cfg.ds_straighten_pct = 100;
    ext_cfg.ds_lock_trigger &= 0x3F;
    if (ext_cfg.ds_layer_a > 7) ext_cfg.ds_layer_a = DS_LAYER_OFF;
    if (ext_cfg.ds_layer_b > 7) ext_cfg.ds_layer_b = DS_LAYER_OFF;
    ext_cfg.dragact_step = at_least(ext_cfg.dragact_step, 5);
    if (ext_cfg.ts_mods == 0) ext_cfg.ts_mods = MOD_LALT;
    ext_cfg.ts_key &= 0xFF;
    if (ext_cfg.mode_idle == 0xFF) ext_cfg.mode_idle = 0;
    if (ext_cfg.sensor_angle_full > 180) ext_cfg.sensor_angle_full = 180;
    if (ext_cfg.sensor_angle_full < -180) ext_cfg.sensor_angle_full = -180;
    ext_cfg.sensor_angle_deg = pk_angle_int8();
}

/* The sensor angle as far as protocol v1's signed byte can say it. */
int8_t pk_angle_int8(void) {
    int16_t a = ext_cfg.sensor_angle_full;
    return (int8_t)(a > 127 ? 127 : (a < -128 ? -128 : a));
}

void pk_load_config(void) {
    eeconfig_read_user_datablock(&ext_cfg, 0, sizeof(ext_cfg));
    if (ext_cfg.mode_idle == 0xFF) ext_cfg.mode_idle = 0;
    if (ext_cfg.led_pulse == 0xFF) ext_cfg.led_pulse = 0; /* never written by older firmware */
    if (!(ext_cfg.led_ext & LED_EXT_SET) || ext_cfg.led_ext == 0xFF) {
        pk_set_led_ext_defaults(); /* neither was this; stored with the next save */
    }
    if (!(ext_cfg.led_ext & LED_EXT_LAYER_FX)) {
        memset(ext_cfg.layer_fx, 0, sizeof(ext_cfg.layer_fx));
        ext_cfg.led_ext |= LED_EXT_LAYER_FX;
    }
    if (!(ext_cfg.led_ext & LED_EXT_DIRS)) {
        memset(ext_cfg.dir_colors, 0, sizeof(ext_cfg.dir_colors));
        ext_cfg.led_ext |= LED_EXT_DIRS;
    }
    if (ext_cfg.magic != PK_CONFIG_MAGIC) {
        pk_set_factory_defaults();
        pk_save_config();
    } else if (ext_cfg.ext2_version != PK_EXT2_VERSION) {
        /* Settings from protocol v1 firmware: keep them, add extras defaults */
        pk_set_ext2_defaults();
        pk_save_config();
    }
    pk_clamp_config();
    pk_apply_runtime_config();
}

/* Prevent drashna/pointing_device_accel from trying to use VIA_EEPROM_CUSTOM_CONFIG_SIZE=0 */
void pointing_device_config_update(pointing_device_accel_config_t *config) {
    (void)config;
}
void pointing_device_config_read(pointing_device_accel_config_t *config) {
    (void)config;
}

/* =========================================================================
 * Gestures, Layer Changes, Lifecycle & Keycodes
 * ========================================================================= */

/* PKC_CLICK_GESTURE: press starts a gesture; on release the gestures module decides
 * on its next pointing task. If it fires a gesture, that clears the pending click;
 * if the ball moved less than the threshold, housekeeping sends the click. */
#define CLICK_GESTURE_RESOLVE_MS 30
static bool     click_gesture_pending = false;
static bool     click_gesture_plain   = false; /* gestures off: an ordinary left button */
static uint32_t click_gesture_release = 0;

uint8_t pk_gesture_layer(void) {
    return get_highest_layer(layer_state | default_layer_state);
}

uint8_t pk_gesture_flags(void) {
    return ext_cfg.gesture_flags;
}

/* The LED shows gestures while a gesture button is held or the ball makes them by itself. */
static bool gesture_key_down = false;

static void pk_gesture_led_sync(void) {
    bool on = gesture_key_down || (pk_gesture_auto_get() != PK_GESTURE_AUTO_OFF && ball_mode == PK_BALL_POINTER);
    if (on != gesture_led_active) {
        gesture_led_active = on;
        pk_leds_dirty         = true;
    }
}

/* Layers where the ball makes gestures (pk_more.h): switched on when the layer comes on top,
 * off when it leaves. The keys still work meanwhile, e.g. to get the pointer back. */
static void pk_gesture_layer_task(void) {
#if PK_OPT_MORE_SETTINGS
    static uint8_t           was_on = 0; /* the layer, 0 = none */
    static pk_gesture_auto_t before = PK_GESTURE_AUTO_OFF;
    uint8_t                  layer  = pk_gesture_layer();
    /* never the base layer: 1 on an A+ set up for the left hand, whose pointer would be dead
     * from the start */
    uint8_t     base   = (ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) ? 1 : 0;
    bool        on     = layer > base && layer < 8 && (pk_more.gesture_layers & (1 << layer)) &&
              (ext_cfg.gesture_flags & 0x01);
    /* Another gesture layer, or practice or a single flick that is over: the layer's gestures come back.
     * "Gestures on / off" on the layer does give the pointer back. */
    bool again = pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF && (layer != was_on || before >= PK_GESTURE_AUTO_ONCE);
    if (on && (!was_on || again)) {
        pk_gesture_auto_keep_on();
    } else if (!on && was_on) {
        pk_gesture_auto_off();
    }
    was_on = on ? layer : 0;
    before = pk_gesture_auto_get();
#endif
}

static void pk_zoom_set(uint8_t mod) {
    if (zoom_mod_down) {
        unregister_mods(zoom_mod);
        zoom_mod_down = false;
    }
    zoom_mod            = mod;
    custom_scroll_acc_h = 0.0f;
    custom_scroll_acc_v = 0.0f;
}

uint8_t pk_ball_mode(void) {
    return ball_mode;
}

uint8_t pk_ball_knob(void) {
    return ball_mode == PK_BALL_KNOB ? ball_knob : 0;
}

bool pk_ball_stays(void) {
    return ball_stays;
}

bool pk_ball_sideways(void) {
    return ball_mode == PK_BALL_KNOB && ball_sideways;
}

uint8_t pk_ball_mode_idle_s(void) {
    if (ball_stays || ext_cfg.mode_idle == PK_BALL_IDLE_NEVER) {
        return 0;
    }
    return ext_cfg.mode_idle ? ext_cfg.mode_idle : PK_BALL_IDLE_DEFAULT_S;
}

/* What turning a wheel does now, when the knob the ball turns has something for it; else unchanged */
void pk_ball_wheel(bool right, uint8_t *mode, uint16_t *cw, uint16_t *ccw) {
    if (ball_mode != PK_BALL_KNOB) {
        return;
    }
    uint8_t n = pk_midi_wheel(ball_knob, right);
    if (n != ball_knob) {
        *mode = WHEEL_MODE_CUSTOM_KEYS;
        *cw   = PKC_MIDI_FIRST + 2 * n;
        *ccw  = *cw + 1;
    }
}

static bool is_drag_scroll_key(uint16_t keycode) {
    return keycode == PKC_DRAG_SCROLL || keycode == DRAG_SCROLL || keycode == PKC_DRAG_SCROLL_TD ||
           keycode == PKC_TGL_DRAG_SCRL;
}

static void ball_mode_change(uint8_t mode) {
    ball_stays = false;
    ball_key   = KC_NO;
    if (mode != PK_BALL_POINTER && pk_gesture_auto_get() >= PK_GESTURE_AUTO_LEARN) {
        pk_gesture_auto_off();
    }
    /* whatever was on or held; its release changes nothing more */
    ball_mode = mode;
    pk_zoom_set(mode == PK_BALL_ZOOM ? MOD_BIT(KC_LCTL) : mode == PK_BALL_ZOOM_CMD ? MOD_BIT(KC_LGUI) : 0);
    dragact_active  = mode == PK_BALL_DRAG_ACTION || mode == PK_BALL_DRAG_ACTION_2;
    dragact_set     = mode == PK_BALL_DRAG_ACTION_2 ? 1 : 0;
    dragact_paused  = false;
    dragact_acc_x   = 0;
    dragact_acc_y   = 0;
    ball_wait_still = mode != PK_BALL_POINTER;
    ball_since      = timer_read32();
    ball_last_move  = ball_since;
    pk_ds_key_set(false); /* also updates drag scroll and the LEDs */
    pk_gesture_led_sync();
    pk_trigger_blink(mode != PK_BALL_POINTER ? 1 : 2);
}

/* False: there is no such mode in this firmware, or it needs a key (PK_BALL_KNOB). */
bool pk_ball_mode_set(uint8_t mode) {
    if (mode > PK_BALL_ZOOM_CMD || (mode == PK_BALL_DRAG_ACTION_2 && !PK_OPT_MORE_SETTINGS)) {
        return false;
    }
    if (mode != ball_mode) {
        ball_mode_change(mode);
    }
    return true;
}

static void ball_key_process(uint16_t keycode, bool pressed) {
    if (!pressed) {
        if (keycode == ball_key) {
            ball_key = KC_NO;
            if (ball_rolled >= BALL_ROLLED && timer_elapsed32(ball_key_since) >= PK_TAPPING_TERM) {
                pk_ball_mode_set(PK_BALL_POINTER);
            }
        }
        return;
    }
    uint8_t mode = keycode == PKC_BALL_SCROLL ? PK_BALL_DRAG_SCROLL : PK_BALL_KNOB;
    uint8_t knob = keycode == PKC_BALL_SCROLL ? 0 : (keycode - PKC_BALL_KNOB_FIRST) % 16;
    bool    side = keycode >= PKC_BALL_SIDE_FIRST && keycode <= PKC_BALL_SIDE_LAST;
    if (ball_mode == mode && pk_ball_knob() == knob && pk_ball_sideways() == side) {
        pk_ball_mode_set(PK_BALL_POINTER);
        return;
    }
    if (mode == PK_BALL_KNOB && !pk_midi_is_knob(knob)) {
        return; /* empty or a note: the pointer would be dead for nothing */
    }
    ball_mode_change(mode);
    ball_knob      = knob;
    ball_sideways  = side;
    ball_stays     = true;
    ball_layer     = get_highest_layer(layer_state);
    ball_key       = keycode;
    ball_key_since = timer_read32();
    ball_rolled    = 0;
}

/* Keys that use the ball themselves while they are held */
static bool is_held_ball_key(uint16_t keycode) {
    return is_drag_scroll_key(keycode) || keycode == PKC_ZOOM || keycode == PKC_ZOOM_CMD || keycode == PKC_DRAG_ACTION ||
           keycode == PKC_DRAG_ACTION_2;
}

/* With every pointing report, before the ball's movement is used. */
static void pk_ball_mode_motion(report_mouse_t *mouse_report) {
    if (ball_mode == PK_BALL_POINTER) {
        return;
    }
    bool moved = mouse_report->x != 0 || mouse_report->y != 0;
    if (ball_wait_still) {
        if (timer_elapsed32(ball_since) >= BALL_STILL_MAX_MS ||
            (!moved && timer_elapsed32(ball_last_move) >= BALL_STILL_MS)) {
            ball_wait_still = false;
        } else {
            mouse_report->x = 0;
            mouse_report->y = 0;
        }
    }
    if (moved) {
        ball_last_move = timer_read32();
        ball_rolled += abs(mouse_report->x) + abs(mouse_report->y); /* 0 while it waits for the ball to rest */
    }
}

static void pk_ball_mode_housekeeping(void) {
    if (ball_mode == PK_BALL_POINTER) {
        return;
    }
    if (ball_stays && get_highest_layer(layer_state) != ball_layer) {
        pk_ball_mode_set(PK_BALL_POINTER);
        return;
    }
    uint32_t rest = timer_elapsed32(ball_last_move);
    if (zoom_mod_down && rest >= ZOOM_LET_GO_MS) {
        unregister_mods(zoom_mod); /* the next movement presses it again */
        zoom_mod_down = false;
    }
    uint8_t idle = pk_ball_mode_idle_s();
    if (idle != 0 && rest >= (uint32_t)idle * 1000) {
        pk_ball_mode_set(PK_BALL_POINTER);
    }
}

#if PK_LONG_FLICKS
/* The long action of a direction, or KC_NO. Looked up like the short one, from the top layer down;
 * a layer with a short action of its own hides the long ones below it. */
static uint16_t pk_long_key(uint8_t direction) {
    layer_state_t layers = layer_state | default_layer_state;
    uint8_t       col    = PK_GESTURE_CELL_COL + direction;
    if ((ext_cfg.gesture_flags & 0x04) && (direction & 0x01)) {
        return KC_NO; /* four directions only */
    }
    for (int8_t layer = 7; layer >= 0; layer--) {
        if (layer >= DYNAMIC_KEYMAP_LAYER_COUNT || !((layers >> layer) & 1 || layer == 0)) {
            continue;
        }
        uint16_t kc = pk_more.long_keys[layer][direction];
        if (kc != KC_NO) {
            return kc;
        }
        if (keymap_key_to_keycode(layer, MAKE_KEYPOS(0, col)) != KC_TRNS) {
            return KC_NO;
        }
    }
    return KC_NO;
}
#endif

uint16_t pk_long_limit(void) {
#if PK_LONG_FLICKS
    if (pk_more.long_flags & PK_LONG_ON) {
        return pk_more.long_limit ? pk_more.long_limit : PK_LONG_DEFAULT;
    }
#endif
    return 0;
}

uint8_t pk_long_directions(void) {
    uint8_t mask = 0;
#if PK_LONG_FLICKS
    for (uint8_t i = 0; i < 8; i++) {
        mask |= pk_long_key(i) != KC_NO ? 1 << i : 0;
    }
#endif
    return mask;
}

bool pk_gesture_fire(uint8_t direction, bool is_long) {
    click_gesture_pending = false; /* a gesture fired (or was filtered): no click */
    pk_taphold_gesture_fired();
    if (!(ext_cfg.gesture_flags & 0x01) || direction >= 8) {
        return false;
    }
    /* Optional 4-way cardinal lock (ignores odd diagonal slices 1,3,5,7) */
    if ((ext_cfg.gesture_flags & 0x04) && (direction & 0x01)) {
        return false;
    }
#if PK_LONG_FLICKS
    uint16_t long_kc = is_long ? pk_long_key(direction) : KC_NO;
    if (long_kc != KC_NO) {
        pk_tap_action(long_kc);
        if (ext_cfg.gesture_flags & 0x02) {
            pk_trigger_blink(1);
        }
        return true;
    }
#else
    (void)is_long;
#endif
#if PK_OPT_LAYER_GESTURES
    /* A tap of the direction's virtual cell, through QMK's normal key handling: layers
     * (TO/TG/MO), transparency, macros and Kloopy's own keycodes all work as gestures. */
    uint8_t  col = PK_GESTURE_CELL_COL + direction;
    uint16_t kc  = keymap_key_to_keycode(layer_switch_get_layer(MAKE_KEYPOS(0, col)), MAKE_KEYPOS(0, col));
    if (kc != KC_NO) {
        action_exec(MAKE_KEYEVENT(0, col, true));
        action_exec(MAKE_KEYEVENT(0, col, false));
    }
#else
    uint16_t kc = ext_cfg.gesture_keycodes[direction];
    if (kc != KC_NO) {
        pk_tap_action(kc);
    }
#endif
    if (ext_cfg.gesture_flags & 0x02) {
        pk_trigger_blink(1);
    }
    return kc != KC_NO;
}

layer_state_t layer_state_set_user(layer_state_t state) {
    pk_update_layer_trigger(state);
    pk_update_drag_scroll(); /* LED refresh is deferred, so it sees the new layer */
    return state;
}

bool led_update_user(led_t led_state) {
    pk_update_lock_trigger(led_state);
    pk_update_drag_scroll();
    pk_leds_dirty = true; /* the Caps Lock colour */
    return true;
}

/* After a flash that changed the layer count or the button map's width, the stored button
 * map and macros are shifted garbage: reset both to the firmware defaults. Kloopy restores
 * the user's copy. */
static void pk_check_layer_count(void) {
    if (ext_cfg.keymap_layers == PK_KEYMAP_SHAPE) {
        return;
    }
    if (ext_cfg.keymap_layers != 0 && ext_cfg.keymap_layers != 0xFF) {
        dynamic_keymap_reset();
        dynamic_keymap_macro_reset();
    }
    ext_cfg.keymap_layers = PK_KEYMAP_SHAPE;
    pk_save_config();
}

void eeconfig_init_user(void) {
    pk_set_factory_defaults();
    pk_save_config();
    pk_apply_runtime_config();
}

void keyboard_post_init_user(void) {
    pk_device_post_init();
    last_activity_timer = timer_read32();
    pk_load_config();
    pk_taphold_load();
#if PK_OPT_MORE_SETTINGS
    pk_more_load();
#endif
    pk_check_layer_count();
}

void housekeeping_task_user(void) {
    if (!(ext_cfg.gesture_flags & 0x01)) {
        pk_gesture_auto_off(); /* gestures were switched off meanwhile */
    }
    pk_gesture_layer_task();
    if (pk_gesture_auto_get() >= PK_GESTURE_AUTO_LEARN && !pk_events_active()) {
        pk_gesture_auto_off(); /* the guide that started it is gone */
    }
    pk_ball_mode_housekeeping();
    pk_events_housekeeping(); /* after everything that switches the mode or the layer */
    pk_events_layer_task();
    pk_gesture_led_sync();
    taskswitch_housekeeping();
    pk_taphold_housekeeping();

    if (click_gesture_pending && timer_elapsed32(click_gesture_release) >= CLICK_GESTURE_RESOLVE_MS) {
        click_gesture_pending = false;
        tap_code16(MS_BTN1);
    }

    pk_leds_task();

    pk_bootguard_housekeeping();
    pk_blink_task();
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

/* Any change to the button map, macros or (custom channel) slots ends an open bootloader
 * confirmation window, so a program can't rearrange things during a user's hold. */
bool via_command_kb(uint8_t *data, uint8_t length) {
    switch (data[0]) {
        case id_dynamic_keymap_set_keycode:
        case id_dynamic_keymap_reset:
        case id_dynamic_keymap_macro_set_buffer:
        case id_dynamic_keymap_macro_reset:
        case id_dynamic_keymap_set_buffer:
        case id_dynamic_keymap_set_encoder:
        case id_custom_set_value:
        case id_custom_save: /* asking for the bootloader starts a new window right after this */
        case id_eeprom_reset:
            pk_bootguard_cancel();
            break;
        default:
            break;
    }
    return false; /* VIA handles the command as usual */
}

/* Whether a layer has any key of its own; an empty one would look like the base layer. */
static bool layer_in_use(uint8_t layer) {
    for (uint8_t row = 0; row < MATRIX_ROWS; row++) {
        for (uint8_t col = 0; col < MATRIX_COLS; col++) {
            uint16_t kc = keymap_key_to_keycode(layer, MAKE_KEYPOS(row, col));
            if (kc != KC_TRNS && kc != KC_NO) {
                return true;
            }
        }
    }
    return false;
}

/* PKC_LAYER_UP/DOWN: from the highest active layer to the next one in use, round through the
 * base layer. Only that layer is on then, on top of the base layer for the handedness. */
static void layer_step(bool up) {
    uint32_t used = 0;
    for (uint8_t i = 0; i < DYNAMIC_KEYMAP_LAYER_COUNT; i++) {
        used |= layer_in_use(i) ? 1UL << i : 0;
    }
    uint8_t layer = pk_layer_next(get_highest_layer(layer_state), pk_device_first_layer(),
                                  DYNAMIC_KEYMAP_LAYER_COUNT, used, up);
    layer_clear();
    pk_device_apply_runtime();
    if (layer > 0) {
        layer_on(layer);
    }
}

/* Whether a real button press now only gives the pointer back: always while learning, with the
 * setting also for "Gestures on / off". Not where the layer makes the gestures: its buttons have
 * to work. And not while a ball mode interrupts them: the button ends that first. */
static bool button_ends_gestures(void) {
    pk_gesture_auto_t mode = pk_gesture_auto_get();
    return mode >= PK_GESTURE_AUTO_LEARN ||
           (mode == PK_GESTURE_AUTO_ON && (ext_cfg.ds2_flags & DS2_FLAG_BUTTON_ENDS_GESTURES) &&
            !pk_gesture_auto_kept() && ball_mode == PK_BALL_POINTER);
}

bool process_record_user(uint16_t keycode, keyrecord_t *record) {
    last_activity_timer = timer_read32();

    /* Optionally end a button-started drag scroll when any other key is pressed */
    if (record->event.pressed && ds_key_active && (ext_cfg.ds2_flags & DS2_FLAG_END_ON_KEYPRESS) &&
        !is_drag_scroll_key(keycode) && !pk_taphold_can(keycode, is_drag_scroll_key)) {
        pk_ds_key_set(false);
    }

    if (!pk_bootguard_process(keycode, record)) {
        return false;
    }

    /* Learning gestures (started by the guide), and "Gestures on / off" with that setting: any real
     * button gives the pointer back, and does nothing else. The gesture cells are pressed by the gestures themselves. */
    static uint8_t learn_ended_by = 0xFF; /* its release is swallowed too */
#if PK_OPT_LAYER_GESTURES
    bool real_button = record->event.key.col < PK_GESTURE_CELL_COL;
#else
    bool real_button = record->event.key.col < MATRIX_COLS; /* not pk_tap_action() */
#endif
    if (real_button && record->event.pressed && button_ends_gestures()) {
        learn_ended_by = record->event.key.col;
        pk_gesture_auto_off();
        return false;
    }
    if (!record->event.pressed && record->event.key.col == learn_ended_by) {
        learn_ended_by = 0xFF;
        return false;
    }

    /* A ball mode: any real button only ends it. Another mode's key switches over. */
    static uint8_t mode_ended_by = 0xFF;
    if (ball_stays && record->event.pressed && is_held_ball_key(keycode)) {
        pk_ball_mode_set(PK_BALL_POINTER); /* and then do their own */
    }
    if (real_button && record->event.pressed && ball_mode != PK_BALL_POINTER && !ball_stays &&
        (keycode < PKC_BALL_KNOB_FIRST || keycode > PKC_BALL_SCROLL) &&
        (keycode < PKC_MODE_DRAG_SCROLL || keycode > PKC_MODE_ZOOM_CMD)) {
        mode_ended_by = record->event.key.col;
        pk_ball_mode_set(PK_BALL_POINTER);
        return false;
    }
    if (!record->event.pressed && record->event.key.col == mode_ended_by) {
        mode_ended_by = 0xFF;
        return false;
    }

    if (!pk_taphold_process(keycode, record)) {
        return false; /* tells the guide itself, once it knows which action it is */
    }
    if (real_button && record->event.pressed) {
        uint8_t what = PK_EVT_BUTTON_PRESS;
        if (IS_QK_MOD_TAP(keycode) || IS_QK_LAYER_TAP(keycode)) {
            what = record->tap.count ? PK_EVT_BUTTON_TAP : PK_EVT_BUTTON_HOLD;
        }
        pk_events_button(record->event.key, layer_switch_get_layer(record->event.key), what);
    }

    /* "Next flick is a gesture": another button means the user changed their mind */
    if (record->event.pressed && keycode != PKC_GESTURE_ONCE && pk_gesture_auto_get() == PK_GESTURE_AUTO_ONCE) {
        pk_gesture_auto_off();
    }

    if (pk_terminal_process(keycode, record->event.pressed)) {
        return false;
    }
    if (pk_midi_process(keycode, record->event.pressed)) {
        return false;
    }

    switch (keycode) {
        case PKC_GESTURE_LOCK:
        case PKC_GESTURE_ONCE:
            if (record->event.pressed) {
                pk_gesture_auto_t want = keycode == PKC_GESTURE_LOCK ? PK_GESTURE_AUTO_ON : PK_GESTURE_AUTO_ONCE;
                bool              on   = pk_gesture_auto_get() != want && (ext_cfg.gesture_flags & 0x01);
                pk_gesture_auto_set(on ? want : PK_GESTURE_AUTO_OFF);
                pk_gesture_led_sync();
            }
            return false;

        case PKC_LAYER_UP:
        case PKC_LAYER_DOWN:
            if (record->event.pressed) {
                layer_step(keycode == PKC_LAYER_UP);
            }
            return false;

        case PKC_MODE_DRAG_SCROLL ... PKC_MODE_ZOOM_CMD:
            if (record->event.pressed) {
                uint8_t want = keycode - PKC_MODE_DRAG_SCROLL + PK_BALL_DRAG_SCROLL;
                pk_ball_mode_set(ball_mode == want ? PK_BALL_POINTER : want);
            }
            return false;

        case PKC_BALL_KNOB_FIRST ... PKC_BALL_SCROLL:
            ball_key_process(keycode, record->event.pressed);
            return false;

        case PKC_ZOOM:
        case PKC_ZOOM_CMD:
            if (!record->event.pressed && ball_mode != PK_BALL_POINTER) {
                return false; /* held when a mode was switched on */
            }
            pk_zoom_set(!record->event.pressed ? 0 : keycode == PKC_ZOOM ? MOD_BIT(KC_LCTL) : MOD_BIT(KC_LGUI));
            return false;

        case PKC_TGL_DRAG_SCRL:
            if (record->event.pressed) {
                ext_cfg.hw_flags ^= HW_FLAG_DRAG_TOGGLE;
                pk_ds_key_set(false);
                pk_save_config();
                pk_trigger_blink((ext_cfg.hw_flags & HW_FLAG_DRAG_TOGGLE) ? 1 : 2);
            }
            return false;

        case PKC_GESTURE:
            /* Only the press depends on the enable flag: a release must always end the
             * gesture, or switching gestures off while the key is held would freeze the
             * pointer until the next press. */
            if (record->event.pressed) {
                if (ext_cfg.gesture_flags & 0x01) {
                    pk_gesture_start();
                    gesture_key_down = true;
                    pk_gesture_led_sync();
                }
            } else if (gesture_key_down) {
                pk_gesture_end();
                gesture_key_down = false;
                pk_gesture_led_sync();
            }
            return false;

        case PKC_DRAG_SCROLL:
        case DRAG_SCROLL:
            if (ext_cfg.hw_flags & HW_FLAG_DRAG_TOGGLE) {
                if (record->event.pressed) {
                    pk_ds_key_set(!ds_key_active);
                }
            } else {
                pk_ds_key_set(record->event.pressed);
            }
            return false;

        case PKC_DRAG_SCROLL_TD:
            /* hold = momentary; double-tap = lock on; any tap while locked = unlock */
            if (record->event.pressed) {
                if (ds_td_locked) {
                    pk_ds_key_set(false);
                    ds_td_ignore_release = true;
                    ds_td_have_tap       = false;
                } else {
                    bool second_tap = ds_td_have_tap && timer_elapsed32(ds_td_last_tap) < PK_TAPPING_TERM;
                    pk_ds_key_set(true);
                    ds_td_locked     = second_tap;
                    ds_td_have_tap   = false;
                    ds_td_press_time = timer_read32();
                    if (second_tap) {
                        pk_trigger_blink(1);
                    }
                }
            } else {
                if (ds_td_ignore_release) {
                    ds_td_ignore_release = false;
                } else if (!ds_td_locked) {
                    if (timer_elapsed32(ds_td_press_time) < PK_TAPPING_TERM) {
                        ds_td_have_tap = true;
                        ds_td_last_tap = timer_read32();
                    }
                    pk_ds_key_set(false);
                }
            }
            return false;

        case PKC_CLICK_GESTURE:
            if (record->event.pressed) {
                click_gesture_pending = false;
                click_gesture_plain   = !(ext_cfg.gesture_flags & 0x01);
                if (click_gesture_plain) {
                    register_code16(MS_BTN1); /* gestures off: click and drag as usual */
                } else {
                    pk_gesture_start();
                    gesture_key_down = true;
                    pk_gesture_led_sync();
                }
            } else if (click_gesture_plain) {
                unregister_code16(MS_BTN1);
                click_gesture_plain = false;
            } else {
                pk_gesture_end();
                gesture_key_down = false;
                pk_gesture_led_sync();
                click_gesture_pending = true;
                click_gesture_release = timer_read32();
            }
            return false;

#if PK_OPT_MORE_SETTINGS
        case PKC_DRAG_ACTION_2:
#endif
        case PKC_DRAG_ACTION:
            if (!record->event.pressed && ball_mode != PK_BALL_POINTER) {
                return false; /* as above */
            }
            dragact_active = record->event.pressed;
            dragact_set    = keycode == PKC_DRAG_ACTION ? 0 : 1;
            dragact_paused = false;
            dragact_acc_x  = 0;
            dragact_acc_y  = 0;
            return false;

        case PKC_TASK_NEXT:
        case PKC_TASK_PREV:
            if (record->event.pressed) {
                taskswitch_press(keycode == PKC_TASK_PREV);
            } else {
                taskswitch_release();
            }
            return false;

        case PKC_SNIPER_TOGGLE:
            if (record->event.pressed) {
                sniper_active = !sniper_active;
                pk_apply_cpi();
                pk_trigger_blink(sniper_active ? 1 : 2);
            }
            return false;

        case PKC_BLINKY_DPI_CONFIG:
        case DPI_CONFIG:
            if (record->event.pressed) {
                ext_cfg.active_dpi_index = (ext_cfg.active_dpi_index + 1) % 5;
                pk_save_config();
                pk_apply_runtime_config();
                pk_trigger_blink(ext_cfg.active_dpi_index + 1);
            }
            return false;

        case PKC_SNIPER:
            sniper_active = record->event.pressed;
            pk_apply_cpi();
            return false;

        default:
            return pk_device_process_record(keycode, record);
    }
}

/* =========================================================================
 * Sensor Rotation + Tunable Drag Scroll, then device hook (wheels)
 * ========================================================================= */

report_mouse_t pointing_device_task_user(report_mouse_t mouse_report) {
    /* Gestures first, as when they were a QMK module (ran before the kb/user hooks): the
     * movement of a gesture never reaches the code below. */
    pk_bootguard_motion(mouse_report.x, mouse_report.y); /* all of it, also what a gesture takes away below */
    mouse_report = pk_gesture_task(mouse_report);
    pk_ball_mode_motion(&mouse_report);
    pk_taphold_motion(mouse_report.x, mouse_report.y);
    if (mouse_report.x != 0 || mouse_report.y != 0) {
        last_activity_timer = timer_read32();
        pk_leds_motion(mouse_report.x, mouse_report.y);

        /* 0. Software CPI scale (sniper below the sensor's minimum) */
        if (sw_cpi_scale < 1.0f) {
            sw_cpi_acc_x += (float)mouse_report.x * sw_cpi_scale;
            sw_cpi_acc_y += (float)mouse_report.y * sw_cpi_scale;
            mouse_report.x = (mouse_xy_report_t)sw_cpi_acc_x;
            mouse_report.y = (mouse_xy_report_t)sw_cpi_acc_y;
            sw_cpi_acc_x -= (float)mouse_report.x;
            sw_cpi_acc_y -= (float)mouse_report.y;
        }

        if (ext_cfg.ds2_flags & DS2_FLAG_WIGGLE_TOGGLE) {
            pk_wiggle_detect(mouse_report.x, mouse_report.y);
        }

        /* 1. Optional ergonomic sensor rotation */
        if (ext_cfg.sensor_angle_full != 0) {
            rot_acc_x += (float)mouse_report.x * sensor_cos - (float)mouse_report.y * sensor_sin;
            rot_acc_y += (float)mouse_report.x * sensor_sin + (float)mouse_report.y * sensor_cos;
            /* clamp: rotating a large 8-bit report (Adept) can exceed its range */
            long lx = CONSTRAIN_HID_XY(lrintf(rot_acc_x));
            long ly = CONSTRAIN_HID_XY(lrintf(rot_acc_y));
            mouse_report.x = (mouse_xy_report_t)lx;
            mouse_report.y = (mouse_xy_report_t)ly;
            /* keep only the rounding remainder; motion lost to the clamp is dropped */
            rot_acc_x -= (float)lx;
            rot_acc_y -= (float)ly;
            if (rot_acc_x > 0.5f || rot_acc_x < -0.5f) rot_acc_x = 0.0f;
            if (rot_acc_y > 0.5f || rot_acc_y < -0.5f) rot_acc_y = 0.0f;
        }

        /* 2. A MIDI control: one direction only, so that a slanted roll can't turn anything else */
        if (ball_mode == PK_BALL_KNOB) {
            uint8_t step = ext_cfg.dragact_step >= 5 ? ext_cfg.dragact_step : 5;
            dragact_acc_y += ball_sideways ? -mouse_report.x : mouse_report.y; /* negative = the knob goes up */
            if (dragact_acc_y <= -step || dragact_acc_y >= step) {
                bool down = dragact_acc_y > 0;
                dragact_acc_y %= step; /* one step per report, as below */
                if (!pk_midi_turn(ball_knob, down)) {
                    pk_ball_mode_set(PK_BALL_POINTER); /* the control was changed meanwhile */
                }
            }
            mouse_report.x = 0;
            mouse_report.y = 0;
        }

        /* Drag action: movement becomes key taps (takes precedence over drag scroll) */
        else if (dragact_active) {
            uint16_t        keys[4]; /* the stored structures are packed: no pointers into them */
            memcpy(keys, ext_cfg.dragact_keys, sizeof(keys));
            uint8_t         step     = ext_cfg.dragact_step >= 5 ? ext_cfg.dragact_step : 5;
            uint16_t        pause_ms = 0;
#if PK_OPT_MORE_SETTINGS
            if (dragact_set) {
                memcpy(keys, pk_more.dragact2_keys, sizeof(keys));
                step = pk_more.dragact2_step >= 5 ? pk_more.dragact2_step : 5;
            }
            pause_ms = (uint16_t)pk_more.dragact_pause[dragact_set] * 10;
#endif
            if (dragact_paused && timer_expired32(timer_read32(), dragact_pause_until)) {
                dragact_paused = false;
            }
            if (!dragact_paused) {
                dragact_acc_x += mouse_report.x;
                dragact_acc_y += mouse_report.y;
            }
            uint16_t kc = KC_NO;
            (void)dragact_set;
            /* dominant axis only, so diagonal rolls don't fire both */
            if (abs(dragact_acc_y) >= abs(dragact_acc_x)) {
                if (dragact_acc_y <= -step || dragact_acc_y >= step) {
                    kc = keys[dragact_acc_y < 0 ? 0 : 1];
                    dragact_acc_y %= step; /* one key per report, no backlog for the way back */
                    dragact_acc_x = 0;
                }
            } else if (dragact_acc_x <= -step || dragact_acc_x >= step) {
                kc = keys[dragact_acc_x < 0 ? 2 : 3];
                dragact_acc_x %= step;
                dragact_acc_y = 0;
            }
            if (kc != KC_NO) {
                pk_tap_action(kc);
                if (pause_ms) {
                    dragact_acc_x       = 0;
                    dragact_acc_y       = 0;
                    dragact_paused      = true;
                    dragact_pause_until = timer_read32() + pause_ms;
                }
            }
            mouse_report.x = 0;
            mouse_report.y = 0;
        }

        /* 3. Runtime-tunable Drag Scroll; zoom is the same, up and down only, with a modifier */
        else if (custom_drag_scroll_active || zoom_mod) {
            if (zoom_mod) {
                mouse_report.x = 0;
                if (!zoom_mod_down && mouse_report.y != 0) {
                    zoom_mod_down = true;
                    register_mods(zoom_mod);
                }
            } else {
                /* optional straightening: drop the lesser axis while one clearly dominates */
                pointing_device_task_dragscroll_straighten(mouse_report);
            }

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

            if (drgstraight_cancel_x && !zoom_mod) {
                out_h               = 0;
                custom_scroll_acc_h = 0.0f;
            }
            if (drgstraight_cancel_y && !zoom_mod) {
                out_v               = 0;
                custom_scroll_acc_v = 0.0f;
            }

            if (ext_cfg.hw_flags & HW_FLAG_DRAG_V_ONLY) {
                out_h               = 0; /* Vertical-only lock */
                custom_scroll_acc_h = 0.0f;
            } else if (ext_cfg.hw_flags & HW_FLAG_DRAG_INV_H) {
                out_h = -out_h;
            }
            if (ext_cfg.hw_flags & HW_FLAG_DRAG_INV_V) {
                out_v = -out_v;
            }

            mouse_report.h = (mouse_hv_report_t)out_h;
            mouse_report.v = (mouse_hv_report_t)out_v;
            mouse_report.x = 0;
            mouse_report.y = 0;
        }

        /* 4. The ball moves the pointer */
        else {
            mouse_report.y = pk_pointer_vertical(mouse_report.y);
        }
    }

    mouse_report = pk_device_pointing_task(mouse_report);
    if (mouse_report.v != 0 || mouse_report.h != 0) {
        pk_taphold_used(); /* scrolled (wheel or drag scroll) while a slot was held */
    }
    return mouse_report;
}
