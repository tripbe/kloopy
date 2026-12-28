/* Host test for a build with PK_OPT_GESTURE_EVENTS 0: gestures still fire, nothing is sent,
 * and the capability bit is clear. */
#include <stdio.h>
#include <string.h>

#include "pk_events.h"
#include "pk_gestures.h"

uint32_t fake_now = 1000;
static int sent_count, fired = -1;

void raw_hid_send(uint8_t *data, uint8_t length) { (void)data; (void)length; sent_count++; }
uint8_t pk_gesture_flags(void) { return 0x03; }
uint8_t pk_gesture_layer(void) { return 2; }
uint16_t pk_long_limit(void) { return 0; }
uint8_t pk_long_directions(void) { return 0; }
uint8_t pk_ball_mode(void) { return 0; }
bool pk_gesture_fire(uint8_t direction, bool is_long) { (void)is_long; fired = direction; return true; }

int main(void) {
    pk_gesture_set_threshold(40);
    pk_gesture_start();
    for (int i = 0; i < 10; i++) {
        report_mouse_t r = {0};
        r.y = -10;
        fake_now++;
        pk_gesture_task(r);
    }
    pk_gesture_end();
    report_mouse_t idle = {0};
    pk_gesture_task(idle);
    if (fired != 6 || sent_count != 0 || PK_CAP2_EVENTS_IF_BUILT != 0 || pk_events_active()) {
        printf("FAIL fired=%d sent=%d\n", fired, sent_count);
        return 1;
    }
    printf("ok\n");
    return 0;
}
