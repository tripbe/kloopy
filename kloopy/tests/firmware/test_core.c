/* The whole firmware core on the computer: commands from USB, buttons and ball movement go through the
 * functions QMK calls. Run by test_firmware_core.py. */
#include <stddef.h>
#include <stdio.h>
#include "ploopy_kde.h"
#include "pk_bootguard.h"
#include "pk_events.h"
#include "pk_gestures.h"
#include "pk_pointer.h"
#include "pk_taphold.h"
#include "pk_terminal.h"
#include "pk_core.h"
#include "pk_midi.h"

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
static int      louder, failed, reboots, keymap_resets;

uint8_t get_highest_layer(layer_state_t s) { int l = 0; for (int i = 0; i < 32; i++) if (s >> i & 1) l = i; return l; }
uint8_t get_mods(void) { return mods; }
void register_mods(uint8_t m) { mods |= m; }
void unregister_mods(uint8_t m) { mods &= ~m; }
void register_code16(uint16_t k) { held = k; louder += k == KC_VOLU; }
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
static uint8_t  told[8][3]; /* the button events since the last look */
static int      tells, held_back, held_back_key;
void raw_hid_send(uint8_t *d, uint8_t n) { if (d[0] == PK_EVT_MARKER && d[2] == PK_EVT_BUTTON && tells < 8) memcpy(told[tells++], &d[4], 3);
    if (d[0] == PK_EVT_MARKER && d[2] == PK_EVT_HELD_BACK) { held_back++; held_back_key = d[4]; } }
static report_mouse_t raw_report;
uint16_t pointing_device_get_cpi(void) { return 1000; }
report_mouse_t pointing_device_get_report(void) { return raw_report; }
bool pointing_device_accel_should_process(void);
report_mouse_t pointing_device_task_pointing_device_accel_user(report_mouse_t);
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

static report_mouse_t point(int x, int y) {
    fake_now++;
    report_mouse_t r = pointing_device_task_user((report_mouse_t){.x = x, .y = y});
    housekeeping_task_user();
    return r;
}

static void vertical_speed(void) {
    boot();
    CHECK(pk_pointer_vertical_pct() == 100 && point(3, 7).y == 7); /* zeros of older settings */
    pk_th_table.vertical_pct = 50;
    pk_apply_runtime_config();
    int x = 0, y = 0;
    for (int i = 0; i < 100; i++) { report_mouse_t r = point(1, 1); x += r.x; y += r.y; }
    CHECK(x == 100 && y == 50); /* slow movement isn't lost */
    for (int i = 0; i < 100; i++) y += point(0, -1).y;
    CHECK(y == 0);
    pk_th_table.vertical_pct = 250;
    CHECK(point(0, 20000).y == 32767); /* and doesn't wrap around */
    pk_th_table.vertical_pct = 0xFF;
    CHECK(point(0, 9).y == 9);
    /* an app that doesn't know the two settings leaves them alone */
    uint8_t d[32] = {id_custom_set_value, PLOOPY_CUSTOM_CHANNEL, VAL_EXTRAS};
    d[24] = 80; d[25] = 12;
    via_custom_value_command_kb(d, 32);
    CHECK(pk_th_table.vertical_pct == 80 && pk_th_table.accel_smooth_ms == 12);
    d[0] = id_custom_set_value; d[24] = d[25] = 0;
    via_custom_value_command_kb(d, 32);
    CHECK(pk_th_table.vertical_pct == 80 && pk_th_table.accel_smooth_ms == 12);
    slot(0, KC_A, 0, 0); /* and slots don't touch them */
    send(id_custom_save, SAVE_OP_COMMIT, 0, 0);
    boot();
    CHECK(pk_th_table.vertical_pct == 80 && pk_th_table.slots[0].tap == KC_A);
    pk_taphold_reset();
    CHECK(pk_pointer_vertical_pct() == 100 && pk_pointer_smooth_ms() == 0);
}

/* The factor drashna's module would come to for a report of x counts, ms after the last one */
static float factor(int ms, int x) {
    fake_now += ms;
    raw_report = (report_mouse_t){.x = x};
    CHECK(pointing_device_accel_should_process());
    pointing_device_accel_config_t *c = &g_pointing_device_accel_config;
    float v = (float)x / ms;
    float f = 1 - (1 - c->limit) / powf(1 + expf(c->takeoff * (v - c->offset)), c->growth_rate / c->takeoff);
    pointing_device_task_pointing_device_accel_user(raw_report);
    return f;
}

static void steadier_acceleration(void) {
    boot();
    ext_cfg.hw_flags |= HW_FLAG_ACCEL;
    pk_th_table.accel_smooth_ms = 0;
    pk_apply_runtime_config();
    float steady = factor(1, 3), slow = factor(1, 1), fast = factor(1, 5);
    CHECK(slow < steady && steady < fast);
    pk_th_table.accel_smooth_ms = 20;
    pk_apply_runtime_config();
    for (int i = 0; i < 400; i++) factor(1, 3);
    CHECK(fabsf(factor(1, 3) - steady) < 0.001f); /* a steady movement: as without */
    float lo = 1, hi = 0;
    for (int i = 0; i < 400; i++) { /* the same speed, counted unevenly */
        float f = factor(1, i % 2 ? 5 : 1);
        if (f < lo) lo = f;
        if (f > hi) hi = f;
    }
    CHECK(hi - lo < (fast - slow) / 10);
    CHECK(fabsf((hi + lo) / 2 - steady) < 0.02f);
    for (int i = 0; i < 20; i++) factor(1, 5); /* 20 ms: half way from 3 to 5 */
    CHECK(fabsf(factor(1, 5) - factor(1000, 4000)) < 0.06f);
    float first = factor(1000, 1); /* after a rest: nothing left of the speed before */
    CHECK(first < slow);
    CHECK(g_pointing_device_accel_config.growth_rate == ext_cfg.accel_growth_x100 / 100.0f);
    CHECK(g_pointing_device_accel_config.limit == ext_cfg.accel_limit_x100 / 100.0f);
    ext_cfg.hw_flags &= ~HW_FLAG_ACCEL;
    pk_th_table.accel_smooth_ms = 0;
}

static bool only(int col, int layer, int what) {
    bool ok = tells == 1 && told[0][0] == col && told[0][1] == layer && told[0][2] == what;
    tells = 0;
    return ok;
}

static void buttons_tell_the_guide(void) {
    boot();
    pk_events_request((uint8_t[32]){0, 0, 0, 0}); /* nobody listens */
    tells = 0;
    keymap[0][1] = KC_A;
    button(1, true); button(1, false);
    CHECK(tells == 0);
    send(id_custom_get_value, VAL_EVENTS, 30, 0);
    button(1, true); button(1, false);
    CHECK(only(1, 0, PK_EVT_BUTTON_PRESS));
    layer_on(2);
    button(1, true); button(1, false);
    CHECK(only(1, 0, PK_EVT_BUTTON_PRESS)); /* transparent: the layer it is from */
    keymap[2][1] = KC_C;
    button(1, true); button(1, false);
    CHECK(only(1, 2, PK_EVT_BUTTON_PRESS));
    layer_off(2);
    keymap[0][8] = KC_A; /* a gesture's cell */
    button(8, true); button(8, false);
    CHECK(tells == 0);
    keymap[0][2] = PKC_TH_0;
    slot(0, KC_C, KC_V, 0);
    button(2, true); roll(20, 0, 0);
    CHECK(tells == 0); /* not decided yet */
    button(2, false);
    CHECK(only(2, 0, PK_EVT_BUTTON_TAP));
    button(2, true); roll(400, 0, 0); button(2, false); roll(50, 0, 0);
    CHECK(only(2, 0, PK_EVT_BUTTON_HOLD));
    slot(0, KC_C, KC_V, PK_TH_FLAG_MOVEMENT);
    button(2, true); roll(20, 5, 0); button(2, false); roll(50, 0, 0);
    CHECK(only(2, 0, PK_EVT_BUTTON_HOLD));
    button(2, true); roll(20, 0, 0); button(2, false); roll(50, 0, 0);
    CHECK(only(2, 0, PK_EVT_BUTTON_TAP));
    slot(0, 0, 0, 0);
    send(id_custom_get_value, VAL_EVENTS, 0, 0);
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

static void one_slot_on_two_buttons(void) {
    for (int movement = 0; movement < 2; movement++) {
        for (int wait = 0; wait < 2; wait++) { /* the second press before or after the first one is a hold */
            for (int first = 0; first < 2; first++) {
                boot();
                keymap[0][3] = keymap[0][4] = PKC_TH_0;
                slot(0, KC_A, KC_LCTL, movement ? PK_TH_FLAG_MOVEMENT : 0);
                button(3, true);
                roll(wait ? 400 : 20, 0, 0);
                button(4, true);
                roll(400, 0, 0);
                CHECK(held == KC_LCTL);
                button(first ? 3 : 4, false);
                roll(400, 0, 0);
                CHECK(held == (first ? 0 : KC_LCTL)); /* the one that was pressed first counts */
                button(first ? 4 : 3, false);
                roll(400, 0, 0);
                CHECK(held == 0);
            }
        }
    }
    /* a double tap across both buttons still works, and doesn't hang */
    uint8_t d[32] = {id_custom_set_value, PLOOPY_CUSTOM_CHANNEL, VAL_TAPHOLD, 0, 0, KC_A, 0, KC_LCTL, 0, KC_VOLU};
    via_custom_value_command_kb(d, 32);
    louder = 0;
    button(3, true); button(3, false); roll(20, 0, 0);
    button(4, true); button(4, false); roll(400, 0, 0);
    CHECK(louder == 1);
    button(3, true);
    roll(400, 0, 0);
    CHECK(held == KC_LCTL);
    button(3, false);
    CHECK(held == 0);
    /* a release that never came: the next press lets go first and works */
    button(3, true);
    roll(400, 0, 0);
    button(3, true);
    CHECK(held == 0);
    roll(400, 0, 0);
    CHECK(held == KC_LCTL);
    button(3, false);
    CHECK(held == 0);
    slot(0, 0, 0, 0);
}

static void broken_stored_settings(void) {
    boot();
    send(id_custom_save, SAVE_OP_RESET_DEFAULTS, 0, 0);
    pk_config_t good = ext_cfg;
    boot();
    CHECK(memcmp(&good, &ext_cfg, sizeof(good)) == 0); /* the defaults are within the ranges */
    ext_cfg.sniper_dpi        = 0;
    ext_cfg.accel_takeoff_x10 = 0;
    ext_cfg.dpi_presets[2]    = 0;
    ext_cfg.vert_speed_div    = 0;
    ext_cfg.active_dpi_index  = 200;
    ext_cfg.sensor_angle_full = 9999;
    ext_cfg.deadzone          = 0xFFFF;
    pk_th_table.slots[2].term_div10 = 1;
    pk_save_config();
    uint8_t stored[sizeof(eeprom)];
    memcpy(stored, eeprom, sizeof(eeprom));
    boot();
    CHECK(ext_cfg.sniper_dpi == PK_SNIPER_MIN && ext_cfg.accel_takeoff_x10 == 1 && ext_cfg.dpi_presets[2] == PK_DPI_MIN);
    CHECK(ext_cfg.vert_speed_div == 1 && ext_cfg.active_dpi_index == 1 && ext_cfg.sensor_angle_full == 180);
    CHECK(ext_cfg.deadzone == PK_DEADZONE_MAX && pk_th_table.slots[2].term_div10 == PK_TH_MIN_TERM_DIV10);
    CHECK(memcmp(ext_cfg.gesture_keycodes, good.gesture_keycodes, sizeof(good.gesture_keycodes)) == 0);
    CHECK(memcmp(stored, eeprom, sizeof(eeprom)) == 0); /* starting writes nothing */
    send(id_custom_save, SAVE_OP_RESET_DEFAULTS, 0, 0);
}

static void what_the_app_may_send(void) {
    boot();
    uint8_t d[32] = {id_custom_set_value, PLOOPY_CUSTOM_CHANNEL, VAL_WHEEL_LAYER, 9, 5};
    pk_config_t before = ext_cfg;
    via_custom_value_command_kb(d, 32);
    CHECK(d[0] == id_unhandled && memcmp(&before, &ext_cfg, sizeof(before)) == 0);
    /* an unknown save operation stores nothing */
    uint8_t stored[sizeof(eeprom)];
    memcpy(stored, eeprom, sizeof(eeprom));
    ext_cfg.led_brightness ^= 1;
    uint8_t s[32] = {id_custom_save, PLOOPY_CUSTOM_CHANNEL, 0x42};
    via_custom_value_command_kb(s, 32);
    CHECK(s[0] == id_unhandled && memcmp(stored, eeprom, sizeof(eeprom)) == 0);
    ext_cfg.led_brightness ^= 1;
    /* the hardware settings alone keep an angle their byte can't say, and still set another one */
    ext_cfg.sensor_angle_full = 170;
    uint8_t h[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_HARDWARE};
    via_custom_value_command_kb(h, 32);
    h[0] = id_custom_set_value;
    via_custom_value_command_kb(h, 32);
    CHECK(ext_cfg.sensor_angle_full == 170);
    h[19] = (uint8_t)-20;
    via_custom_value_command_kb(h, 32);
    CHECK(ext_cfg.sensor_angle_full == -20 && ext_cfg.sensor_angle_deg == -20);
    h[19] = 0;
    via_custom_value_command_kb(h, 32);
    /* saving ends the wait for the bootloader's hold */
    send(id_custom_save, SAVE_OP_BOOTLOADER, 0, 0);
    CHECK(pk_bootguard_state() == PK_BOOT_ARMED);
    send(id_custom_save, SAVE_OP_COMMIT, 0, 0);
    CHECK(pk_bootguard_state() != PK_BOOT_ARMED);
}

/* Ctrl+C -> Ctrl+Shift+C, Ctrl+V -> Ctrl+Shift+V; Ctrl+X and Ctrl+Z held back. Returns the lease granted. */
static int terminal(uint8_t secs) {
    uint8_t d[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_TERMINAL, secs, 2, 1, KC_C, 3, KC_C, 1, KC_V, 3, KC_V, 1, KC_X, 1, KC_Z};
    via_command_kb(d, 32);
    via_custom_value_command_kb(d, 32);
    return d[0] == id_custom_get_value ? d[3] : -1;
}

#if !PK_OPT_TERMINAL
static void shortcuts_in_a_terminal(void) { /* built without it: not offered, and every key is itself */
    boot();
    uint8_t info[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_INFO};
    via_custom_value_command_kb(info, 32);
    CHECK(!(info[18] & PK_CAP4_TERMINAL));
    CHECK(terminal(10) == -1);
    CHECK(pk_terminal_key(C(KC_C)) == C(KC_C) && !pk_terminal_process(C(KC_X), true));
}
#else
static void shortcuts_in_a_terminal(void) {
    boot();
    uint8_t info[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_INFO};
    via_custom_value_command_kb(info, 32);
    CHECK(info[18] & PK_CAP4_TERMINAL);
    send(id_custom_get_value, VAL_EVENTS, 30, 0);
    keymap[0][0] = C(KC_C);
    keymap[0][1] = C(KC_X);
    keymap[0][2] = 0x1000 | C(KC_C); /* right Ctrl */
    keymap[0][3] = KC_C;
    keymap[0][4] = LCS(KC_Z);
    /* off: as always */
    button(0, true); CHECK(held == C(KC_C)); button(0, false); CHECK(held == 0);
    CHECK(terminal(10) == 10);
    button(0, true); CHECK(held == LCS(KC_C)); button(0, false); CHECK(held == 0);
    button(2, true); CHECK(held == LCS(KC_C)); button(2, false); CHECK(held == 0);
    held_back = 0;
    button(1, true); CHECK(held == 0 && held_back == 1 && held_back_key == 0); button(1, false); CHECK(held == 0);
    button(3, true); CHECK(held == KC_C); button(3, false); CHECK(held == 0);       /* a letter */
    button(4, true); CHECK(held == LCS(KC_Z)); button(4, false); CHECK(held == 0);  /* another shortcut */
    /* a repeating action tells once in a while */
    for (int i = 0; i < 20; i++) { last_tap = 0; pk_tap_action(C(KC_Z)); CHECK(last_tap == 0); }
    CHECK(held_back == 1);
    roll(600, 0, 0);
    pk_tap_action(C(KC_Z));
    CHECK(held_back == 2 && held_back_key == 1);
    /* wheels, long flicks and gestures */
    pk_tap_action(C(KC_V)); CHECK(last_tap == LCS(KC_V));
    keymap[0][PK_GESTURE_CELL_COL] = C(KC_X);
    louder = held = 0;
    action_exec(MAKE_KEYEVENT(0, PK_GESTURE_CELL_COL, true)); CHECK(held == 0);
    action_exec(MAKE_KEYEVENT(0, PK_GESTURE_CELL_COL, false));
    /* a slot: tap and hold */
    slot(0, C(KC_C), C(KC_V), 0);
    keymap[0][5] = PKC_TH_0;
    button(5, true); roll(400, 0, 0); CHECK(held == LCS(KC_V)); button(5, false); CHECK(held == 0);
    roll(600, 0, 0);
    /* what came to the front between press and release */
    CHECK(terminal(10) == 10);
    button(0, true); CHECK(terminal(0) == 0); CHECK(held == LCS(KC_C)); button(0, false); CHECK(held == 0);
    button(0, true); CHECK(terminal(10) == 10); CHECK(held == C(KC_C)); button(0, false); CHECK(held == 0);
    button(1, true); terminal(0); held = KC_A; button(1, false); CHECK(held == KC_A); held = 0;
    /* the guide is gone */
    CHECK(terminal(5) == 5);
    roll(5100, 0, 0);
    button(0, true); CHECK(held == C(KC_C)); button(0, false);
    CHECK(terminal(200) == PK_TERM_MAX_LEASE_S);
    /* a list that isn't valid protects nothing: letters, no target, too many */
    uint8_t bad[3][32] = {{id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_TERMINAL, 10, 1, 0, KC_A, 0, KC_C},
                          {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_TERMINAL, 10, 1, 1, KC_C, 0x7C, 0},
                          {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_TERMINAL, 10, 200}};
    for (int i = 0; i < 3; i++) {
        via_custom_value_command_kb(bad[i], 32);
        CHECK(bad[i][3] == 0 && pk_terminal_key(C(KC_C)) == C(KC_C));
    }
    uint8_t full[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_TERMINAL, 10, PK_TERM_SWAPS};
    for (int i = 5; i < 32; i++) full[i] = i % 2 ? 1 : KC_C + i; /* read to its end, not beyond */
    via_custom_value_command_kb(full, 32);
    CHECK(full[3] == 10);
    /* asking for it doesn't end the wait for the bootloader's hold */
    send(id_custom_save, SAVE_OP_BOOTLOADER, 0, 0);
    CHECK(terminal(0) == 0 && pk_bootguard_state() == PK_BOOT_ARMED);
    send(id_custom_save, SAVE_OP_COMMIT, 0, 0);
}
#endif

/* ---- MIDI controls (PK_OPT_MIDI) ---- */
static int caps(void) {
    uint8_t d[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_CAPS, 0xAA, 0xAA};
    d[31] = 0xAA;
    via_custom_value_command_kb(d, 32);
    for (int i = 4; i < 32; i++) CHECK(d[i] == 0);
    return d[0] == id_custom_get_value ? d[3] : -1;
}

#if !PK_OPT_MIDI
static void midi_controls(void) { /* built without it: not offered, and its keys do nothing */
    boot();
    CHECK(caps() == 0);
    uint8_t d[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, 0};
    via_custom_value_command_kb(d, 32);
    CHECK(d[0] == id_unhandled);
    last_tap = held = 0;
    pk_tap_action(PKC_MIDI_FIRST);
    CHECK(last_tap == 0 && held == 0);
    /* controls of another build stay stored */
    pk_more.midi[15][3] = 2;
    pk_more_save();
    pk_more_load();
    CHECK(pk_more.midi[15][3] == 2);
    pk_more_reset();
}
#else
MidiDevice      midi_device;
static uint8_t  sent[16][4]; /* what (0xB CC, 9 note on, 8 note off), channel, number, value */
static int      sends;
static void midi(uint8_t what, uint8_t c, uint8_t n, uint8_t v) {
    if (sends < 16) { uint8_t m[4] = {what, c, n, v}; memcpy(sent[sends], m, 4); }
    sends++;
}
void midi_send_cc(MidiDevice *d, uint8_t c, uint8_t n, uint8_t v) { midi(0xB, c, n, v); }
void midi_send_noteon(MidiDevice *d, uint8_t c, uint8_t n, uint8_t v) { midi(9, c, n, v); }
void midi_send_noteoff(MidiDevice *d, uint8_t c, uint8_t n, uint8_t v) { midi(8, c, n, v); }
/* exactly one message since the last look, and this one */
static bool midi_only(uint8_t what, uint8_t c, uint8_t n, uint8_t v) {
    uint8_t m[4] = {what, c, n, v};
    bool    ok   = sends == 1 && memcmp(sent[0], m, 4) == 0;
    sends = 0;
    return ok;
}
static bool midi_none(void) { bool ok = sends == 0; sends = 0; return ok; }
static uint8_t midi_set(uint8_t block, const uint8_t *c, uint8_t n, uint8_t extra) {
    uint8_t d[32] = {id_custom_set_value, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, block};
    memcpy(&d[4], c, n);
    if (block == PK_MIDI_TEST) d[8] = extra;
    via_custom_value_command_kb(d, 32);
    return d[0];
}
#define UP(n) (PKC_MIDI_FIRST + 2 * (n))
#define DOWN(n) (UP(n) + 1)

static void midi_controls(void) {
    boot();
    sends = 0;
    CHECK(caps() == (PK_CAP5_MIDI | PK_CAP5_BALL_KNOBS));
    pk_tap_action(UP(0)); CHECK(midi_none()); /* nothing set up yet */
    const uint8_t a[16] = {0x10, 20, 1, 1,   0x1F, 21, 3, 2,   0x12, 127, 63, 3,   0x20, 60, 100, 0};
    const uint8_t b[16] = {0x31, 30, 127, 0,   0x31, 31, 5, PK_MIDI_NO_RELEASE};
    CHECK(midi_set(0, a, 16, 0) == id_custom_set_value && midi_set(3, b, 16, 0) == id_custom_set_value);
    /* the three encodings, both ways (wheels, gestures and drag actions come this way) */
    pk_tap_action(UP(0));   CHECK(midi_only(0xB, 0, 20, 1));
    pk_tap_action(DOWN(0)); CHECK(midi_only(0xB, 0, 20, 127));
    pk_tap_action(UP(1));   CHECK(midi_only(0xB, 15, 21, 67));
    pk_tap_action(DOWN(1)); CHECK(midi_only(0xB, 15, 21, 61));
    pk_tap_action(UP(2));   CHECK(midi_only(0xB, 2, 127, 63));
    pk_tap_action(DOWN(2)); CHECK(midi_only(0xB, 2, 127, 127));
    /* a button: the note lasts as long as it is held; a note and a fixed value have no "down" */
    keymap[0][0] = UP(3); keymap[0][1] = DOWN(3); keymap[0][2] = UP(12); keymap[0][3] = UP(13);
    button(0, true); CHECK(midi_only(9, 0, 60, 100)); roll(50, 0, 0); CHECK(midi_none()); button(0, false); CHECK(midi_only(8, 0, 60, 0));
    button(1, true); button(1, false); CHECK(midi_none());
    button(2, true); CHECK(midi_only(0xB, 1, 30, 127)); button(2, false); CHECK(midi_only(0xB, 1, 30, 0));
    button(3, true); CHECK(midi_only(0xB, 1, 31, 5)); button(3, false); CHECK(midi_none());
    CHECK(held == 0);
    /* changed while it is held: the note that sounds ends */
    button(0, true); CHECK(midi_only(9, 0, 60, 100));
    uint8_t other[16]; memcpy(other, a, 16); other[13] = 61;
    midi_set(0, other, 16, 0);
    button(0, false); CHECK(midi_only(8, 0, 60, 0));
    midi_set(0, a, 16, 0);
    /* a Tap / Hold slot: the note on hold, the knob on tap */
    slot(0, UP(0), UP(3), 0);
    keymap[0][4] = PKC_TH_0;
    button(4, true); roll(400, 0, 0); CHECK(midi_only(9, 0, 60, 100)); button(4, false); CHECK(midi_only(8, 0, 60, 0));
    roll(600, 0, 0);
    button(4, true); roll(20, 0, 0); button(4, false); roll(600, 0, 0); CHECK(midi_only(0xB, 0, 20, 1));
    /* the ball as a fader: rolling up and down while the drag action is held */
    keymap[0][5] = PKC_DRAG_ACTION;
    ext_cfg.dragact_keys[0] = UP(0); ext_cfg.dragact_keys[1] = DOWN(0); ext_cfg.dragact_step = 20;
    button(5, true);
    roll(10, 0, -2); CHECK(midi_only(0xB, 0, 20, 1));
    roll(20, 0, 2); CHECK(sends == 2 && sent[0][3] == 127 && sent[1][3] == 127); sends = 0;
    button(5, false); roll(20, 0, 2); CHECK(midi_none());
    /* a knob that sends its position: from the middle, and it stops at both ends */
    uint8_t p[16] = {0x10, 7, 30, PK_MIDI_POSITION,   0x10, 8, 1, PK_MIDI_POSITION};
    midi_set(1, p, 16, 0);
    pk_tap_action(UP(4)); CHECK(midi_only(0xB, 0, 7, 94));
    pk_tap_action(UP(5)); CHECK(midi_only(0xB, 0, 8, 65)); /* each has its own */
    pk_tap_action(UP(4)); CHECK(midi_only(0xB, 0, 7, 124));
    pk_tap_action(UP(4)); CHECK(midi_only(0xB, 0, 7, 127));
    pk_tap_action(UP(4)); CHECK(midi_only(0xB, 0, 7, 127));
    pk_tap_action(DOWN(4)); CHECK(midi_only(0xB, 0, 7, 97));
    midi_set(PK_MIDI_TEST, p, 4, PK_MIDI_TEST_DOWN); CHECK(midi_only(0xB, 0, 7, 67)); /* the stored one: goes on from there */
    for (int i = 0; i < 2; i++) { pk_tap_action(DOWN(4)); } sends = 0;
    pk_tap_action(DOWN(4)); CHECK(midi_only(0xB, 0, 7, 0));
    midi_set(1, p, 16, 0);
    pk_tap_action(UP(4)); CHECK(midi_only(0xB, 0, 7, 30)); /* saved again unchanged: stays where it is */
    p[1] = 9;
    midi_set(PK_MIDI_TEST, p, 4, PK_MIDI_TEST_UP); CHECK(midi_only(0xB, 0, 9, 94)); /* not stored: one of its own */
    midi_set(PK_MIDI_TEST, p, 4, PK_MIDI_TEST_UP); CHECK(midi_only(0xB, 0, 9, 124));
    midi_set(1, p, 16, 0);
    pk_tap_action(DOWN(4)); CHECK(midi_only(0xB, 0, 9, 34)); /* another knob: from the middle again */
    /* read back, and kept after a save */
    send(id_custom_save, SAVE_OP_COMMIT, 0, 0);
    memset(pk_more.midi, 0, sizeof(pk_more.midi));
    send(id_custom_save, SAVE_OP_RELOAD, 0, 0);
    uint8_t d[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, 0};
    via_custom_value_command_kb(d, 32); CHECK(memcmp(&d[4], a, 16) == 0);
    d[3] = 5; via_custom_value_command_kb(d, 32); CHECK(d[0] == id_unhandled);
    CHECK(midi_set(5, a, 16, 0) == id_unhandled);
    /* what can't be a control is dropped, its neighbours stay */
    const uint8_t bad[][4] = {{0x00, 1, 1, 1}, {0x40, 1, 1, 1}, {0x10, 128, 1, 1}, {0x10, 1, 0, 1}, {0x10, 1, 64, 1}, {0x10, 1, 1, 0},
                              {0x10, 1, 1, 5}, {0x20, 1, 0, 0}, {0x20, 1, 128, 0}, {0x20, 1, 1, 1}, {0x30, 1, 128, 0}, {0x30, 1, 0, 0x81}, {0xFF, 255, 255, 255}};
    for (unsigned i = 0; i < sizeof(bad) / 4; i++) {
        uint8_t c[16]; memcpy(c, a, 16); memcpy(&c[4], bad[i], 4);
        midi_set(0, c, 16, 0);
        CHECK(memcmp(pk_more.midi[1], "\0\0\0\0", 4) == 0 && memcmp(pk_more.midi[2], &a[8], 4) == 0);
        pk_tap_action(UP(1)); CHECK(midi_none());
        CHECK(midi_set(PK_MIDI_TEST, bad[i], 4, PK_MIDI_TEST_UP) == id_unhandled && midi_none());
    }
    /* a test needs no stored control */
    CHECK(midi_set(PK_MIDI_TEST, &a[4], 4, PK_MIDI_TEST_DOWN) == id_custom_set_value && midi_only(0xB, 15, 21, 61));
    CHECK(midi_set(PK_MIDI_TEST, &a[12], 4, PK_MIDI_TEST_UP) == id_custom_set_value && midi_only(9, 0, 60, 100));
    CHECK(midi_set(PK_MIDI_TEST, &a[12], 4, PK_MIDI_TEST_RELEASE) == id_custom_set_value && midi_only(8, 0, 60, 0));
    CHECK(midi_set(PK_MIDI_TEST, &a[12], 4, PK_MIDI_TEST_DOWN) == id_unhandled && midi_set(PK_MIDI_TEST, a, 4, 3) == id_unhandled && midi_none());
    /* back to the defaults: no controls */
    send(id_custom_save, SAVE_OP_RESET_DEFAULTS, 0, 0);
    pk_tap_action(UP(0)); CHECK(midi_none());
}

/* ---- The ball turns one control (PK_CAP5_BALL_KNOBS) ---- */
#define KNOB(n) (PKC_BALL_KNOB_FIRST + (n))
#define SIDE(n) (PKC_BALL_SIDE_FIRST + (n))
static void press(int col, int ms) { button(col, true); roll(ms, 0, 0); button(col, false); roll(5, 0, 0); }
static bool knob_on(uint8_t n, bool side) { return pk_ball_mode() == PK_BALL_KNOB && pk_ball_knob() == n && pk_ball_sideways() == side; }
static bool pointer(void) { return pk_ball_mode() == PK_BALL_POINTER; }
static bool moves(void) { /* and the pointer does */
    fake_now++;
    report_mouse_t r = pointing_device_task_user((report_mouse_t){.x = 3, .y = 3});
    return r.x != 0 || r.y != 0;
}
static void ball_knobs(void) {
    const uint8_t c[16] = {0x10, 7, 1, 1,   0x10, 10, 1, 1,   0x20, 60, 100, 0,   0, 0, 0, 0};
    const uint16_t keys[] = {KNOB(0), SIDE(1), KNOB(2), KNOB(3), PKC_BALL_SCROLL, UP(2), PKC_DRAG_ACTION, KNOB(1)};
    boot();
    midi_set(0, c, 16, 0);
    for (int i = 0; i < 8; i++) keymap[3][i] = keys[i];
    ext_cfg.dragact_step = 20;
    layer_on(3); roll(5, 0, 0);
    sends = 0;
    /* pressed: on. Up and down turn it, sideways does nothing, the pointer stays where it is */
    press(0, 50); roll(50, 0, 0);
    CHECK(knob_on(0, false) && pk_ball_mode_idle_s() == 0);
    roll(10, 0, -2); CHECK(midi_only(0xB, 0, 7, 1));
    roll(10, 0, 2); CHECK(midi_only(0xB, 0, 7, 127));
    roll(400, 3, 0); CHECK(midi_none());
    CHECK(!moves()); roll(50, 0, 0);
    /* it doesn't end by itself */
    roll(60000, 0, 0); CHECK(knob_on(0, false));
    /* another knob: straight over, and here sideways counts: right is up */
    press(1, 50); roll(50, 0, 0); CHECK(knob_on(1, true)); sends = 0;
    roll(10, 2, 0); CHECK(midi_only(0xB, 0, 10, 1));
    roll(20, -2, 0); CHECK(sends == 2 && sent[1][2] == 10 && sent[1][3] == 127); sends = 0;
    roll(400, 0, 3); CHECK(midi_none());
    /* the same control the other way is another key */
    press(7, 50); roll(50, 0, 0); CHECK(knob_on(1, false));
    press(1, 50); roll(50, 0, 0); CHECK(knob_on(1, true)); sends = 0;
    /* a note goes on working meanwhile; a note or an empty control can't be turned */
    button(5, true); CHECK(midi_only(9, 0, 60, 100)); button(5, false); CHECK(midi_only(8, 0, 60, 0)); CHECK(knob_on(1, true));
    press(2, 50); press(3, 50); CHECK(knob_on(1, true) && midi_none());
    /* the same key again: the pointer */
    press(1, 50); CHECK(pointer() && moves()); roll(50, 0, 0);
    press(2, 50); press(3, 50); CHECK(pointer() && moves()); roll(50, 0, 0);
    /* held and rolled: until it is let go. Held without rolling, or rolled a little in a short press: stays on */
    button(0, true); roll(50, 0, 0); roll(300, 0, -1); CHECK(sends > 5); button(0, false); CHECK(pointer()); roll(50, 0, 0);
    press(0, 900); CHECK(knob_on(0, false)); press(0, 50); CHECK(pointer());
    button(0, true); roll(45, 0, 0); roll(60, 0, 1); button(0, false); CHECK(knob_on(0, false));
    /* let go after another one was pressed: that one stays */
    press(0, 50); button(0, true); roll(50, 0, 0); roll(300, 0, 1); button(1, true); button(0, false); CHECK(knob_on(1, true)); button(1, false); CHECK(knob_on(1, true));
    press(1, 50); CHECK(pointer()); sends = 0;
    /* scrolling takes part: one at a time, no time limit */
    press(4, 50); CHECK(pk_ball_mode() == PK_BALL_DRAG_SCROLL && pk_ball_stays() && pk_ball_mode_idle_s() == 0); roll(60000, 0, 0); CHECK(pk_ball_mode() == PK_BALL_DRAG_SCROLL);
    press(0, 50); CHECK(knob_on(0, false)); press(4, 50); CHECK(pk_ball_mode() == PK_BALL_DRAG_SCROLL); press(4, 50); CHECK(pointer());
    /* a held ball key takes over, and the pointer is back after it */
    press(0, 50); button(6, true); CHECK(pointer()); button(6, false); roll(50, 0, 0); CHECK(pointer() && moves()); roll(50, 0, 0);
    /* leaving the layer ends it, and so does a layer on top */
    press(0, 50); CHECK(knob_on(0, false)); layer_off(3); roll(2, 0, 0); CHECK(pointer() && moves()); roll(50, 0, 0);
    layer_on(3); press(0, 50); layer_on(4); roll(2, 0, 0); CHECK(pointer()); layer_off(4); roll(2, 0, 0); CHECK(pointer());
    /* by a gesture: pressed and let go in one moment */
    pk_tap_action(SIDE(1)); roll(50, 0, 0); CHECK(knob_on(1, true)); pk_tap_action(SIDE(1)); CHECK(pointer());
    /* the control is removed while it is turned: no dead pointer */
    press(0, 50); roll(50, 0, 0); const uint8_t none[16] = {0}; midi_set(0, none, 16, 0); sends = 0;
    roll(10, 0, 2); CHECK(midi_none() && pointer() && moves());
    /* the older modes still end at any button and after their time */
    CHECK(pk_ball_mode_set(PK_BALL_DRAG_SCROLL) && !pk_ball_stays() && !pk_ball_mode_set(PK_BALL_KNOB) && pk_ball_mode_idle_s() == PK_BALL_IDLE_DEFAULT_S);
    press(5, 50); CHECK(pointer() && midi_none());
    boot();
    midi_set(0, none, 16, 0);
}
/* ---- While the ball turns a knob, the wheels turn two others (PK_MIDI_WHEELS) ---- */
static int wheel(bool right) { /* the control it turns; -1: what the layer says */
    uint8_t m = WHEEL_MODE_VERT_SCROLL; uint16_t cw = 1, ccw = 2;
    pk_ball_wheel(right, &m, &cw, &ccw);
    if (m == WHEEL_MODE_VERT_SCROLL) return cw == 1 && ccw == 2 ? -1 : -2;
    return m == WHEEL_MODE_CUSTOM_KEYS && ccw == cw + 1 && !((cw - PKC_MIDI_FIRST) & 1) ? (cw - PKC_MIDI_FIRST) / 2 : -2;
}
static void knob_wheels(void) {
    /* knobs 0..3 and 12..15 with every bit of their own set, a note at 5 */
    const uint8_t a[16] = {0x1F, 127, 63, 4,   0x10, 10, 1, 1,   0x10, 20, 1, 1,   0x10, 21, 1, 1};
    const uint8_t b[16] = {0x10, 1, 1, 1,   0x20, 60, 100, 0};
    uint8_t w[16] = {0}, d[32] = {id_custom_get_value, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, PK_MIDI_WHEELS};
    boot();
    for (int i = 0; i < 4; i++) keymap[3][i] = KNOB(i);
    keymap[3][4] = PKC_BALL_SCROLL;
    midi_set(0, a, 16, 0); midi_set(1, b, 16, 0); midi_set(3, a, 16, 0);
    layer_on(3); roll(5, 0, 0);
    press(0, 50); CHECK(wheel(false) == -1 && wheel(true) == -1); press(0, 50); /* nothing set */
    /* every knob for both wheels; the controls themselves read and send as before */
    for (int l = 0; l < 16; l++) for (int r = 0; r < 16; r++) {
        w[0] = l << 4 | r;
        CHECK(midi_set(PK_MIDI_WHEELS, w, 16, 0) == id_custom_set_value);
        d[0] = id_custom_get_value; d[3] = PK_MIDI_WHEELS; via_custom_value_command_kb(d, 32); CHECK(memcmp(&d[4], w, 16) == 0);
        d[3] = 0; via_custom_value_command_kb(d, 32); CHECK(memcmp(&d[4], a, 16) == 0);
        press(0, 50);
        bool lk = l >= 1 && (l <= 4 || l >= 12), rk = r >= 1 && (r <= 4 || r >= 12); /* 0 is itself, 5 a note, the rest empty */
        CHECK(wheel(false) == (lk ? l : -1) && wheel(true) == (rk ? r : -1));
        press(0, 50); CHECK(pointer() && wheel(false) == -1 && wheel(true) == -1);
    }
    sends = 0; pk_tap_action(DOWN(0)); CHECK(sends == 1 && sent[0][1] == 15 && sent[0][2] == 127); sends = 0;
    /* each knob has its own: 0 with 2 and 3, 1 with 0 on the right only; scrolling has none */
    w[0] = 2 << 4 | 3; w[1] = 0 ^ 1;
    midi_set(PK_MIDI_WHEELS, w, 16, 0);
    press(0, 50); CHECK(wheel(false) == 2 && wheel(true) == 3);
    press(1, 50); CHECK(wheel(false) == -1 && wheel(true) == 0);
    press(4, 50); CHECK(wheel(false) == -1 && wheel(true) == -1); press(4, 50);
    /* turning a wheel leaves the ball's knob on; leaving the layer ends both */
    press(0, 50); pk_tap_action(UP(2)); CHECK(knob_on(0, false) && midi_only(0xB, 0, 20, 1) && wheel(false) == 2);
    layer_off(3); roll(2, 0, 0); CHECK(pointer() && wheel(false) == -1); layer_on(3);
    /* an older app writes the knob: the wheels stay. A note in its place has none, nor has the next knob there */
    uint8_t c[16]; memcpy(c, a, 16); c[1] = 9;
    midi_set(0, c, 16, 0); press(0, 50); CHECK(wheel(false) == 2 && wheel(true) == 3); press(0, 50);
    c[0] = 0x20; c[3] = 0; midi_set(0, c, 16, 0); midi_set(0, a, 16, 0);
    press(0, 50); CHECK(wheel(false) == -1 && wheel(true) == -1); press(0, 50);
    /* a removed partner: the layer's again. And it all survives a save */
    midi_set(PK_MIDI_WHEELS, w, 16, 0);
    send(id_custom_save, SAVE_OP_COMMIT, 0, 0); memset(pk_more.midi, 0, sizeof(pk_more.midi)); send(id_custom_save, SAVE_OP_RELOAD, 0, 0);
    memcpy(c, a, 16); memset(&c[8], 0, 4); midi_set(0, c, 16, 0);
    press(0, 50); CHECK(wheel(false) == -1 && wheel(true) == 3); press(0, 50);
    const uint8_t none[16] = {0}; midi_set(0, none, 16, 0); midi_set(1, none, 16, 0); midi_set(3, none, 16, 0);
    boot();
}
#endif

int main(void) {
    shortcuts_in_a_terminal();
    midi_controls();
#if PK_OPT_MIDI
    ball_knobs();
    knob_wheels();
#endif

    bootloader_needs_a_still_ball();
    reset_keeps_the_shape();
    gesture_layers_come_back();
    any_button_ends_gestures();
    vertical_speed();
    steadier_acceleration();
    buttons_tell_the_guide();
    drag_action_follows_the_ball();
    no_key_stays_down();
    slot_ends_its_own_drag_scroll();
    impossible_actions_press_nothing();
    one_slot_on_two_buttons();
    broken_stored_settings();
    what_the_app_may_send();
    printf(failed ? "%d checks failed\n" : "OK\n", failed);
    return failed ? 1 : 0;
}
