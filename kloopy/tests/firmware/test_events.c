/* Host tests for pk_gestures.c and pk_events.c (gesture recognition and the events for the
 * on-screen guide). Prints every event report as hex, one per line ("EVT <hex>"), so
 * test_firmware_guard.py can check that the app's parser reads them. */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "pk_events.h"
#include "pk_gestures.h"

uint32_t fake_now = 1000;
static int     failures, sent_count, fired = -1;
static bool    fire_result = true;
static uint8_t last_report[32];

void raw_hid_send(uint8_t *data, uint8_t length) {
    memcpy(last_report, data, length);
    sent_count++;
    printf("EVT ");
    for (int i = 0; i < length; i++) printf("%02x", data[i]);
    printf("\n");
}
uint8_t pk_gesture_flags(void) { return 0x03; }
static uint8_t layer = 2;
uint8_t pk_gesture_layer(void) { return layer; }
static uint16_t long_limit = 0;
static uint8_t  long_dirs = 0, ball = 0;
uint16_t pk_long_limit(void) { return long_limit; }
uint8_t pk_long_directions(void) { return long_dirs; }
uint8_t pk_ball_mode(void) { return ball; }
uint8_t pk_ball_mode_idle_s(void) { return 10; }
static uint8_t knob = 0;
static bool    sideways = false;
uint8_t pk_ball_knob(void) { return knob; }
bool pk_ball_sideways(void) { return sideways; }
bool pk_ball_stays(void) { return ball == 6; }
static bool fired_long;
bool pk_gesture_fire(uint8_t direction, bool is_long) { fired = direction; fired_long = is_long; return fire_result; }

#define CHECK(cond, msg) do { if (!(cond)) { printf("FAIL %s (line %d)\n", msg, __LINE__); failures++; } } while (0)

static report_mouse_t motion(int16_t x, int16_t y) {
    report_mouse_t r = {0};
    r.x = x; r.y = y; r.v = 1;
    fake_now++;
    return pk_gesture_task(r);
}
static void lease(uint8_t secs) {
    uint8_t data[32] = {0x08, 0x50, 0x72, secs};
    pk_events_request(data);
}
/* one gesture: press, `n` reports of (dx, dy) 1 ms apart, release, next pointing task */
static void gesture(int16_t dx, int16_t dy, int n) {
    fired = -1;
    pk_gesture_start();
    for (int i = 0; i < n; i++) {
        report_mouse_t r = motion(dx, dy);
        CHECK(r.x == 0 && r.y == 0 && r.v == 0, "movement swallowed during a gesture");
    }
    pk_gesture_end();
    motion(0, 0);
}

int main(void) {
    pk_gesture_set_threshold(40);

    /* directions: 0 = E, clockwise on screen (y grows downwards), as the QMK module */
    CHECK(pk_gesture_direction(100, 0) == 0, "E");
    CHECK(pk_gesture_direction(70, 70) == 1, "SE");
    CHECK(pk_gesture_direction(0, 100) == 2, "S");
    CHECK(pk_gesture_direction(-70, 70) == 3, "SW");
    CHECK(pk_gesture_direction(-100, 0) == 4, "W");
    CHECK(pk_gesture_direction(-70, -70) == 5, "NW");
    CHECK(pk_gesture_direction(0, -100) == 6, "N");
    CHECK(pk_gesture_direction(70, -70) == 7, "NE");
    CHECK(pk_gesture_direction(20, 20) == PK_GESTURE_NONE, "below threshold");

    /* no lease: gestures work, nothing is sent */
    gesture(10, 0, 10);
    CHECK(fired == 0, "gesture fires without a lease");
    CHECK(sent_count == 0, "no events without a lease");

    /* outside a gesture the movement passes through untouched */
    report_mouse_t r = motion(5, -3);
    CHECK(r.x == 5 && r.y == -3 && r.v == 1, "movement passes outside a gesture");

    /* a short press doesn't fire */
    gesture(1, 1, 5);
    CHECK(fired == -1, "below the threshold nothing fires");

    /* lease requests: granted, clamped, version */
    uint8_t data[32] = {0x08, 0x50, 0x72, 99};
    pk_events_request(data);
    CHECK(data[3] == PK_EVT_MAX_LEASE_S && data[4] == PK_EVT_VERSION, "lease clamped, version");
    lease(10);
    CHECK(pk_events_active(), "lease active");

    printf("GESTURE east\n");
    int before = sent_count;
    gesture(10, 0, 10); /* 100 counts east, crosses 40 on the 4th report */
    CHECK(fired == 0, "east fired");
    CHECK(sent_count - before >= 3, "start, a move and end sent");
    CHECK(last_report[0] == PK_EVT_MARKER && last_report[2] == PK_EVT_GESTURE_END, "ends with END");
    CHECK(last_report[4] == 0 && last_report[5] == 1, "END carries E and sent");

    printf("GESTURE north-west filtered\n");
    fire_result = false;
    gesture(-10, -10, 8);
    CHECK(fired == 5, "NW recognised");
    CHECK(last_report[4] == 5 && last_report[5] == 0, "END: NW, nothing sent");
    fire_result = true;

    printf("GESTURE too short\n");
    gesture(1, 0, 3);
    CHECK(last_report[2] == PK_EVT_GESTURE_END && last_report[4] == PK_GESTURE_NONE, "END none");

    /* throttling: 100 reports in a straight line send far fewer moves */
    before = sent_count;
    gesture(1, 0, 100);
    CHECK(sent_count - before < 10, "move events throttled");

    /* cancel (threshold change) during a gesture ends it for the guide */
    pk_gesture_start();
    motion(3, 0);
    pk_gesture_set_threshold(40);
    CHECK(last_report[2] == PK_EVT_GESTURE_END && last_report[4] == PK_GESTURE_NONE, "cancel sends END");
    CHECK(!pk_gesture_is_started(), "cancelled");

    /* lease runs out: silence again */
    fake_now += 11000;
    before = sent_count;
    gesture(10, 0, 10);
    CHECK(fired == 0 && sent_count == before, "no events after the lease");

    /* stop with 0 */
    lease(10);
    lease(0);
    CHECK(!pk_events_active(), "lease 0 stops");

    /* the total is capped: after rolling far east, a short way north turns the gesture
     * north (uncapped, (1000, -200) would still fire east); a plain flick is unchanged */
    fired = -1;
    pk_gesture_start();
    for (int i = 0; i < 50; i++) motion(20, 0);
    for (int i = 0; i < 10; i++) motion(0, -20);
    pk_gesture_end();
    motion(0, 0);
    CHECK(fired == 6, "capped total: the latest movement decides (N)");
    gesture(10, 0, 10);
    CHECK(fired == 0, "a straight flick still fires E");
    /* the guide sees the capped total too (MOVE carries it), so its line matches */
    lease(10);
    pk_gesture_start();
    for (int i = 0; i < 100; i++) {
        fake_now += 40; /* past the MOVE throttle */
        motion(13, 7);
    }
    CHECK(last_report[2] == PK_EVT_GESTURE_MOVE, "a move event was sent");
    {
        int16_t mx = (int16_t)((last_report[4] << 8) | last_report[5]);
        int16_t my = (int16_t)((last_report[6] << 8) | last_report[7]);
        float   len = sqrtf((float)mx * mx + (float)my * my);
        CHECK(len <= 2.0f * pk_gesture_get_threshold() + 1.0f, "the total stays within the cap");
        CHECK(len >= 2.0f * pk_gesture_get_threshold() - 2.0f, "and keeps its size at the cap");
    }
    pk_gesture_cancel();
    lease(0);

    /* the active layer: told on a change only, with whether a wheel did it */
    printf("GESTURE layer\n");
    lease(10);
    before = sent_count;
    pk_events_layer_task();
    CHECK(sent_count == before, "the layer it starts on is no news");
    layer = 5;
    pk_events_wheel();
    lease(10); /* a renewal in between doesn't swallow the change */
    pk_events_layer_task();
    pk_events_layer_task();
    CHECK(sent_count == before + 1 && last_report[2] == PK_EVT_LAYER && last_report[4] == 5 && last_report[5] == 1,
          "by the wheel, once");
    pk_events_wheel(); /* a wheel action that changes no layer */
    pk_events_layer_task();
    layer = 2;
    pk_events_layer_task();
    CHECK(sent_count == before + 2 && last_report[4] == 2 && last_report[5] == 0, "by a button");
    lease(0);
    layer = 6;
    pk_events_layer_task();
    CHECK(sent_count == before + 2, "nobody asked: no layer sent");
    lease(10);
    pk_events_layer_task();
    CHECK(sent_count == before + 2, "nor told later");
    lease(0);
    layer = 2;

    /* the mode without a held button: told on a change, on a layer change, and after a request */
    printf("GESTURE auto\n");
    lease(10);
    pk_events_housekeeping();
    CHECK(last_report[2] == PK_EVT_GESTURE_AUTO && last_report[4] == PK_GESTURE_AUTO_OFF, "told after a request");
    before = sent_count;
    pk_events_housekeeping();
    layer = 3;
    pk_events_housekeeping();
    CHECK(sent_count == before, "nothing new to tell while off");
    pk_gesture_auto_set(PK_GESTURE_AUTO_ON);
    pk_events_housekeeping();
    pk_events_housekeeping();
    CHECK(sent_count == before + 1 && last_report[4] == PK_GESTURE_AUTO_ON && last_report[7] == 3, "on, once");
    layer = 4;
    pk_events_housekeeping();
    CHECK(sent_count == before + 2 && last_report[7] == 4, "the layer changed while on");
    lease(10);
    pk_events_housekeeping();
    CHECK(sent_count == before + 3 && last_report[4] == PK_GESTURE_AUTO_ON, "a guide that starts later knows");
    pk_gesture_auto_off();
    pk_events_housekeeping();
    CHECK(sent_count == before + 4 && last_report[4] == PK_GESTURE_AUTO_OFF, "off");
    lease(0);
    pk_gesture_auto_set(PK_GESTURE_AUTO_ON);
    pk_events_housekeeping();
    CHECK(sent_count == before + 4, "nobody asked: nothing sent");
    pk_gesture_auto_off();

    /* long flicks */
    printf("GESTURE long\n");
    lease(10);
    long_limit = 150; long_dirs = 0x01; /* east only */
    gesture(10, 0, 9);
    CHECK(fired == 0 && !fired_long, "90 counts: short");
    gesture(10, 0, 16);
    CHECK(fired == 0 && fired_long, "160 counts: long");
    CHECK(last_report[2] == PK_EVT_GESTURE_END && last_report[6] == 1, "the end says long");
    gesture(0, 10, 16);
    CHECK(fired == 2 && !fired_long, "south has no long action");
    CHECK(last_report[6] == 0, "and is not called long");
    /* too far, and back again before letting go: short */
    pk_gesture_start();
    for (int i = 0; i < 40; i++) motion(10, 0);
    for (int i = 0; i < 9; i++) motion(-10, 0); /* capped at 190: 100 left */
    pk_gesture_end();
    motion(0, 0);
    CHECK(fired == 0 && !fired_long, "rolled back: short");
    /* a limit at or below the flick distance leaves room for a short one */
    long_limit = 40;
    gesture(9, 0, 5);
    CHECK(fired == 0 && !fired_long, "45 counts stay short");
    gesture(10, 0, 5);
    CHECK(fired_long, "50 are long");
    long_limit = 0;
    gesture(10, 0, 30);
    CHECK(!fired_long, "switched off");
    printf("GESTURE mode\n");
    pk_events_housekeeping();
    ball = 1;
    pk_events_housekeeping();
    pk_events_housekeeping(); /* told once */
    lease(10);
    pk_events_housekeeping(); /* and again after a request */
    ball = 6;
    knob = 15;
    pk_events_housekeeping();
    pk_events_housekeeping(); /* told once */
    sideways = true;
    pk_events_housekeeping(); /* the other direction is news */
    knob = 2;
    pk_events_housekeeping(); /* and another knob */
    knob = sideways = 0;
    ball = 0;
    pk_events_housekeeping();
    if (failures) {
        printf("%d failure(s)\n", failures);
        return 1;
    }
    printf("ok\n");
    return 0;
}
