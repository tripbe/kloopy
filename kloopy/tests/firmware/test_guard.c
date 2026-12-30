/* Host tests for pk_bootguard.c and pk_taphold.c (security review finding 1). */
#include <stdio.h>

#include "pk_bootguard.h"
#include "pk_taphold.h"

uint32_t fake_now = 1000;
static bool     matrix[MATRIX_COLS];
static int      resets, failures;
static uint16_t last_unreg, last_tap;
static int      moved_to = -1, own_keys;

bool matrix_is_on(uint8_t row, uint8_t col) { (void)row; return matrix[col]; }
void reset_keyboard(void) { resets++; }
void register_code16(uint16_t kc) { (void)kc; }
void tap_code16(uint16_t kc) { last_tap = kc; }
void unregister_code16(uint16_t kc) { last_unreg = kc; }
void layer_on(uint8_t l) { (void)l; }
void layer_off(uint8_t l) { (void)l; }
void layer_invert(uint8_t l) { (void)l; }
void layer_move(uint8_t l) { moved_to = l; }
uint8_t layer_switch_get_layer(keypos_t k) { return 0; }
void dynamic_keymap_macro_send(uint8_t id) { (void)id; }
void eeconfig_read_user_datablock(void *d, uint8_t o, uint8_t s) { (void)o; memset(d, 0, s); }
void eeconfig_update_user_datablock(const void *d, uint8_t o, uint8_t s) { (void)d; (void)o; (void)s; }
void pk_trigger_blink(uint8_t n) { (void)n; }

/* as in ploopy_kde.c: the guard first, then the slots */
bool process_record_user(uint16_t keycode, keyrecord_t *record) {
    if (!pk_bootguard_process(keycode, record)) return false;
    if (!pk_taphold_process(keycode, record)) return false;
    if (record->event.pressed && record->event.key.col >= MATRIX_COLS) own_keys++;
    return true;
}

static void key(uint8_t col, uint16_t kc, bool down) {
    matrix[col] = down;
    keyrecord_t r = {.event = {.key = {0, col}, .pressed = down, .time = (uint16_t)fake_now}};
    process_record_user(kc, &r);
}
static void run(uint32_t ms) { /* housekeeping every 1 ms */
    for (uint32_t i = 0; i < ms; i++) { fake_now++; pk_bootguard_housekeeping(); pk_taphold_housekeeping(); }
}
static void set_slot(uint8_t i, uint16_t tap, uint16_t hold, uint8_t term, uint8_t flags) {
    uint8_t d[32] = {0};
    d[3] = i; d[4] = tap >> 8; d[5] = tap; d[6] = hold >> 8; d[7] = hold;
    d[12] = term; d[13] = flags;
    pk_taphold_set(d);
}
#define CHECK(cond, msg) do { if (!(cond)) { printf("FAIL: %s\n", msg); failures++; } else printf("ok: %s\n", msg); } while (0)
static void reset_all(void) {
    memset(matrix, 0, sizeof(matrix));
    run(PK_BOOT_WINDOW_MS + PK_BOOT_HOLD_MS + 10); /* let any window end */
    pk_bootguard_cancel();
    for (uint8_t i = 0; i < PK_TH_SLOTS; i++) set_slot(i, 0, 0, 0, 0);
    resets = 0;
}

int main(void) {
    pk_taphold_reset();

    /* (a) a slot's synthetic hold action is not a button press for the guard */
    reset_all();
    set_slot(0, MS_BTN2, PKC_DRAG_SCROLL, 1, 0); /* 10 ms term requested */
    key(1, PKC_TH_0, true);                       /* user's click starts before the request */
    pk_bootguard_request();
    run(80);                                      /* slot turns the click into a hold */
    CHECK(pk_bootguard_state() == PK_BOOT_ARMED, "synthetic slot event doesn't start the hold");
    key(1, PKC_TH_0, false);
    run(PK_BOOT_WINDOW_MS + 100);
    CHECK(resets == 0 && pk_bootguard_state() == PK_BOOT_TIMED_OUT, "no reboot, window times out");

    /* tapping term can't be set below 50 ms */
    uint8_t g[32] = {0};
    g[3] = 0;
    pk_taphold_get(g);
    CHECK(g[12] == PK_TH_MIN_TERM_DIV10, "slot term clamped to 50 ms");

    /* (b) missed release: the button isn't physically down any more */
    reset_all();
    pk_bootguard_request();
    key(2, MS_BTN2, true);
    CHECK(pk_bootguard_state() == PK_BOOT_HOLDING, "physical press starts the hold");
    matrix[2] = false; /* release never reaches process_record (e.g. keymap changed) */
    run(PK_BOOT_HOLD_MS + 500);
    CHECK(resets == 0, "no reboot without a button really held");
    run(PK_BOOT_WINDOW_MS);
    CHECK(pk_bootguard_state() == PK_BOOT_TIMED_OUT, "then the window times out");

    /* (c) movement cancels the hold; it needs a fresh press */
    reset_all();
    pk_bootguard_request();
    key(3, MS_BTN2, true);
    run(500);
    pk_bootguard_motion(40, 0);
    CHECK(pk_bootguard_state() == PK_BOOT_ARMED, "moving the ball cancels the hold");
    run(PK_BOOT_HOLD_MS + 100);
    CHECK(resets == 0, "still held but moved: no reboot");
    key(3, MS_BTN2, false);

    /* (d) overall deadline also while holding */
    reset_all();
    pk_bootguard_request();
    run(PK_BOOT_WINDOW_MS - 500);
    key(4, MS_BTN2, true);
    run(1000);
    pk_bootguard_motion(40, 0); /* back to armed */
    key(5, MS_BTN2, true);      /* second button: a fresh hold */
    run(PK_BOOT_HOLD_MS + 100);
    CHECK(resets == 0 && pk_bootguard_state() == PK_BOOT_TIMED_OUT, "hold can't outlast window + hold time");
    key(4, MS_BTN2, false);
    key(5, MS_BTN2, false);

    /* (e) changing the keymap/slots during the window ends it */
    reset_all();
    pk_bootguard_request();
    key(1, MS_BTN2, true);
    pk_bootguard_cancel();
    CHECK(pk_bootguard_state() == PK_BOOT_TIMED_OUT, "config change cancels the window");
    run(PK_BOOT_HOLD_MS + 100);
    CHECK(resets == 0, "no reboot after cancel");
    key(1, MS_BTN2, false);

    /* (f) bootloader keycodes from the keymap do nothing */
    reset_all();
    keyrecord_t r = {.event = {.key = {0, 1}, .pressed = true}};
    CHECK(!pk_bootguard_process(QK_BOOTLOADER, &r) && !pk_bootguard_process(QK_REBOOT, &r) &&
          !pk_bootguard_process(QK_CLEAR_EEPROM, &r), "QK_BOOT & co. swallowed");

    /* (h) what a wheel or a gesture sends: any action, and never a button press for the guard */
    reset_all();
    pk_tap_action(KC_LCTL);
    CHECK(last_tap == KC_LCTL, "a key is tapped as before");
    pk_tap_action(QK_TO | 3);
    CHECK(moved_to == 3, "a layer key works");
    pk_bootguard_request();
    own_keys = 0;
    pk_tap_action(PKC_LAST);
    CHECK(own_keys == 1, "Kloopy's own keys work, from outside the matrix");
    CHECK(pk_bootguard_state() == PK_BOOT_ARMED, "and don't count as holding a button");
    run(PK_BOOT_HOLD_MS + 100);
    CHECK(resets == 0, "so they never reboot");

    /* (g) the real confirmation still works */
    reset_all();
    pk_bootguard_request();
    run(300);
    key(6, MS_BTN2, true);
    run(PK_BOOT_HOLD_MS + 100);
    CHECK(resets == 0 && pk_bootguard_state() == PK_BOOT_CONFIRMED, "2 s still hold confirms");
    run(3000);
    CHECK(resets == 0, "no reboot while the button is still held");
    pk_bootguard_motion(40, 0);
    key(6, MS_BTN2, false);
    run(50);
    key(7, MS_BTN2, true); /* a bounce, or another button right away */
    run(500);
    CHECK(resets == 0, "nor while another one is down");
    key(7, MS_BTN2, false);
    run(PK_BOOT_HOLD_MS);
    CHECK(resets >= 1, "let go: reboots"); /* the real reset_keyboard() never returns */

    /* (i) confirmed, then never let go, or something changed meanwhile: no reboot */
    pk_bootguard_cancel();
    resets = 0;
    pk_bootguard_request();
    key(6, MS_BTN2, true);
    run(PK_BOOT_HOLD_MS + 100 + PK_BOOT_RELEASE_WAIT_MS);
    CHECK(resets == 0 && pk_bootguard_state() == PK_BOOT_TIMED_OUT, "a stuck button gives up");
    key(6, MS_BTN2, false);
    run(500);
    CHECK(resets == 0, "and stays so when it comes loose");
    pk_bootguard_cancel();
    resets = 0;
    pk_bootguard_request();
    key(6, MS_BTN2, true);
    run(PK_BOOT_HOLD_MS + 100);
    pk_bootguard_cancel();
    key(6, MS_BTN2, false);
    run(500);
    CHECK(resets == 0 && pk_bootguard_state() == PK_BOOT_TIMED_OUT, "a change after the hold cancels too");

    /* adjacent bug: changing a slot in movement mode releases its held key */
    reset_all();
    set_slot(0, MS_BTN2, KC_LCTL, 0, PK_TH_FLAG_MOVEMENT);
    key(1, PKC_TH_0, true);
    last_unreg = 0;
    set_slot(0, 0, 0, 0, 0);
    CHECK(last_unreg == KC_LCTL, "slot change releases the movement-mode hold");

    printf("%d failure(s)\n", failures);
    return failures ? 1 : 0;
}
