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
#include "version.h" /* QMK_BUILDDATE, reported in VAL_INFO */

#include "pk_gestures.h"
#include "pk_events.h"
#include "pk_pointer.h"
#include "pk_taphold.h"
#include "pk_layers.h"
#include "pk_bootguard.h"
#include "pointing_device_accel.h"
#include "dragscroll_straighten.h"
#include "task_switch.h"

#ifdef RGBLIGHT_ENABLE
#    include "rgblight.h"
#endif

#ifndef PK_LED_FADE_MS
#    define PK_LED_FADE_MS 180 /* one colour change; a blink phase is OPTION_CHANGE_BLINK_TIMEOUT */
#endif
#ifndef PK_LED_FADE_STEP_MS
#    define PK_LED_FADE_STEP_MS 12
#endif
#ifndef PK_LED_BREATHE_MS
#    define PK_LED_BREATHE_MS 2400
#endif
#ifndef PK_LED_RAINBOW_MS
#    define PK_LED_RAINBOW_MS 10000 /* once round the colours */
#endif
#ifndef PK_LED_LASER_PERIOD_MS
#    define PK_LED_LASER_PERIOD_MS 1600
#endif
#ifndef PK_LED_LASER_DECAY_MS
#    define PK_LED_LASER_DECAY_MS 900
#endif
#ifndef OPTION_CHANGE_BLINK_TIMEOUT
#    define OPTION_CHANGE_BLINK_TIMEOUT 200
#endif
#ifndef POINTING_DEVICE_GESTURES_THRESHOLD
#    define POINTING_DEVICE_GESTURES_THRESHOLD 40
#endif

/* Delay before jumping to the bootloader, so the VIA reply reaches the host first */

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

/* Non-blocking LED blink state */
static uint8_t  blink_toggles_remaining = 0;
static bool     blink_phase_on          = false;
static uint32_t blink_step_timer        = 0;

#ifdef RGBLIGHT_ENABLE
/* LED fade: what the ring shows now (cur_*), where it fades from and to. */
static uint8_t  led_cur_h = 0, led_cur_s = 0, led_cur_v = 0;
static uint8_t  led_from_h, led_from_s, led_from_v;
static uint8_t  led_to_h, led_to_s, led_to_v;
static bool     led_fading      = false;
static uint32_t led_fade_start  = 0;
static uint32_t led_fade_step   = 0;
static uint8_t  led_req_h = 0, led_req_s = 0, led_req_v = 0; /* last colour asked for */
static uint8_t  led_pulse_now   = 0; /* the effect running now (LAYER_FX_*), 0 = none */
static uint16_t led_motion      = 0; /* sensor counts since the last LED step */
static uint8_t  led_motion_lvl  = 0; /* LAYER_FX_MOTION: 0 at rest .. 255 fast */
static int16_t  led_move_x      = 0; /* where to, since the last LED step */
static int16_t  led_move_y      = 0;
static bool     led_dirs_on     = false; /* LAYER_FX_MOTION may show the directions' colours */
static bool     led_dir_known   = false; /* led_dir_tint has a colour to go on from */
static bool     led_cur_known   = false; /* first write always reaches the LEDs */
static bool     led_req_known   = false;
static uint32_t led_pulse_start = 0;
#endif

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

/* QMK assigns layer_state only after layer_state_set_user() returns, so an LED
 * refresh from there would show the previous layer's colour. State changes set this
 * flag instead and housekeeping refreshes. */
static bool leds_dirty = false;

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
static bool     pk_ball_mode_set(uint8_t mode);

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
 * Helpers: byte order, DPI, LEDs, blink, EEPROM
 * ========================================================================= */

static uint16_t read_u16_be(const uint8_t *p) {
    return ((uint16_t)p[0] << 8) | (uint16_t)p[1];
}

static void write_u16_be(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v >> 8);
    p[1] = (uint8_t)(v & 0xFF);
}

static uint16_t clamp_dpi(uint16_t d) {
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
    leds_dirty                = true;
}

static void pk_ds_key_set(bool on) {
    ds_key_active = on;
    if (!on) {
        ds_td_locked = false;
    }
    pk_update_drag_scroll();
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
    leds_dirty = true; /* the sniper pulse follows sniper_active */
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

static uint16_t clamp_sniper(uint16_t d) {
    if (d < PK_SNIPER_MIN) return PK_SNIPER_MIN;
    if (d > PK_DPI_MAX) return PK_DPI_MAX;
    return d;
}

#ifdef RGBLIGHT_ENABLE
static void led_put(uint8_t h, uint8_t s, uint8_t v) {
    if (led_cur_known && h == led_cur_h && s == led_cur_s && v == led_cur_v) return;
    led_cur_known = true;
    led_cur_h = h;
    led_cur_s = s;
    led_cur_v = v;
    rgblight_sethsv_noeeprom(h, s, v);
}

/* Show a colour: at once, or (LED_FLAG_FADE) fading there from what the ring shows
 * now. Fading from or to dark changes only the brightness, so the hue doesn't sweep
 * through other colours. A running pulse is applied on top in pk_led_fade_task. */
static void pk_led_show(uint8_t h, uint8_t s, uint8_t v) {
    if (led_req_known && h == led_req_h && s == led_req_s && v == led_req_v) return;
    led_req_known = true;
    led_req_h = h;
    led_req_s = s;
    led_req_v = v;
    if (!(ext_cfg.led_flags & LED_FLAG_FADE)) {
        led_fading = false;
        led_to_h   = h;
        led_to_s   = s;
        led_to_v   = v;
        if (!led_pulse_now) led_put(h, s, v);
        return;
    }
    led_from_h     = led_cur_v ? led_cur_h : h;
    led_from_s     = led_cur_v ? led_cur_s : s;
    led_from_v     = led_cur_v;
    led_to_h       = v ? h : led_from_h;
    led_to_s       = v ? s : led_from_s;
    led_to_v       = v;
    led_fading     = true;
    led_fade_start = timer_read32();
    led_fade_step  = 0;
}

/* The effect (LAYER_FX_*, 0 = none) for what pk_refresh_leds is about to show. */
static void led_pulse_set(uint8_t style) {
    if (style == LAYER_FX_STEADY || style > LAYER_FX_MOTION) style = 0;
    if (style && style != led_pulse_now) led_pulse_start = timer_read32(); /* laser: flash at once */
    if (style != LAYER_FX_MOTION) led_dir_known = false;
    led_pulse_now = style;
}

/* The style set for all states, if it is ticked for this one (LED_PULSE_DRAG_SCROLL, ...). */
static uint8_t led_pulse_for(uint8_t state) {
    return (ext_cfg.led_pulse & state) ? (ext_cfg.led_pulse & LED_PULSE_STYLE_MASK) : 0;
}

/* Per-layer effects: 3 bits each in layer_fx, layer 0 lowest. */
static uint8_t layer_fx_get(uint8_t layer) {
    uint32_t all = ext_cfg.layer_fx[0] | ((uint32_t)ext_cfg.layer_fx[1] << 8) | ((uint32_t)ext_cfg.layer_fx[2] << 16);
    return (all >> (3 * layer)) & 0x07;
}

static void layer_fx_put(const uint8_t fx[8]) {
    uint32_t all = 0;
    for (uint8_t i = 0; i < 8; i++) {
        all |= (uint32_t)(fx[i] <= LAYER_FX_MOTION ? fx[i] : LAYER_FX_AUTO) << (3 * i);
    }
    ext_cfg.layer_fx[0] = (uint8_t)all;
    ext_cfg.layer_fx[1] = (uint8_t)(all >> 8);
    ext_cfg.layer_fx[2] = (uint8_t)(all >> 16);
}

static uint8_t lerp8(uint8_t a, uint8_t b, uint16_t t /* 0..256 */) {
    return (uint8_t)(a + (((int16_t)b - (int16_t)a) * (int32_t)t) / 256);
}

/* Hues go the short way round the wheel (QMK hue is 0..255, wrapping). */
static uint8_t lerp_hue(uint8_t a, uint8_t b, uint16_t t /* 0..256 */) {
    return (uint8_t)(a + ((int8_t)(uint8_t)(b - a) * (int32_t)t) / 256);
}

/* A DIR_COLOR_* as hue and saturation; h and s come in as the layer's. */
static void dir_color(uint8_t code, uint8_t *h, uint8_t *s) {
    if (code == DIR_COLOR_LAYER) return;
    if (code == DIR_COLOR_WHITE) {
        *s = 0;
        return;
    }
    *h = (uint8_t)((code - 1) * 256 / 14);
    *s = 255;
}

/* A quarter of the way to the goal, at least 1. */
static int16_t quarter(int16_t d) {
    return d / 4 ? d / 4 : (d > 0) - (d < 0);
}

/* The colour for the way the ball rolls, mixed for diagonals; the layer's colour at rest.
 * Moves there in steps, so turning round doesn't flicker. h and s: the layer's, changed. */
static void led_dir_tint(uint8_t *h, uint8_t *s) {
    static int32_t vx, vy;            /* smoothed movement */
    static uint8_t to_h, to_s;        /* where the colour goes */
    static uint8_t now_h, now_s;
    if (!led_dir_known) {
        led_dir_known = true;
        vx = vy = 0;
        now_h = to_h = *h;
        now_s = to_s = *s;
    }
    vx         = vx * 3 / 4 + led_move_x;
    vy         = vy * 3 / 4 + led_move_y;
    led_move_x = led_move_y = 0;
    int32_t ax = vx < 0 ? -vx : vx, ay = vy < 0 ? -vy : vy;
    if (!led_motion_lvl) {
        to_h = *h;
        to_s = *s;
    } else if (ax + ay) { /* else: rolling out, keep the last direction */
        uint8_t hh = *h, hs = *s, vh = *h, vs = *s;
        dir_color(vx > 0 ? ext_cfg.dir_colors[0] >> 4 : ext_cfg.dir_colors[1] >> 4, &hh, &hs);
        dir_color(vy < 0 ? ext_cfg.dir_colors[0] & 0x0F : ext_cfg.dir_colors[1] & 0x0F, &vh, &vs);
        /* the sideways share; a direction is pure up to a quarter of the other one */
        int32_t t = ax * 256 / (ax + ay);
        t         = t < 64 ? 0 : t > 192 ? 256 : (t - 64) * 2;
        to_h      = lerp_hue(vh, hh, (uint16_t)t);
        to_s      = lerp8(vs, hs, (uint16_t)t);
    }
    now_h = (uint8_t)(now_h + quarter((int8_t)(uint8_t)(to_h - now_h)));
    now_s = (uint8_t)(now_s + quarter((int16_t)to_s - now_s));
    *h    = now_h;
    *s    = now_s;
}

static int16_t add_move(int16_t sum, int16_t d) {
    int32_t v = (int32_t)sum + d;
    return (int16_t)(v > 30000 ? 30000 : v < -30000 ? -30000 : v);
}
#endif

/* Called from housekeeping: advance a running fade and pulse. */
void pk_led_fade_task(void) {
#ifdef RGBLIGHT_ENABLE
    if (!led_fading && !led_pulse_now) {
        if (led_cur_h != led_to_h || led_cur_s != led_to_s || led_cur_v != led_to_v) {
            led_put(led_to_h, led_to_s, led_to_v);  /* a pulse just ended */
        }
        return;
    }
    if (timer_elapsed32(led_fade_step) < PK_LED_FADE_STEP_MS) return;
    led_fade_step = timer_read32();

    uint8_t h = led_to_h, s = led_to_s, v = led_to_v;
    if (led_fading) {
        uint32_t elapsed  = timer_elapsed32(led_fade_start);
        uint16_t duration = blink_toggles_remaining > 0 ? (OPTION_CHANGE_BLINK_TIMEOUT * 3 / 4) : PK_LED_FADE_MS;
        if (elapsed >= duration) {
            led_fading = false;
        } else {
            uint16_t t = (uint16_t)((elapsed * 256) / duration);
            h          = lerp_hue(led_from_h, led_to_h, t);
            s = lerp8(led_from_s, led_to_s, t);
            v = lerp8(led_from_v, led_to_v, t);
        }
    }

    if (led_pulse_now && v) {
        uint32_t ms = timer_elapsed32(led_pulse_start);
        /* pulse speed: slow stretches time to half, fast doubles it */
        uint8_t speed = (ext_cfg.led_ext & LED_EXT_SPEED_MASK) >> LED_EXT_SPEED_SHIFT;
        if (speed == 1) ms /= 2;
        if (speed == 2) ms *= 2;
        if (led_pulse_now == LED_PULSE_BREATHE) {
            /* smooth in and out between a quarter and full brightness */
            uint16_t ph  = (uint16_t)((ms % PK_LED_BREATHE_MS) * 512 / PK_LED_BREATHE_MS); /* 0..511 */
            uint16_t tri = ph < 256 ? 255 - ph : ph - 256;                                   /* 255..0..255 */
            uint32_t sm  = (uint32_t)tri * tri * (765 - 2 * tri) / 65025;                    /* smoothstep, 0..255 */
            v            = (uint8_t)((uint32_t)v * (64 + sm * 192 / 255) / 256);
        } else if (led_pulse_now == LAYER_FX_RAINBOW) {
            h = (uint8_t)(h + (ms % PK_LED_RAINBOW_MS) * 256 / PK_LED_RAINBOW_MS); /* starts at the layer's hue */
            s = 255;
        } else if (led_pulse_now == LAYER_FX_MOTION) {
            /* Counts per step at 1000 DPI, so it looks the same at every DPI: 120 (about 10
             * inches a second) is full. Quick to rise, about half a second to fall. */
            uint16_t cpi    = pk_current_cpi();
            uint32_t target = (uint32_t)led_motion * 1000 / (cpi < PK_DPI_MIN ? PK_DPI_MIN : cpi) * 255 / 120;
            if (target > 255) target = 255;
            led_motion = 0;
            if (target > led_motion_lvl) {
                led_motion_lvl += (uint8_t)((target - led_motion_lvl + 1) / 2);
            } else if (led_motion_lvl) {
                led_motion_lvl -= led_motion_lvl / 16 + 1;
            }
            v = (uint8_t)((uint32_t)v * (64 + (uint32_t)led_motion_lvl * 192 / 255) / 256);
            if (led_dirs_on) led_dir_tint(&h, &s);
        } else {
            /* laser: flash to full, white-hot core, then a slow fall back, repeated */
            uint32_t t = ms % PK_LED_LASER_PERIOD_MS;
            if (t < PK_LED_LASER_DECAY_MS) {
                uint32_t k = 256 - t * 256 / PK_LED_LASER_DECAY_MS; /* 256..0 */
                k          = k * k / 256;                            /* ease out: fast drop, long tail */
                v          = (uint8_t)(v + ((255 - v) * k) / 256);
                s          = (uint8_t)(s - ((uint32_t)(s - s / 4) * k) / 256);
            }
        }
    }
    led_put(h, s, v);
#endif
}

#ifdef RGBLIGHT_ENABLE
static bool led_idle_now(void) {
    return ext_cfg.led_idle_timeout_div10 > 0 &&
           timer_elapsed32(last_activity_timer) >= (uint32_t)ext_cfg.led_idle_timeout_div10 * 10000UL;
}
#endif

void pk_refresh_leds(void) {
#ifdef RGBLIGHT_ENABLE
    if (!(ext_cfg.led_flags & 0x01) || ext_cfg.led_brightness == 0) {
        led_pulse_set(false);
        pk_led_show(0, 0, 0);
        return;
    }

    bool    idle   = led_idle_now();
    uint8_t bright = ext_cfg.led_brightness;
    if (idle) {
        if (!(ext_cfg.led_ext & LED_EXT_DIM)) {
            led_pulse_set(false);
            pk_led_show(0, 0, 0);
            return;
        }
        bright = bright >= 16 ? bright / 8 : 1; /* the colours stay, without a pulse */
    }

    if (blink_toggles_remaining > 0) {
        led_pulse_set(false);
        if (blink_phase_on) {
            pk_led_show(ext_cfg.blink_hs[0], ext_cfg.blink_hs[1], ext_cfg.led_brightness);
        } else {
            pk_led_show(0, 0, 0);
        }
        return;
    }

    if (gesture_led_active) {
        led_pulse_set(idle ? 0 : led_pulse_for(LED_PULSE_GESTURE));
        pk_led_show(ext_cfg.gesture_hs[0], ext_cfg.gesture_hs[1], bright);
        return;
    }

    if ((custom_drag_scroll_active || ball_mode != PK_BALL_POINTER) && (ext_cfg.led_flags & 0x04)) {
        led_pulse_set(idle ? 0 : led_pulse_for(LED_PULSE_DRAG_SCROLL));
        pk_led_show(ext_cfg.drag_scroll_hs[0], ext_cfg.drag_scroll_hs[1], bright);
        return;
    }

    uint8_t top_layer = pk_device_led_layer();
    if (top_layer > 7) {
        top_layer = 0;
    }
    uint8_t pulse = sniper_active ? led_pulse_for(LED_PULSE_SNIPER) : 0;
    if (!pulse) {
        uint8_t fx = layer_fx_get(top_layer);
        if (fx != LAYER_FX_AUTO) {
            pulse = fx;
        } else if (top_layer != get_highest_layer(default_layer_state)) {
            pulse = led_pulse_for(LED_PULSE_LAYERS);
        }
    }
    const uint8_t *hs = ext_cfg.layer_hs[top_layer];
    if (sniper_active && (ext_cfg.led_ext & LED_EXT_SNIPER)) {
        hs = ext_cfg.sniper_hs;
    } else if ((ext_cfg.led_ext & LED_EXT_CAPS) && host_keyboard_led_state().caps_lock) {
        hs = ext_cfg.caps_hs;
    }
    /* the rainbow must not hide the Sniper or Caps Lock colour */
    if (pulse == LAYER_FX_RAINBOW && hs != ext_cfg.layer_hs[top_layer]) pulse = 0;
    /* nor may the directions' colours */
    led_dirs_on = (ext_cfg.dir_colors[0] || ext_cfg.dir_colors[1]) && hs == ext_cfg.layer_hs[top_layer];
    if (!led_dirs_on) led_dir_known = false;
    led_pulse_set(idle ? 0 : pulse);
    pk_led_show(hs[0], hs[1], bright);
#endif
}

void pk_trigger_blink(uint8_t count) {
#ifdef RGBLIGHT_ENABLE
    if (!(ext_cfg.led_flags & 0x02) || !(ext_cfg.led_flags & 0x01) || count == 0) {
        return;
    }
    blink_toggles_remaining = count * 2;
    blink_phase_on          = true;
    blink_step_timer        = timer_read32();
    pk_refresh_leds();
#else
    (void)count;
#endif
}

static uint8_t gesture_idle_seconds(void) {
    uint8_t n = ext_cfg.gesture_flags >> 3;
    return n == 0 ? 3 : n == 31 ? 0 : n;
}

void pk_apply_runtime_config(void) {
    /* Sync 5 DPI presets + active CPI */
    for (uint8_t i = 0; i < 5; i++) {
        dpi_array[i] = clamp_dpi(ext_cfg.dpi_presets[i]);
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
    pk_gesture_set_idle(gesture_idle_seconds());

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

/* The button map's shape as pk_config_t.keymap_layers records it: the layer count, plus
 * 0x40 when every layer has the 8 gesture cells and 0x20 when the bigger settings block
 * (pk_more.h) moves it (the usual firmware stores the plain
 * count, as before). */
#define PK_KEYMAP_SHAPE \
    (DYNAMIC_KEYMAP_LAYER_COUNT | (PK_OPT_LAYER_GESTURES ? 0x40 : 0) | (PK_OPT_MORE_SETTINGS ? 0x20 : 0))
_Static_assert(DYNAMIC_KEYMAP_LAYER_COUNT < 0x20, "the layer count must leave room for the shape bits");

static void pk_set_factory_defaults(void) {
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
    ext_cfg.dpi_presets[0]        = clamp_dpi(600);
    ext_cfg.dpi_presets[1]        = clamp_dpi(900);
    ext_cfg.dpi_presets[2]        = clamp_dpi(1200);
    ext_cfg.dpi_presets[3]        = clamp_dpi(1600);
    ext_cfg.dpi_presets[4]        = clamp_dpi(2400);
    ext_cfg.sniper_dpi            = clamp_sniper(300);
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

static void pk_load_config(void) {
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
 * VIA Custom Channel 0x50 Handler
 * ========================================================================= */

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
        } else {
            pk_save_config();
        }
        return;
    }

    if (cmd_id == id_custom_get_value) {
        switch (value_id) {
            case VAL_INFO: {
                data[3] = 'P';
                data[4] = 'A';
                data[5] = '+';
                data[6] = PK_PROTOCOL_VERSION;
                data[7] = PK_CAPABILITIES;
                data[8] = get_highest_layer(layer_state);
                data[9] = (custom_drag_scroll_active ? 0x01 : 0) |
                          (sniper_active ? 0x02 : 0) |
                          (gesture_led_active ? 0x04 : 0) | (ball_mode << 4) |
                          ((ext_cfg.hw_flags & HW_FLAG_LEFT_HANDED) ? 0x08 : 0);
                data[10] = ext_cfg.active_dpi_index;
                write_u16_be(&data[11], pk_current_cpi());
                /* v2 additions */
                data[13] = PK_DEVICE_TYPE;
                write_u16_be(&data[14], PK_DPI_MIN);
                write_u16_be(&data[16], PK_DPI_MAX);
                /* build-time options (Build & Flash dialog) */
                data[18] = PK_CAP4_BUTTON_ENDS_GESTURES | PK_CAP4_POINTER | PK_CAP4_BUTTON_EVENTS_IF_BUILT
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
                for (uint8_t i = 0; i < 8; i++) data[8 + i] = layer_fx_get(i);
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
                {
                    int16_t a = ext_cfg.sensor_angle_full; /* v1 field is int8: clamp */
                    data[19]  = (uint8_t)(int8_t)(a > 127 ? 127 : (a < -128 ? -128 : a));
                }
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
            case VAL_SYSINFO:
                pk_sysinfo_get(data);
                break;
#if PK_OPT_MORE_SETTINGS
            case VAL_MORE:
                pk_more_get(data);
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
                uint8_t idx                          = data[3] & 0x07;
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
                pk_gesture_set_threshold(ext_cfg.gesture_threshold);
                pk_gesture_set_idle(gesture_idle_seconds());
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
                if (data[3] & LED_EXT_LAYER_FX) layer_fx_put(&data[8]);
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
                ext_cfg.drag_scroll_div_v_x10 = data[4] >= 1 ? data[4] : 1;
                ext_cfg.drag_scroll_div_h_x10 = data[5] >= 1 ? data[5] : 1;
                ext_cfg.active_dpi_index      = data[6] <= 4 ? data[6] : 1;
                for (uint8_t i = 0; i < 5; i++) {
                    ext_cfg.dpi_presets[i] = clamp_dpi(read_u16_be(&data[7 + i * 2]));
                }
                ext_cfg.sniper_dpi        = clamp_sniper(read_u16_be(&data[17]));
                ext_cfg.sensor_angle_deg  = (int8_t)data[19];
                ext_cfg.sensor_angle_full = ext_cfg.sensor_angle_deg; /* VAL_EXTRAS may follow with the full angle */
                ext_cfg.accel_takeoff_x10 = data[20] >= 1 ? data[20] : 1;
                ext_cfg.accel_growth_x100 = data[21] >= 1 ? data[21] : 1;
                ext_cfg.accel_offset_x10  = data[22] >= 1 ? data[22] : 1;
                ext_cfg.accel_limit_x100  = data[23] >= 1 ? data[23] : 1;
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
                    on = data[4] == RT_ACTION_TOGGLE ? !ds_key_active : data[4] == RT_ACTION_ON;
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
#if PK_LONG_FLICKS
            case VAL_LONG:
                if (!pk_long_set(data)) {
                    data[0] = id_unhandled;
                }
                break;
#endif
            case VAL_EXTRAS: {
                ext_cfg.ds2_flags         = data[3];
                ext_cfg.ds_straighten_pct = data[4] > 100 ? 100 : data[4];
                ext_cfg.ds_lock_trigger   = data[5] & 0x3F;
                ext_cfg.ds_layer_a        = data[6] <= 7 ? data[6] : DS_LAYER_OFF;
                ext_cfg.ds_layer_b        = data[7] <= 7 ? data[7] : DS_LAYER_OFF;
                for (uint8_t i = 0; i < 4; i++) {
                    ext_cfg.dragact_keys[i] = read_u16_be(&data[8 + i * 2]);
                }
                ext_cfg.dragact_step  = data[16] >= 5 ? data[16] : 5;
                ext_cfg.ts_mods       = data[17] ? data[17] : MOD_LALT;
                ext_cfg.ts_key        = read_u16_be(&data[18]) & 0xFF;
                ext_cfg.ts_hold_x10ms = data[20];
                ext_cfg.mode_idle     = data[23] == 0xFF ? 0 : data[23];
                if (data[24] != 0) { /* 0: an app that doesn't know these two; keep them */
                    pk_th_table.vertical_pct    = data[24] < PK_VERTICAL_MIN   ? PK_VERTICAL_MIN
                                              : data[24] > PK_VERTICAL_MAX ? PK_VERTICAL_MAX
                                                                           : data[24];
                    pk_th_table.accel_smooth_ms = data[25] > PK_ACCEL_SMOOTH_MAX_MS ? PK_ACCEL_SMOOTH_MAX_MS : data[25];
                }
                {
                    int16_t a = (int16_t)read_u16_be(&data[21]);
                    if (a > 180) a = 180;
                    if (a < -180) a = -180;
                    ext_cfg.sensor_angle_full = a;
                    ext_cfg.sensor_angle_deg  = (int8_t)(a > 127 ? 127 : (a < -128 ? -128 : a));
                }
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
        leds_dirty         = true;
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

uint8_t pk_ball_mode_idle_s(void) {
    if (ext_cfg.mode_idle == PK_BALL_IDLE_NEVER) {
        return 0;
    }
    return ext_cfg.mode_idle ? ext_cfg.mode_idle : PK_BALL_IDLE_DEFAULT_S;
}

/* False: there is no such mode in this firmware. */
static bool pk_ball_mode_set(uint8_t mode) {
    if (mode > PK_BALL_ZOOM_CMD || (mode == PK_BALL_DRAG_ACTION_2 && !PK_OPT_MORE_SETTINGS)) {
        return false;
    }
    if (mode == ball_mode) {
        return true;
    }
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
    return true;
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
    }
}

static void pk_ball_mode_housekeeping(void) {
    if (ball_mode == PK_BALL_POINTER) {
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
    leds_dirty = true; /* the Caps Lock colour */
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

#ifdef RGBLIGHT_ENABLE
    /* unused for the set time, or in use again: show it at once */
    static bool was_idle = false;
    bool        idle     = led_idle_now();
    if (idle != was_idle) {
        was_idle   = idle;
        leds_dirty = true;
    }
#endif
    if (leds_dirty) {
        leds_dirty = false;
        pk_refresh_leds();
    }
    pk_led_fade_task();

    pk_bootguard_housekeeping();

    if (blink_toggles_remaining > 0 && timer_elapsed32(blink_step_timer) >= OPTION_CHANGE_BLINK_TIMEOUT) {
        blink_step_timer = timer_read32();
        blink_toggles_remaining--;
        blink_phase_on = !blink_phase_on;
        pk_refresh_leds();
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

static bool is_drag_scroll_key(uint16_t keycode) {
    return keycode == PKC_DRAG_SCROLL || keycode == DRAG_SCROLL || keycode == PKC_DRAG_SCROLL_TD ||
           keycode == PKC_TGL_DRAG_SCRL;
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
    if (real_button && record->event.pressed && ball_mode != PK_BALL_POINTER &&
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

/* Wiggle gesture: shake the ball back and forth a few times to toggle drag scroll.
 * Useful on button-less setups (Nano 2). Left-right, up-down and diagonal shakes all
 * count: each axis is tracked on its own. A "flip" is a direction change after at
 * least WIGGLE_AMPLITUDE counts; WIGGLE_FLIPS flips on one axis, each within
 * WIGGLE_GAP_MS of the previous one, toggle drag scroll. */
#ifndef WIGGLE_AMPLITUDE
#    define WIGGLE_AMPLITUDE 25
#endif
#ifndef WIGGLE_FLIPS
#    define WIGGLE_FLIPS 5
#endif
#ifndef WIGGLE_GAP_MS
#    define WIGGLE_GAP_MS 300
#endif
#ifndef WIGGLE_COOLDOWN_MS
#    define WIGGLE_COOLDOWN_MS 400
#endif

typedef struct {
    int16_t  acc;       /* travel against the current direction */
    int8_t   dir;       /* current stroke direction, 0 = none yet */
    uint8_t  flips;
    uint32_t last_flip;
} pk_wiggle_axis_t;

static pk_wiggle_axis_t wiggle_x, wiggle_y;

/* Feed one axis; true when this axis completed a wiggle. */
static bool pk_wiggle_axis(pk_wiggle_axis_t *a, int16_t v) {
    if (a->flips && timer_elapsed32(a->last_flip) > WIGGLE_GAP_MS) {
        a->flips = 0;
        a->dir   = 0;
        a->acc   = 0;
    }
    if (v == 0) {
        return false;
    }
    /* Movement that keeps going the same way restarts acc, so each reversal only
     * needs WIGGLE_AMPLITUDE counts however long the previous stroke was. */
    if (a->dir != 0 && (v > 0) == (a->dir > 0)) {
        a->acc = 0;
        return false;
    }
    a->acc += v;
    int8_t new_dir = a->acc >= WIGGLE_AMPLITUDE ? 1 : (a->acc <= -WIGGLE_AMPLITUDE ? -1 : 0);
    if (new_dir == 0 || new_dir == a->dir) {
        return false;
    }
    if (a->dir != 0) {
        a->flips++;
    }
    a->dir       = new_dir;
    a->acc       = 0;
    a->last_flip = timer_read32();
    return a->flips >= WIGGLE_FLIPS;
}

static void pk_wiggle_detect(int16_t x, int16_t y) {
    static uint32_t cooldown = 0;
    static bool     cooling  = false;

    if (cooling) {
        /* After a toggle, wait until the ball has been still for
         * WIGGLE_COOLDOWN_MS, so one long shake can't toggle twice. */
        if (timer_elapsed32(cooldown) < WIGGLE_COOLDOWN_MS) {
            cooldown = timer_read32();
            return;
        }
        cooling = false;
    }
    bool hit_x = pk_wiggle_axis(&wiggle_x, x);
    bool hit_y = pk_wiggle_axis(&wiggle_y, y);
    if (hit_x || hit_y) {
        memset(&wiggle_x, 0, sizeof(wiggle_x));
        memset(&wiggle_y, 0, sizeof(wiggle_y));
        cooling  = true;
        cooldown = timer_read32();
        pk_ds_key_set(!ds_key_active);
        pk_trigger_blink(ds_key_active ? 1 : 2);
    }
}

report_mouse_t pointing_device_task_user(report_mouse_t mouse_report) {
    /* Gestures first, as when they were a QMK module (ran before the kb/user hooks): the
     * movement of a gesture never reaches the code below. */
    pk_bootguard_motion(mouse_report.x, mouse_report.y); /* all of it, also what a gesture takes away below */
    mouse_report = pk_gesture_task(mouse_report);
    pk_ball_mode_motion(&mouse_report);
    pk_taphold_motion(mouse_report.x, mouse_report.y);
    if (mouse_report.x != 0 || mouse_report.y != 0) {
        last_activity_timer = timer_read32();
#ifdef RGBLIGHT_ENABLE
        uint32_t moved = led_motion + (uint32_t)abs(mouse_report.x) + (uint32_t)abs(mouse_report.y);
        led_motion     = moved > 0xFFFF ? 0xFFFF : (uint16_t)moved;
        led_move_x     = add_move(led_move_x, mouse_report.x);
        led_move_y     = add_move(led_move_y, mouse_report.y);
#endif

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

        /* 2. Drag action: movement becomes key taps (takes precedence over drag scroll) */
        if (dragact_active) {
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
