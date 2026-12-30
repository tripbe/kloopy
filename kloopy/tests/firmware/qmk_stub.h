/* Minimal stand-ins for the QMK pieces pk_bootguard.c and pk_taphold.c use, so they can be
 * compiled and tested on the host (test_firmware_guard.py). Values only need to be
 * consistent with the stub ploopy_kde.h, not with QMK. */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define MATRIX_ROWS 1
#define MATRIX_COLS 8
#define EECONFIG_USER_DATA_SIZE 288

typedef struct { uint8_t row, col; } keypos_t;
typedef struct { keypos_t key; bool pressed; uint16_t time; } keyevent_t;
typedef struct { keyevent_t event; } keyrecord_t;

#define KC_NO 0x0000
#define KC_TRNS 0x0001
#define KC_LCTL 0x00E0
#define MS_BTN2 0x00D2
#define QK_MOMENTARY 0x5220
#define QK_TO 0x5200
#define QK_TOGGLE_LAYER 0x5260
#define QK_MACRO 0x7700
#define IS_QK_MACRO(k) ((k) >= 0x7700 && (k) <= 0x777F)
#define IS_QK_MOMENTARY(k) ((k) >= 0x5220 && (k) <= 0x523F)
#define IS_QK_TO(k) ((k) >= 0x5200 && (k) <= 0x521F)
#define IS_QK_TOGGLE_LAYER(k) ((k) >= 0x5260 && (k) <= 0x527F)
#define QK_MOMENTARY_GET_LAYER(k) ((k) & 0x1F)
#define QK_TO_GET_LAYER(k) ((k) & 0x1F)
#define QK_TOGGLE_LAYER_GET_LAYER(k) ((k) & 0x1F)
#define QK_BOOTLOADER 0x7C00
#define QK_REBOOT 0x7C01
#define QK_CLEAR_EEPROM 0x7C03
#define QK_MAKE 0x7C04
#define SAFE_RANGE 0x7E40
#define id_unhandled 0xFF

extern uint32_t fake_now;
static inline uint32_t timer_read32(void) { return fake_now; }
static inline uint16_t timer_read(void) { return (uint16_t)fake_now; }
static inline uint32_t timer_elapsed32(uint32_t t) { return fake_now - t; }

bool matrix_is_on(uint8_t row, uint8_t col);
void reset_keyboard(void);
void register_code16(uint16_t kc);
void tap_code16(uint16_t kc);
void unregister_code16(uint16_t kc);
void layer_on(uint8_t l);
void layer_off(uint8_t l);
void layer_invert(uint8_t l);
void layer_move(uint8_t l);
uint8_t layer_switch_get_layer(keypos_t key);
void dynamic_keymap_macro_send(uint8_t id);
void eeconfig_read_user_datablock(void *data, uint8_t offset, uint8_t size);
void eeconfig_update_user_datablock(const void *data, uint8_t offset, uint8_t size);
bool process_record_user(uint16_t keycode, keyrecord_t *record);
