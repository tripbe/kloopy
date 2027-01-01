#pragma once
/* Enough of QMK to run the whole core (ploopy_kde.c) on the computer: see test_core.c. */
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#define PROGMEM
#define MATRIX_ROWS 1
#define PK_OPT_LAYER_GESTURES 1
#define PK_OPT_MORE_SETTINGS 1
#define PK_GESTURE_CELL_COL 6
#define MATRIX_COLS 14
#define EECONFIG_USER_DATA_SIZE 512
#define DYNAMIC_KEYMAP_LAYER_COUNT 8
#define PK_DEVICE_TYPE 3
typedef struct { uint8_t col, row; } keypos_t;
typedef struct { keypos_t key; bool pressed; uint16_t time; } keyevent_t;
typedef struct { keyevent_t event; struct { uint8_t count; } tap; } keyrecord_t;
typedef int16_t mouse_xy_report_t; typedef int16_t mouse_hv_report_t;
typedef struct { uint8_t buttons; int16_t x,y,v,h; } report_mouse_t;
typedef uint32_t layer_state_t;
typedef union { uint8_t raw; struct { bool num_lock:1; bool caps_lock:1; bool scroll_lock:1; }; } led_t;
typedef union { uint32_t raw; struct { uint8_t dpi_config; }; } keyboard_config_t;
extern keyboard_config_t keyboard_config; extern uint16_t dpi_array[5]; extern bool is_drag_scroll;
extern layer_state_t layer_state, default_layer_state;
#define MAKE_KEYPOS(r,c) ((keypos_t){.row=(r),.col=(c)})
#define MAKE_KEYEVENT(r,c,p) ((keyevent_t){.key=MAKE_KEYPOS(r,c),.pressed=(p),.time=1})
#define CONSTRAIN_HID_XY(v) ((v)<-32767?-32767:(v)>32767?32767:(v))
enum {KC_NO,KC_TRNS,KC_A=4,KC_C=6,KC_D,KC_V=0x19,KC_X=0x1B,KC_Z=0x1D,KC_TAB=0x2B,KC_RGHT=0x4F,KC_LEFT=0x50,KC_VOLU=0xA9,KC_VOLD,KC_MNXT,KC_MPRV,KC_MPLY=0xAE,KC_BRIU=0xBD,KC_BRID,MS_BTN1=0xD1,MS_BTN2,KC_LCTL=0xE0,KC_LSFT,KC_LALT,KC_LGUI};
#define C(k) (0x100|(k))
#define LCG(k) (0x900|(k))
#define LCS(k) (0x300|(k))
#define MOD_LALT 4
#define MOD_LSFT 2
#define MOD_BIT(k) (1<<((k)&7))
#define SAFE_RANGE 0x7E40
#define DPI_CONFIG 0x7E00
#define DRAG_SCROLL 0x7E01
#define QK_MACRO 0x7700
#define IS_QK_MOD_TAP(k) ((k)>=0x2000&&(k)<=0x3FFF)
#define IS_QK_LAYER_TAP(k) ((k)>=0x4000&&(k)<=0x4FFF)
#define IS_QK_MACRO(k) ((k)>=0x7700&&(k)<=0x777F)
#define IS_QK_MOMENTARY(k) ((k)>=0x5220&&(k)<=0x523F)
#define IS_QK_TO(k) ((k)>=0x5200&&(k)<=0x521F)
#define IS_QK_TOGGLE_LAYER(k) ((k)>=0x5260&&(k)<=0x527F)
#define QK_MOMENTARY_GET_LAYER(k) ((k)&31)
#define QK_TO_GET_LAYER(k) ((k)&31)
#define QK_TOGGLE_LAYER_GET_LAYER(k) ((k)&31)
#define QK_BOOTLOADER 0x7C00
#define QK_REBOOT 0x7C01
#define QK_CLEAR_EEPROM 0x7C03
#define QK_MAKE 0x7C04
extern uint32_t fake_now;
#define timer_read32() fake_now
#define timer_read() ((uint16_t)fake_now)
#define timer_elapsed32(t) ((uint32_t)(fake_now-(t)))
#define timer_elapsed(t) ((uint16_t)((uint16_t)fake_now-(t)))
#define timer_expired32(c,f) ((uint32_t)((c)-(f))<0x80000000u)
uint8_t get_highest_layer(layer_state_t s); uint8_t get_mods(void);
void register_mods(uint8_t); void unregister_mods(uint8_t); void register_code16(uint16_t); void unregister_code16(uint16_t); void tap_code16(uint16_t);
void layer_on(uint8_t); void layer_off(uint8_t); void layer_invert(uint8_t); void layer_move(uint8_t); void layer_clear(void);
led_t host_keyboard_led_state(void); void pointing_device_set_cpi(uint16_t); uint16_t pointing_device_get_cpi(void); report_mouse_t pointing_device_get_report(void);
void eeconfig_read_user_datablock(void*,uint32_t,uint32_t); void eeconfig_update_user_datablock(const void*,uint32_t,uint32_t); void eeconfig_update_kb(uint32_t);
uint16_t keymap_key_to_keycode(uint8_t,keypos_t); uint8_t layer_switch_get_layer(keypos_t); void action_exec(keyevent_t);
bool matrix_is_on(uint8_t,uint8_t); void reset_keyboard(void);
bool process_record_user(uint16_t,keyrecord_t*);
void dynamic_keymap_macro_send(uint8_t); void dynamic_keymap_reset(void); void dynamic_keymap_macro_reset(void); void raw_hid_send(uint8_t*,uint8_t);
enum {id_dynamic_keymap_set_keycode=5,id_dynamic_keymap_reset=6,id_custom_set_value=7,id_custom_get_value=8,id_custom_save=9,id_eeprom_reset=10,id_dynamic_keymap_macro_set_buffer=15,id_dynamic_keymap_macro_reset=16,id_dynamic_keymap_set_buffer=19,id_dynamic_keymap_set_encoder=21,id_unhandled=255};
#define RAW_EPSIZE 32
typedef struct { bool enabled; float takeoff,growth_rate,offset,limit; } pointing_device_accel_config_t; extern pointing_device_accel_config_t g_pointing_device_accel_config;
#define QMK_BUILDDATE "2026-12-28-10:00:00"
typedef struct { int unused; } MidiDevice; extern MidiDevice midi_device;
void midi_send_cc(MidiDevice*,uint8_t,uint8_t,uint8_t); void midi_send_noteon(MidiDevice*,uint8_t,uint8_t,uint8_t); void midi_send_noteoff(MidiDevice*,uint8_t,uint8_t,uint8_t);
