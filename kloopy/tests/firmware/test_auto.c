/* Host tests for gestures without a held button (pk_gesture_auto_set in pk_gestures.c). */
#include <stdio.h>

#include "qmk_stub.h"
#include "pk_gestures.h"

uint32_t fake_now = 1000;
static int fired_count = 0, last = -1;
bool pk_gesture_fire(uint8_t d) { fired_count++; last = d; return true; }

static int failures = 0;
#define CHECK(c, m) do { if (!(c)) { failures++; printf("FAIL line %d: %s\n", __LINE__, m); } } while (0)

static report_mouse_t step(int16_t x, int16_t y) {
    report_mouse_t r = {0};
    r.x = x; r.y = y;
    fake_now++;
    return pk_gesture_task(r);
}
/* n reports, 1 ms apart; checks that the pointer stays still */
static void roll(int16_t x, int16_t y, int n) {
    for (int i = 0; i < n; i++) {
        report_mouse_t r = step(x, y);
        CHECK(r.x == 0 && r.y == 0, "pointer still");
    }
}
static void still(int ms) { for (int i = 0; i < ms; i++) step(0, 0); }
static void expect(int n, int dir, const char *what) {
    CHECK(fired_count == n, what);
    if (n) CHECK(last == dir, what);
    fired_count = 0; last = -1;
}

int main(void) {
    pk_gesture_set_threshold(40);

    /* on: several flicks, one gesture each, roll-back ignored */
    pk_gesture_auto_set(PK_GESTURE_AUTO_ON);
    still(500);
    expect(0, -1, "nothing without movement");
    roll(5, 0, 30); /* 30 ms, 150 counts */
    expect(0, -1, "waits for the end of the flick");
    still(70);
    expect(1, 0, "east after the pause");
    roll(-2, 0, 40); /* rolls back 80 counts straight away */
    still(400);
    expect(0, -1, "roll-back ignored");
    roll(0, -5, 30); still(400);
    expect(1, 6, "second flick, north");

    /* one long roll is one gesture */
    roll(4, 0, 1200);
    expect(1, 0, "long roll fires once, without a pause");
    still(400);
    expect(0, -1, "and not again when it stops");

    /* small movements are forgotten */
    for (int i = 0; i < 10; i++) { roll(5, 0, 4); still(450); }
    expect(0, -1, "nudges don't add up");

    /* a held gesture button works as always meanwhile */
    pk_gesture_start(); roll(0, 5, 200);
    expect(0, -1, "held: waits for the release");
    pk_gesture_end(); step(0, 0);
    expect(1, 2, "held: south on release");
    still(400);
    /* ... also when pressed in the middle of a stroke */
    roll(5, 0, 5);
    pk_gesture_start(); roll(0, 5, 30); pk_gesture_end(); step(0, 0);
    expect(1, 2, "the button takes over");
    still(400);

    /* off in the middle of a stroke: nothing fires, the pointer is back */
    roll(5, 0, 20);
    pk_gesture_auto_off();
    report_mouse_t r = step(7, 0);
    CHECK(r.x == 7, "pointer back after switching off");
    still(400);
    expect(0, -1, "the open stroke doesn't fire");

    /* once: one flick, then the pointer */
    pk_gesture_auto_set(PK_GESTURE_AUTO_ONCE);
    still(1000);
    roll(-5, 0, 30); still(70);
    expect(1, 4, "once: west");
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF, "once: off after the flick");
    r = step(3, 0);
    CHECK(r.x == 3, "once: pointer back");
    /* once: gives up */
    pk_gesture_auto_set(PK_GESTURE_AUTO_ONCE);
    still(2100);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF, "once: times out");
    r = step(3, 0);
    CHECK(r.x == 3, "once: pointer back after the timeout");

    /* learning: like on; practice only reports; both end after a long rest */
    pk_gesture_auto_set(PK_GESTURE_AUTO_LEARN);
    roll(5, 0, 30); still(400);
    expect(1, 0, "learning carries the gesture out");
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_LEARN, "learning goes on");
    pk_gesture_auto_set(PK_GESTURE_AUTO_PRACTICE);
    roll(5, 0, 30); still(400);
    expect(0, -1, "practice doesn't");
    still(170000);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_PRACTICE, "still practising");
    still(11000);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF, "ends after a long rest");
    r = step(3, 0);
    CHECK(r.x == 3, "pointer back after practice");

    /* changing the threshold keeps the mode */
    pk_gesture_auto_set(PK_GESTURE_AUTO_ON);
    pk_gesture_set_threshold(60);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON, "threshold change keeps the mode");
    still(20000);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON, "no idle time set: stays on");

    /* on: ends after a rest, counted from the last movement; a layer's own mode doesn't */
    pk_gesture_set_threshold(40);
    pk_gesture_set_idle(3);
    pk_gesture_auto_set(PK_GESTURE_AUTO_ON);
    still(2500);
    roll(5, 0, 30); still(2500);
    expect(1, 0, "a flick before the rest is over");
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON, "the flick starts the rest again");
    pk_gesture_start(); still(5000); pk_gesture_end(); step(0, 0);
    still(2500);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON, "a held button isn't a rest");
    still(1000);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_OFF, "off after the rest");
    r = step(3, 0);
    CHECK(r.x == 3, "pointer back after the rest");
    pk_gesture_auto_keep_on();
    still(20000);
    CHECK(pk_gesture_auto_get() == PK_GESTURE_AUTO_ON, "a gesture layer has no rest");
    pk_gesture_auto_off();
    expect(0, -1, "end");
    printf("%d failures\n", failures);
    return failures != 0;
}
