/* Copyright 2026 Ploopy KDE Configurator Custom Firmware
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Device-independent core shared by the Ploopy KDE keymaps (A+, Nano 2, ...):
 * the persisted settings block, VIA custom channel 0x50, DPI / sniper, tunable
 * drag scroll, sensor rotation, pointer acceleration, mouse gestures, LEDs and
 * the deferred bootloader jump.
 *
 * A device keymap includes this header, defines its keymaps[], and implements the
 * pk_device_* hooks it needs (all have weak no-op defaults). Capabilities are set
 * per device in its config.h:
 *   PK_DEVICE_TYPE     one of PK_DEVICE_*                     (required)
 *   PK_HAS_WHEELS      device has magnetic scroll wheels      (optional)
 *   PK_DPI_MIN/MAX     sensor CPI limits                      (default 100..12000)
 * LED support follows RGBLIGHT_ENABLE.
 */
#pragma once

#include <stddef.h>

#include QMK_KEYBOARD_H
#include "pk_more.h"

/* ---- Protocol ---------------------------------------------------------- */

#define PLOOPY_CUSTOM_CHANNEL 0x50
#define PK_PROTOCOL_VERSION   0x02
/* EEPROM magic, unchanged from protocol v1 so stored A+ settings survive upgrades */
#define PK_CONFIG_MAGIC 0x50412B01UL /* 'P','A','+',0x01 */

/* Sub-operations carried in data[2] of id_custom_save on channel 0x50 */
#define SAVE_OP_COMMIT         0x00
#define SAVE_OP_BOOTLOADER     0xFD
#define SAVE_OP_RELOAD         0xFE
#define SAVE_OP_RESET_DEFAULTS 0xFF

enum aplus_custom_value_id {
    VAL_INFO         = 0x01,
    VAL_CAPS         = 0x02, /* get only: more capabilities, as VAL_INFO is full: [3] PK_CAP5_*, the rest 0. Not answered by firmware before 0.9.5 */
    VAL_WHEEL_GLOBAL = 0x10,
    VAL_WHEEL_LAYER  = 0x11,
    VAL_GESTURES     = 0x20,
    VAL_LEDS_LAYERS  = 0x30,
    VAL_LEDS_EXT     = 0x31, /* Sniper and Caps Lock colours, dimming, pulse speed (PK_CAP3_LED_EXT) */
    VAL_HARDWARE     = 0x40,
    VAL_EXTRAS       = 0x50, /* protocol v2: drag-scroll triggers, drag actions, task switch, 360° rotation */
    VAL_MORE         = 0x51, /* second drag action set, pauses, gesture layers (pk_more.h, PK_CAP3_MORE) */
    VAL_LONG         = 0x52, /* long flicks: a layer's actions, or the settings (pk_more.h) */
    VAL_MIDI         = 0x53, /* MIDI controls, four at a time, or send one (pk_midi.h, PK_CAP5_MIDI) */
    VAL_RUNTIME      = 0x60, /* protocol v2, set only: switch live state (not saved), e.g. from a KDE shortcut */
    VAL_TAPHOLD      = 0x70, /* tap/hold slots: data[3] = slot 0..7 (capability PK_CAP_TAPHOLD) */
    VAL_SYSINFO      = 0x71, /* get only: RAM, stacks, uptime, settings storage (PK_CAP_SYSINFO) */
    VAL_TERMINAL     = 0x73, /* get only: shortcuts to replace or hold back for a lease (pk_terminal.h, PK_CAP4_TERMINAL) */
    VAL_EVENTS       = 0x72, /* get only: ask for gesture events for a lease (pk_events.h, PK_CAP2_EVENTS) */
};

/* VAL_RUNTIME: data[3] target, data[4] action */
#define RT_TARGET_DRAG_SCROLL 0x01
#define RT_TARGET_SNIPER      0x02
#define RT_TARGET_GESTURES    0x04 /* data[4] = 0 off, 3 learn, 4 practice (pk_gesture_auto_t); needs a VAL_EVENTS
                                    * lease (PK_CAP3_BALL_KEYS) */
#define RT_TARGET_LAYER       0x03 /* data[4] = layer to switch to, like TO(n) (PK_CAP2_SET_LAYER) */
#define RT_TARGET_BALL_MODE   0x05 /* data[4] = PK_BALL_* (PK_CAP3_MODES) */
#define RT_ACTION_OFF         0x00
#define RT_ACTION_ON          0x01
#define RT_ACTION_TOGGLE      0x02

/* VAL_INFO capability bits (data[7]) */
#define PK_CAP_WHEELS   0x01
#define PK_CAP_GESTURES 0x02
#define PK_CAP_LEDS     0x04
#define PK_CAP_HARDWARE 0x08
#define PK_CAP_EXTRAS   0x10
#define PK_CAP_RUNTIME  0x20
#define PK_CAP_TAPHOLD  0x40
#define PK_CAP_SYSINFO  0x80

/* VAL_INFO device type (data[13], protocol v2+) */
#define PK_DEVICE_APLUS 0x01
#define PK_DEVICE_NANO2 0x02
#define PK_DEVICE_ADEPT 0x03
#define PK_DEVICE_CLASSIC 0x04 /* experimental: built, not tested on hardware */
#define PK_DEVICE_THUMB   0x05 /* experimental */
#define PK_DEVICE_MOUSE   0x06 /* experimental */

#ifndef PK_DEVICE_TYPE
#    error "Define PK_DEVICE_TYPE in the keymap's config.h"
#endif
/* Fingerprint of the firmware manager recipe this build came from (build_opts.h) */
#ifndef PK_OPT_RECIPE_ID
#    define PK_OPT_RECIPE_ID 0UL
#endif
#ifndef PK_DPI_MIN
#    define PK_DPI_MIN 100
#endif
#ifndef PK_DPI_MAX
#    define PK_DPI_MAX 12000
#endif
/* Sniper may go below the sensor minimum: the difference is made up in software */
#define PK_DEADZONE_MAX 512 /* as in the app */
#ifndef PK_SNIPER_MIN
#    define PK_SNIPER_MIN 100
#endif

/* ---- Persisted settings ----------------------------------------------- */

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

/* One layout for every device (fields a device lacks are kept but unused), so the
 * host protocol stays identical across devices. Do not reorder: stored in EEPROM. */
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
    uint8_t           gesture_flags; /* bit0:enabled, bit1:blink, bit2:four_way_only, bits3-7: "Gestures
                                      * on / off" ends after this many seconds at rest (0 = the default 3, 31 = never) */
    uint8_t           gesture_threshold;
    uint16_t          gesture_keycodes[8];
    /* LEDs */
    uint8_t           led_brightness;
    uint8_t           led_flags; /* bit0:enabled, bit1:blink_on_change, bit2:show_drag_scroll_color, bit3:fade (0 on old firmware = instant) */
    uint8_t           led_idle_timeout_div10;
    uint8_t           layer_hs[8][2];
    uint8_t           gesture_hs[2];
    uint8_t           drag_scroll_hs[2];
    uint8_t           blink_hs[2];
    /* Hardware & Sensor */
    uint8_t           hw_flags; /* bit0:left_handed, bit1:drag_toggle, bit2:drag_inv_v, bit3:drag_inv_h, bit4:drag_v_only, bit5:accel_en, bit6: HW_FLAG_MIRRORED */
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
    /* ---- Extras (appended in protocol v2; ext2_version guards migration) ---- */
    uint8_t           ext2_version;
    uint8_t           ds2_flags;         /* bit0: end drag scroll on any other key press, bit1: wiggle toggles drag scroll,
                                        bit2: any button ends "Gestures on / off" */
    uint8_t           ds_straighten_pct; /* 0 = off, 100 = fully one-dimensional */
    uint8_t           ds_lock_trigger;   /* 2 bits each: caps (0-1), num (2-3), scroll (4-5); 0 off, 1 when lit, 2 when unlit */
    uint8_t           ds_layer_a;        /* drag scroll while this layer is on top; 0xFF = off */
    uint8_t           ds_layer_b;
    uint16_t          dragact_keys[4];   /* up, down, left, right */
    uint8_t           dragact_step;      /* sensor counts per key tap */
    uint8_t           ts_mods;           /* task switch modifier (MOD_* bitmask) */
    uint16_t          ts_key;            /* task switch tap key */
    uint8_t           ts_hold_x10ms;     /* modifier hold after release, x10 ms */
    int16_t           sensor_angle_full; /* -180..180; supersedes sensor_angle_deg */
    /* VIA keymap layer count of the firmware that last ran (0 / 0xFF = unknown), plus
     * 0x40 for the wider button map of the "gestures per layer" build and 0x20 for "more
     * settings memory", which moves the button map (PK_KEYMAP_SHAPE).
     * The macro storage starts right after the layers, so a firmware with a different
     * layer count or width must clear the old button map and macros (VIA itself only
     * resets when the build date changes). */
    uint8_t           keymap_layers;
    /* LED pulse (A+): bits 0-1 style (0 off, 1 breathing, 2 laser flash), then where it
     * runs: bit2 drag scroll, bit3 gesture, bit4 layers other than the base, bit5 sniper.
     * 0 on settings from older firmware (0xFF is read as 0 too) = no pulse. */
    uint8_t           led_pulse;
    /* More LED settings (A+), see LED_EXT_*. Without LED_EXT_SET (settings from older
     * firmware, or 0xFF) pk_load_config fills in the defaults: everything off. */
    uint8_t           led_ext;
    uint8_t           sniper_hs[2];
    uint8_t           caps_hs[2];
    /* The LED effect of each layer (A+), LAYER_FX_*, 3 bits each from layer 0. Only valid
     * with LED_EXT_LAYER_FX in led_ext; pk_load_config clears it otherwise. */
    uint8_t           layer_fx[3];
    /* LAYER_FX_MOTION's colour for each way the ball rolls, 4 bits each (DIR_COLOR_*): up and
     * right, down and left. Only valid with LED_EXT_DIRS in led_ext, cleared otherwise. */
    uint8_t           dir_colors[2];
    /* A ball mode (PK_BALL_*) ends after this many seconds without movement: 0 or 0xFF (settings
     * from older firmware) = PK_BALL_IDLE_DEFAULT_S, PK_BALL_IDLE_NEVER = never. */
    uint8_t           mode_idle;
    /* One byte is left up to the tap/hold slots at 192. Three more are in the slots' header. */
} pk_config_t;

#define PK_BALL_IDLE_DEFAULT_S 10
#define PK_BALL_IDLE_NEVER 254

#define PK_EXT2_VERSION 1

#define DS2_FLAG_END_ON_KEYPRESS 0x01
#define DS2_FLAG_WIGGLE_TOGGLE   0x02
#define DS2_FLAG_BUTTON_ENDS_GESTURES 0x04 /* "Gestures on / off": any real button only ends it */
#define DS_LAYER_OFF             0xFF

_Static_assert(sizeof(pk_config_t) <= EECONFIG_USER_DATA_SIZE, "pk_config_t exceeds EECONFIG_USER_DATA_SIZE");
_Static_assert(sizeof(pk_config_t) <= 192, "pk_config_t must stay below the tap/hold slots at 192");
/* Where the fields are on every trackball in use. A new field at the end changes only the size. */
_Static_assert(sizeof(pk_config_t) == 191, "a new field at the end? Then this size, too");
_Static_assert(PK_CONFIG_MAGIC == 0x50412B01UL, "another magic would drop everyone's settings");
#define PK_STORED_AT(field, at) _Static_assert(offsetof(pk_config_t, field) == (at), #field " has moved")
PK_STORED_AT(wheel_layers, 13);
PK_STORED_AT(gesture_flags, 93);
PK_STORED_AT(led_brightness, 111);
PK_STORED_AT(hw_flags, 136);
PK_STORED_AT(ext2_version, 157);
PK_STORED_AT(keymap_layers, 178);
PK_STORED_AT(led_pulse, 179);
PK_STORED_AT(led_ext, 180);
PK_STORED_AT(layer_fx, 185);
PK_STORED_AT(dir_colors, 188);
PK_STORED_AT(mode_idle, 190);

#define LED_PULSE_STYLE_MASK  0x03
#define LED_PULSE_BREATHE     1
#define LED_PULSE_LASER       2
#define LED_PULSE_DRAG_SCROLL 0x04
#define LED_PULSE_GESTURE     0x08
#define LED_PULSE_LAYERS      0x10
#define LED_PULSE_SNIPER      0x20

#define LED_EXT_SNIPER      0x01 /* own colour while Sniper is on */
#define LED_EXT_DIM         0x02 /* when unused: dim to an eighth instead of off */
#define LED_EXT_CAPS        0x04 /* own colour while Caps Lock is on */
#define LED_EXT_SPEED_SHIFT 3    /* 2 bits, pulse speed: 0 normal, 1 slow, 2 fast */
#define LED_EXT_SPEED_MASK  0x18
#define LED_EXT_LAYER_FX    0x20 /* layer_fx is valid; in VAL_LEDS_EXT: bytes 8-15 hold one effect per layer */
#define LED_EXT_DIRS        0x40 /* dir_colors is valid; in VAL_LEDS_EXT: bytes 16-17 hold it */
#define LED_EXT_SET         0x80 /* the settings were written by firmware that knows them */

#define DIR_COLOR_LAYER 0  /* the layer's own colour; 1..14 are hues, evenly round the wheel from red */
#define DIR_COLOR_WHITE 15

#define LAYER_FX_AUTO    0 /* what led_pulse says for "layers other than the base" */
#define LAYER_FX_BREATHE LED_PULSE_BREATHE
#define LAYER_FX_LASER   LED_PULSE_LASER
#define LAYER_FX_STEADY  3 /* never pulses */
#define LAYER_FX_RAINBOW 4 /* drifts through all hues */
#define LAYER_FX_MOTION  5 /* brighter the faster the ball rolls; 6 and 7 are free */

#define HW_FLAG_LEFT_HANDED 0x01
#define HW_FLAG_DRAG_TOGGLE 0x02
#define HW_FLAG_DRAG_INV_V  0x04
#define HW_FLAG_DRAG_INV_H  0x08
#define HW_FLAG_DRAG_V_ONLY 0x10
#define HW_FLAG_ACCEL       0x20
/* Kloopy mirrored the button map and the wheels for the left hand. Only remembered here, the firmware
 * does nothing with it. HW_FLAG_LEFT_HANDED is the older way: layer 1 as the base layer. */
#define HW_FLAG_MIRRORED    0x40

extern pk_config_t ext_cfg;

/* ---- Runtime state ------------------------------------------------------ */

extern bool     custom_drag_scroll_active;
extern bool     sniper_active;
extern bool     gesture_led_active;
extern uint32_t last_activity_timer;

/* ---- Keycodes (same values on every device; 0x7E40.. matches stock A+) --- */

enum my_keycodes {
    PKC_TGL_MIRROR = SAFE_RANGE,
    PKC_TGL_VERT_SCRL,
    PKC_TGL_HORIZ_SCRL,
    PKC_TGL_DRAG_SCRL,
    PKC_GESTURE,
    PKC_DRAG_SCROLL,
    PKC_ADJUST_LED_BRIGHTNESS,
    PKC_BLINKY_DPI_CONFIG,
    PKC_SNIPER,
    /* protocol v2 */
    PKC_SNIPER_TOGGLE,  /* 0x7E49 */
    PKC_DRAG_SCROLL_TD, /* 0x7E4A: hold = momentary, double-tap = lock on (tap again to unlock) */
    PKC_DRAG_ACTION,    /* 0x7E4B: hold, ball movement sends dragact_keys */
    PKC_TASK_NEXT,      /* 0x7E4C: Alt+Tab */
    PKC_TASK_PREV,      /* 0x7E4D: Alt+Shift+Tab */
    PKC_CLICK_GESTURE,  /* 0x7E4E: release without moving = left click; flick the ball while held = mouse gesture */
    PKC_TH_0,           /* 0x7E4F..0x7E56: tap/hold slots 1..8 (pk_taphold.c) */
    PKC_TH_1,
    PKC_TH_2,
    PKC_TH_3,
    PKC_TH_4,
    PKC_TH_5,
    PKC_TH_6,
    PKC_TH_7,
    /* PK_CAP3_BALL_KEYS */
    PKC_GESTURE_LOCK,   /* 0x7E57: the ball makes gestures until pressed again */
    PKC_GESTURE_ONCE,   /* 0x7E58: the next flick is a gesture */
    PKC_ZOOM,           /* 0x7E59: hold, rolling up and down is Ctrl + scroll */
    PKC_ZOOM_CMD,       /* 0x7E5A: the same with Cmd (GUI), for macOS */
    PKC_DRAG_ACTION_2,  /* 0x7E5B: the second drag action set (PK_CAP3_MORE builds) */
    /* PK_CAP3_LAYER_STEP */
    PKC_LAYER_UP,       /* 0x7E5C: the next layer that has something on it, round to the base layer */
    PKC_LAYER_DOWN,     /* 0x7E5D: the previous one */
    /* PK_CAP3_MODES: on until any button is pressed, the same key comes again, or the ball rests
     * (mode_idle). In the order of PK_BALL_*. */
    PKC_MODE_DRAG_SCROLL,   /* 0x7E5E */
    PKC_MODE_DRAG_ACTION,   /* 0x7E5F */
    PKC_MODE_DRAG_ACTION_2, /* 0x7E60: PK_CAP3_MORE builds */
    PKC_MODE_ZOOM,          /* 0x7E61 */
    PKC_MODE_ZOOM_CMD,      /* 0x7E62 */
    /* PK_CAP5_MIDI: two for each of the 16 controls, "up" and "down" (pk_midi.h) */
    PKC_MIDI_FIRST, /* 0x7E63 */
    PKC_MIDI_LAST = PKC_MIDI_FIRST + 31, /* 0x7E82 */
    /* PK_CAP5_BALL_KNOBS: rolling up and down turns control 1..16, or the ball scrolls, until the same key comes again or the
     * layer is left; held and rolled, until it is let go. Other buttons go on working. */
    PKC_BALL_KNOB_FIRST, /* 0x7E83 */
    PKC_BALL_KNOB_LAST = PKC_BALL_KNOB_FIRST + 15, /* 0x7E92 */
    PKC_BALL_SIDE_FIRST, /* 0x7E93: the same by rolling left and right (right = up) */
    PKC_BALL_SIDE_LAST  = PKC_BALL_SIDE_FIRST + 15, /* 0x7EA2 */
    PKC_BALL_SCROLL, /* 0x7EA3 */
    PKC_LAST = PKC_BALL_SCROLL
};

/* What the ball does until it is switched off again */
enum pk_ball_mode {
    PK_BALL_POINTER = 0,
    PK_BALL_DRAG_SCROLL,
    PK_BALL_DRAG_ACTION,
    PK_BALL_DRAG_ACTION_2,
    PK_BALL_ZOOM,
    PK_BALL_ZOOM_CMD,
    PK_BALL_KNOB, /* only by PKC_BALL_KNOB_*: pk_ball_knob() says which control */
};
uint8_t pk_ball_knob(void);        /* 0..15, with PK_BALL_KNOB; else 0 */
bool    pk_ball_stays(void);       /* PKC_BALL_*: other buttons don't end the mode */
bool    pk_ball_sideways(void);    /* with PK_BALL_KNOB: rolling left and right turns it */
void    pk_ball_wheel(bool right, uint8_t *mode, uint16_t *cw, uint16_t *ccw); /* a device with wheels asks for each of them */
uint8_t pk_ball_mode(void);        /* also in VAL_INFO data[9], bits 4-6 */
uint8_t pk_ball_mode_idle_s(void); /* 0 = never */

/* ---- Core API used by device keymaps ----------------------------------- */

void     pk_save_config(void);
void     pk_apply_runtime_config(void);
void     pk_refresh_leds(void);
void     pk_trigger_blink(uint8_t count);
uint8_t  pk_gesture_flags(void); /* pk_config_t gesture_flags, for pk_events.c */
uint8_t  pk_gesture_layer(void); /* highest active layer, for pk_events.c */

/* Experimental "gestures per layer" build (keymap config.h: Nano 2, A+, Adept): the gesture
 * actions come from 8 virtual button-map cells, one per direction, starting at matrix
 * column PK_GESTURE_CELL_COL of row 0, instead of pk_config_t's gesture table. */
#ifndef PK_OPT_LAYER_GESTURES
#    define PK_OPT_LAYER_GESTURES 0
#endif
#define LED_FLAG_FADE 0x08 /* led_flags: colour changes fade, blinks become pulses */
/* VAL_INFO byte 24: the firmware fades the LED ring when LED_FLAG_FADE is set */
#define PK_CAP2_LED_FADE 0x10
/* VAL_INFO byte 24: VAL_LEDS_LAYERS byte 28 is the LED pulse (pk_config_t.led_pulse) */
#define PK_CAP2_LED_PULSE 0x20
/* VAL_INFO byte 18, above the build options (bits 0-3): more capabilities, as byte 26 is full.
 * Zero on older firmware. */
#define PK_CAP4_BUTTON_ENDS_GESTURES 0x10 /* DS2_FLAG_BUTTON_ENDS_GESTURES */
#define PK_CAP4_POINTER 0x20              /* VAL_EXTRAS bytes 24-25: vertical speed, averaged speed */
/* VAL_INFO byte 26: third capability byte (zero on older firmware). Bytes 27-29 are the
 * build date then: year (two digits), month, day, each BCD. */
#define PK_CAP3_LED_EXT 0x01 /* VAL_LEDS_EXT */
#define PK_CAP3_LAYER_FX 0x02 /* VAL_LEDS_EXT has the effect of each layer */
#define PK_CAP3_DIRS     0x04 /* ... and the colour for each way the ball rolls */
#define PK_CAP3_BALL_KEYS 0x08 /* PKC_GESTURE_LOCK, PKC_GESTURE_ONCE, PKC_ZOOM, PKC_ZOOM_CMD */
#define PK_CAP3_LAYER_STEP 0x20 /* PKC_LAYER_UP/DOWN, gesture_flags bits 3-7, any key on the wheels */
/* PKC_MODE_*, RT_TARGET_BALL_MODE, PK_EVT_BALL_MODE, VAL_EXTRAS byte 23. Together with PK_CAP3_MORE
 * and PK_CAP2_LAYER_GESTURES also VAL_LONG. */
#define PK_CAP3_MODES   0x40
#define PK_CAP3_VALID   0x80
#ifdef RGBLIGHT_ENABLE
#    define PK_CAP3 (PK_CAP3_VALID | PK_CAP3_BALL_KEYS | PK_CAP3_LAYER_STEP | PK_CAP3_MODES | PK_CAP3_MORE_IF_BUILT | PK_CAP3_LED_EXT | PK_CAP3_LAYER_FX | PK_CAP3_DIRS)
#else
#    define PK_CAP3 (PK_CAP3_VALID | PK_CAP3_BALL_KEYS | PK_CAP3_LAYER_STEP | PK_CAP3_MODES | PK_CAP3_MORE_IF_BUILT)
#endif
#ifdef RGBLIGHT_ENABLE
#    define PK_CAP2_LED_FADE_IF_BUILT (PK_CAP2_LED_FADE | PK_CAP2_LED_PULSE)
#else
#    define PK_CAP2_LED_FADE_IF_BUILT 0
#endif
void pk_led_fade_task(void);

/* VAL_INFO byte 24: VAL_RUNTIME knows RT_TARGET_LAYER, e.g. to leave a layer without a way back */
#define PK_CAP2_SET_LAYER 0x40

#define PK_CAP2_LAYER_GESTURES 0x08 /* VAL_INFO byte 24: this build has the gesture cells */
#if PK_OPT_LAYER_GESTURES
#    define PK_CAP2_LAYER_GESTURES_IF_BUILT PK_CAP2_LAYER_GESTURES
/* The cells' defaults in the keymaps, E SE S SW W NW N NE: layer 0 gets the usual default
 * gestures (kloopy devices.DEFAULT_GESTURE_KEYCODES), the other layers fall through to it. */
#    define PK_GESTURE_CELLS_DEFAULT LCG(KC_RGHT), C(KC_V), C(KC_C), C(KC_X), LCG(KC_LEFT), C(KC_Z), KC_MPLY, LCS(KC_Z)
#    define PK_GESTURE_CELLS_TRNS _______, _______, _______, _______, _______, _______, _______, _______
#else
#    define PK_CAP2_LAYER_GESTURES_IF_BUILT 0
#endif
/* Long flicks need the extra memory for their actions and work next to the gesture cells. */
#define PK_LONG_FLICKS (PK_OPT_LAYER_GESTURES && PK_OPT_MORE_SETTINGS)

uint16_t pk_current_cpi(void);  /* effective CPI, including a software-scaled sniper */
void     pk_apply_cpi(void);    /* push pk_current_cpi() to the sensor (+ software scale) */

/* ---- Device hooks (weak defaults are no-ops) ---------------------------- */

/* Fill device-specific defaults (wheel modes, LED colours...) after the core's. */
void pk_device_set_defaults(pk_config_t *cfg);
/* Called at the end of pk_apply_runtime_config(), e.g. to sync a handedness layer. */
void pk_device_apply_runtime(void);
/* The first layer PKC_LAYER_UP/DOWN may stop at besides the base layer: 1, on the A+ 2 (its
 * layer 1 is the base layer for the left hand). */
uint8_t pk_device_first_layer(void);
/* Called from keyboard_post_init_user() before the settings are loaded. */
void pk_device_post_init(void);
/* Device keycodes; return false if handled. Runs after the core's handlers. */
bool pk_device_process_record(uint16_t keycode, keyrecord_t *record);
/* Scroll wheels etc.; runs after rotation and drag scroll. */
report_mouse_t pk_device_pointing_task(report_mouse_t mouse_report);
/* Highest layer to use for LED colour selection (default: top of layer_state). */
uint8_t pk_device_led_layer(void);

/* pk_sysinfo.c */
void pk_sysinfo_get(uint8_t *data);
