/* SPDX-License-Identifier: GPL-2.0-or-later
 * The LED ring: colours, fades, pulses and the blink that confirms something. Without LEDs only the
 * empty functions are left. */
#include "ploopy_kde.h"

#include <stdlib.h>

#include "pk_core.h"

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

/* QMK assigns layer_state only after layer_state_set_user() returns, so an LED
 * refresh from there would show the previous layer's colour. State changes set this
 * flag instead and housekeeping refreshes. */
bool pk_leds_dirty = false;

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
uint8_t pk_layer_fx_get(uint8_t layer) {
    uint32_t all = ext_cfg.layer_fx[0] | ((uint32_t)ext_cfg.layer_fx[1] << 8) | ((uint32_t)ext_cfg.layer_fx[2] << 16);
    return (all >> (3 * layer)) & 0x07;
}

void pk_layer_fx_put(const uint8_t fx[8]) {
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

    if ((custom_drag_scroll_active || pk_ball_mode() != PK_BALL_POINTER) && (ext_cfg.led_flags & 0x04)) {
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
        uint8_t fx = pk_layer_fx_get(top_layer);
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

/* The ball moved: for the effect that follows it. */
void pk_leds_motion(int16_t x, int16_t y) {
#ifdef RGBLIGHT_ENABLE
    uint32_t moved = led_motion + (uint32_t)abs(x) + (uint32_t)abs(y);
    led_motion     = moved > 0xFFFF ? 0xFFFF : (uint16_t)moved;
    led_move_x     = add_move(led_move_x, x);
    led_move_y     = add_move(led_move_y, y);
#else
    (void)x;
    (void)y;
#endif
}

void pk_leds_task(void) {
#ifdef RGBLIGHT_ENABLE
    /* unused for the set time, or in use again: show it at once */
    static bool was_idle = false;
    bool        idle     = led_idle_now();
    if (idle != was_idle) {
        was_idle      = idle;
        pk_leds_dirty = true;
    }
#endif
    if (pk_leds_dirty) {
        pk_leds_dirty = false;
        pk_refresh_leds();
    }
    pk_led_fade_task();
}

void pk_blink_task(void) {
    if (blink_toggles_remaining > 0 && timer_elapsed32(blink_step_timer) >= OPTION_CHANGE_BLINK_TIMEOUT) {
        blink_step_timer = timer_read32();
        blink_toggles_remaining--;
        blink_phase_on = !blink_phase_on;
        pk_refresh_leds();
    }
}
