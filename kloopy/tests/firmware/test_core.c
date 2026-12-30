/* The whole firmware core on the computer: commands from USB, buttons and ball movement go through the
 * functions QMK calls. Run by test_firmware_core.py. */
#include <stddef.h>
#include <stdio.h>
#include "ploopy_kde.h"
#include "pk_bootguard.h"
#include "pk_events.h"
#include "pk_gestures.h"
#include "pk_taphold.h"

#define CHECK(what) do { if (!(what)) { printf("line %d: %s\n", __LINE__, #what); failed++; } } while (0)

/* ---- QMK ---- */
uint32_t fake_now = 1000;
keyboard_config_t keyboard_config;
uint16_t dpi_array[5];
bool is_drag_scroll;
layer_state_t layer_state = 0, default_layer_state = 1;
pointing_device_accel_config_t g_pointing_device_accel_config;

static uint8_t  eeprom[512], mods;
static uint16_t keymap[8][MATRIX_COLS], held, keys_down, keys_up, last_tap;
static bool     buttons[MATRIX_COLS];
static int      failed, reboots, keymap_resets;

uint8_t get_highest_layer(layer_state_t s) { int l = 0; for (int i = 0; i < 32; i++) if (s >> i & 1) l = i; return l; }
uint8_t get_mods(void) { return mods; }
void register_mods(uint8_t m) { mods |= m; }
void unregister_mods(uint8_t m) { mods &= ~m; }
void register_code16(uint16_t k) { held = k; }
void unregister_code16(uint16_t k) { if (held == k) held = 0; }
void tap_code16(uint16_t k) { last_tap = k; keys_up += k == KC_VOLU; keys_down += k == KC_VOLD; }
layer_state_t layer_state_set_user(layer_state_t);
static void set_layers(layer_state_t s) { layer_state = layer_state_set_user(s); }
void layer_on(uint8_t l) { set_layers(layer_state | 1u << l); }
void layer_off(uint8_t l) { set_layers(layer_state & ~(1u << l)); }
void layer_invert(uint8_t l) { set_layers(layer_state ^ 1u << l); }
void layer_move(uint8_t l) { set_layers(1u << l); }
void layer_clear(void) { set_layers(0); }
led_t host_keyboard_led_state(void) { led_t l = {0}; return l; }
void pointing_device_set_cpi(uint16_t c) {}
void eeconfig_read_user_datablock(void *d, uint32_t o, uint32_t n) { memcpy(d, eeprom + o, n); }
void eeconfig_update_user_datablock(const void *d, uint32_t o, uint32_t n) { memcpy(eeprom + o, d, n); }
void eeconfig_update_kb(uint32_t v) {}
uint16_t keymap_key_to_keycode(uint8_t l, keypos_t k) { return k.col < MATRIX_COLS && l < 8 ? keymap[l][k.col] : 0; }
uint8_t layer_switch_get_layer(keypos_t k) {
    for (int l = 7; l >= 0; l--) if ((layer_state | default_layer_state) >> l & 1 && keymap[l][k.col] != KC_TRNS) return l;
    return 0;
}
bool pre_process_record_user(uint16_t, keyrecord_t *);
void action_exec(keyevent_t e) {
    static uint16_t pressed_as[MATRIX_COLS];
    if (e.pressed) pressed_as[e.key.col] = keymap[layer_switch_get_layer(e.key)][e.key.col];
    uint16_t    k = pressed_as[e.key.col];
    keyrecord_t r = {.event = e};
    if (!pre_process_record_user(k, &r) || !process_record_user(k, &r)) return;
    if (e.pressed) register_code16(k); else unregister_code16(k);
}
bool matrix_is_on(uint8_t r, uint8_t c) { return buttons[c]; }
void reset_keyboard(void) { reboots++; }
void dynamic_keymap_macro_send(uint8_t i) {}
void dynamic_keymap_reset(void) { keymap_resets++; }
void dynamic_keymap_macro_reset(void) {}
void raw_hid_send(uint8_t *d, uint8_t n) {}
void pk_sysinfo_get(uint8_t *d) {}
void via_custom_value_command_kb(uint8_t *, uint8_t);
bool via_command_kb(uint8_t *, uint8_t);
void housekeeping_task_user(void);
void keyboard_post_init_user(void);
report_mouse_t pointing_device_task_user(report_mouse_t);

/* ---- the user and the app ---- */
static void send(uint8_t cmd, uint8_t value, uint8_t a, uint8_t b) {
    uint8_t d[32] = {cmd, PLOOPY_CUSTOM_CHANNEL, value, a, b};
    via_command_kb(d, 32);
    via_custom_value_command_kb(d, 32);
}
static void roll(int ms, int x, int y) {
    while (ms-- > 0) {
        fake_now++;
        pointing_device_task_user((report_mouse_t){.x = x, .y = y});
        housekeeping_task_user();
    }
}
static void button(int col, bool down) { buttons[col] = down; action_exec(MAKE_KEYEVENT(0, col, down)); }
static void slot(uint8_t i, uint16_t tap, uint16_t hold, uint8_t flags) {
    uint8_t d[32] = {id_custom_set_value, PLOOPY_CUSTOM_CHANNEL, VAL_TAPHOLD, i, tap >> 8, tap, hold >> 8, hold};
    d[13] = flags;
    via_custom_value_command_kb(d, 32);
}
static void boot(void) {
    for (int l = 0; l < 8; l++) for (int c = 0; c < MATRIX_COLS; c++) keymap[l][c] = l ? KC_TRNS : MS_BTN1;
    layer_state = 0;
    held = 0;
    keyboard_post_init_user();
    roll(5, 0, 0);
}

/* ---- tests ---- */
static void bootloader_needs_a_still_ball(void) {
    for (int practice = 0; practice < 2; practice++) {
        boot();
        send(id_custom_get_value, VAL_EVENTS, 10, 0);
        if (practice) send(id_custom_set_value, VAL_RUNTIME, RT_TARGET_GESTURES, PK_GESTURE_AUTO_PRACTICE);
        reboots = 0;
        send(id_custom_save, SAVE_OP_BOOTLOADER, 0, 0);
        button(0, true);
        roll(2100, 5, 0);
        button(0, false);
        roll(500, 0, 0);
        CHECK(reboots == 0);
        roll(60000, 0, 0); /* the window closes */
    }
    boot();
    send(id_custom_save, SAVE_OP_BOOTLOADER, 0, 0);
    button(0, true);
    roll(2100, 0, 0);
    button(0, false);
    roll(500, 0, 0);
    CHECK(reboots > 0); /* the real one never returns, this one is called again */
}

static void reset_keeps_the_shape(void) {
    boot();
    uint8_t shape = ext_cfg.keymap_layers;
    CHECK(shape != 0);
    send(id_custom_save, SAVE_OP_RESET_DEFAULTS, 0, 0);
    CHECK(ext_cfg.keymap_layers == shape);
    pk_config_t stored;
    memcpy(&stored, eeprom, sizeof(stored));
    CHECK(stored.keymap_layers == shape);
    /* as if other firmware had run last */
    eeprom[offsetof(pk_config_t, keymap_layers)] = 4;
    keymap_resets = 0;
    boot();
    CHECK(keymap_resets == 1);
}

static void gesture_layers_come_back(void) {
    boot();
    pk_more.gesture_layers = 1 << 2 | 1 << 3;
    keymap[2][1] = PKC_GESTURE_LOCK;
    send(id_custom_set_value, VAL_RUNTIME, RT_TARGET_LAYER, 2);
    roll(5, 0, 0);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON);
    send(id_custom_set_value, VAL_RUNTIME, RT_TARGET_LAYER, 3);
    roll(5, 0, 0);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON);
    send(id_custom_set_value, VAL_RUNTIME, RT_TARGET_LAYER, 2);
    send(id_custom_get_value, VAL_EVENTS, 10, 0);
    roll(5, 0, 0);
    send(id_custom_set_value, VAL_RUNTIME, RT_TARGET_GESTURES, PK_GESTURE_AUTO_PRACTICE);
    roll(5, 0, 0);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_PRACTICE);
    button(0, true);
    button(0, false);
    roll(5, 0, 0);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON);
    /* the user's own "Gestures on / off" does give the pointer back */
    button(1, true);
    button(1, false);
    roll(50, 0, 0);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF);
    send(id_custom_set_value, VAL_RUNTIME, RT_TARGET_LAYER, 0);
    roll(5, 0, 0);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF);
    pk_more.gesture_layers = 0;
}

static void any_button_ends_gestures(void) {
    for (int setting = 0; setting < 2; setting++) {
        boot();
        ext_cfg.ds2_flags = setting ? DS2_FLAG_BUTTON_ENDS_GESTURES : 0;
        keymap[0][0] = PKC_GESTURE_LOCK;
        keymap[0][3] = KC_A;
        held         = 0;
        button(0, true);
        button(0, false);
        CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON); /* the key for it switches it on */
        button(3, true);
        CHECK(pk_gesture_auto_get() == (setting ? PK_GESTURE_AUTO_OFF : PK_GESTURE_AUTO_ON));
        CHECK(held == (setting ? 0 : KC_A)); /* the button that ends it does nothing else */
        button(3, false);
        CHECK(held == 0);
        if (setting) { /* and works again from the next press on */
            button(3, true);
            CHECK(held == KC_A);
            button(3, false);
            CHECK(held == 0);
        } else {
            button(0, true);
            button(0, false);
        }
        CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF);
        if (setting) { /* its own key ends it, too, instead of switching it on again */
            button(0, true);
            button(0, false);
            button(0, true);
            button(0, false);
            CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF);
        }
        pk_gesture_auto_keep_on(); /* a layer for gestures: its buttons have to work */
        button(3, true);
        CHECK(held == KC_A && pk_gesture_auto_get() == PK_GESTURE_AUTO_ON);
        button(3, false);
        pk_gesture_auto_off();
    }
}

static void drag_action_follows_the_ball(void) {
    boot();
    keymap[0][2] = PKC_DRAG_ACTION;
    ext_cfg.dragact_keys[0] = KC_VOLU;
    ext_cfg.dragact_keys[1] = KC_VOLD;
    ext_cfg.dragact_step    = 5;
    keys_up = keys_down = 0;
    button(2, true);
    roll(3000, 0, 24);
    CHECK(keys_down > 1000 && keys_up == 0);
    keys_down = 0;
    roll(200, 0, -4);
    CHECK(keys_up > 100 && keys_down == 0);
    ext_cfg.dragact_step = 60; /* slow rolling still adds up */
    keys_down = 0;
    roll(300, 0, 2);
    CHECK(keys_down >= 9 && keys_down <= 10);
    button(2, false);
}

static void no_key_stays_down(void) {
    for (int reset = 0; reset < 2; reset++) {
        for (int movement = 0; movement < 2; movement++) {
            boot();
            keymap[0][3] = PKC_TH_0;
            slot(0, KC_A, KC_LCTL, movement ? PK_TH_FLAG_MOVEMENT : 0);
            pk_taphold_save();
            button(3, true);
            roll(400, 0, 0);
            CHECK(held == KC_LCTL);
            send(id_custom_save, reset ? SAVE_OP_RESET_DEFAULTS : SAVE_OP_RELOAD, 0, 0);
            CHECK(held == 0);
            button(3, false);
            roll(400, 0, 0);
            CHECK(held == 0);
        }
    }
}

static bool scrolls(void) {
    report_mouse_t r = {0};
    int            sum = 0;
    for (int i = 0; i < 100; i++) {
        fake_now++;
        r = pointing_device_task_user((report_mouse_t){.x = 0, .y = 5});
        sum += abs(r.v);
    }
    return sum > 0;
}

static void slot_ends_its_own_drag_scroll(void) {
    boot();
    ext_cfg.ds2_flags |= DS2_FLAG_END_ON_KEYPRESS;
    ext_cfg.hw_flags |= HW_FLAG_DRAG_TOGGLE;
    keymap[0][3] = PKC_TH_0;
    keymap[0][4] = PKC_TH_1;
    slot(0, PKC_DRAG_SCROLL, KC_NO, 0);
    slot(1, KC_A, KC_NO, 0);
    CHECK(!scrolls());
    for (int i = 0; i < 2; i++) {
        button(3, true);
        roll(20, 0, 0);
        button(3, false);
        roll(400, 0, 0);
        CHECK(scrolls() == (i == 0));
    }
    button(3, true);
    button(3, false);
    roll(400, 0, 0);
    CHECK(scrolls());
    button(4, true); /* a slot that does something else ends it, like any key */
    button(4, false);
    roll(400, 0, 0);
    CHECK(!scrolls());
    slot(0, 0, 0, 0);
}

static void impossible_actions_press_nothing(void) {
    boot();
    keymap[0][3] = PKC_TH_0;
    slot(0, 0x5282, KC_NO, 0); /* one-shot layer 2; its low byte is Caps Lock */
    held = 0;
    button(3, true);
    CHECK(held == 0);
    button(3, false);
    roll(400, 0, 0);
    keymap[0][2] = PKC_DRAG_ACTION;
    ext_cfg.dragact_keys[1] = QK_MACRO + 4;
    last_tap = 0;
    button(2, true);
    roll(3, 0, 60);
    CHECK(last_tap == 0);
    button(2, false);
}

int main(void) {
    bootloader_needs_a_still_ball();
    reset_keeps_the_shape();
    gesture_layers_come_back();
    any_button_ends_gestures();
    drag_action_follows_the_ball();
    no_key_stays_down();
    slot_ends_its_own_drag_scroll();
    impossible_actions_press_nothing();
    printf(failed ? "%d checks failed\n" : "OK\n", failed);
    return failed ? 1 : 0;
}
