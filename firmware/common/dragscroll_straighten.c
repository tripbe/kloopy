/* Drag-scroll straightening.
 *
 * Copied from plodah/qmk_modules (dragscroll_straighten), GPL-2.0,
 * https://github.com/plodah/qmk_modules — see dragscroll_straighten.h for changes.
 *
 * License: plodah's terms, GPL-2.0 as shipped there (no "or later" notice; confirmation
 * of GPL-2.0-or-later pending, see THIRD_PARTY_NOTICES.md). Kloopy's own changes:
 * GPL-2.0-or-later.
 */
#include "dragscroll_straighten.h"

#include <stdlib.h>

/* int16: on the A+ / Nano 2 one report can carry more than 127 counts */
static int16_t  history_x[SCROLL_HISTORY_SIZE];
static int16_t  history_y[SCROLL_HISTORY_SIZE];
static uint16_t history_time[SCROLL_HISTORY_SIZE];
static uint8_t  history_head;
static uint8_t  history_tail;
static uint8_t  sensitivity;

bool drgstraight_cancel_x;
bool drgstraight_cancel_y;

uint8_t drgstraight_get_sensitivity(void) {
    return sensitivity;
}

void drgstraight_set_sensitivity(uint8_t value) {
    sensitivity = value > 100 ? 100 : value;
}

void drgstraight_reset(void) {
    history_tail            = history_head;
    history_x[history_tail] = 0;
    history_y[history_tail] = 0;
}

report_mouse_t pointing_device_task_dragscroll_straighten(report_mouse_t mouse_report) {
    /* Borrowed and adapted from Obosob
     *  https://github.com/obosob/qmk_firmware/blob/2b1d6e6c31ac3ddf1e023143d46acafaac1103e5/keyboards/ploopyco/madromys/keymaps/obosob/keymap.c#L84
     *
     *  Cancels the lesser scroll direction when [sensitivity %] of the prevailing
     *  direction's momentum (over the recent history window) exceeds it.
     */
    drgstraight_cancel_x = false;
    drgstraight_cancel_y = false;
    if (!sensitivity) {
        return mouse_report;
    }
    if (timer_elapsed(history_time[history_head]) > SCROLL_HISTORY_FREQ) {
        /* advance the head of the buffer; if head meets the tail, advance the tail */
        history_head = (history_head + 1) % SCROLL_HISTORY_SIZE;
        if (history_head == history_tail) {
            history_tail = (history_tail + 1) % SCROLL_HISTORY_SIZE;
        }
        history_time[history_head] = timer_read();
        history_x[history_head]    = 0;
        history_y[history_head]    = 0;
    }

    history_x[history_head] += mouse_report.x;
    history_y[history_head] += mouse_report.y;

    /* average velocity for each time step in the history window */
    float  momentum_x = 0.0f;
    float  momentum_y = 0.0f;
    int8_t i          = history_tail;
    while ((i + 1) % SCROLL_HISTORY_SIZE != (history_head + 1) % SCROLL_HISTORY_SIZE) {
        uint8_t  n  = (i + 1) % SCROLL_HISTORY_SIZE;
        uint16_t dt = abs(timer_elapsed(history_time[n]) - timer_elapsed(history_time[i]));
        if (dt == 0) dt = 1;
        momentum_x += (float)abs(history_x[n]) / (float)dt;
        momentum_y += (float)abs(history_y[n]) / (float)dt;
        i = n;
    }

    if (((float)sensitivity / 100.0f) * momentum_y > momentum_x) {
        drgstraight_cancel_x = true;
    } else if (((float)sensitivity / 100.0f) * momentum_x > momentum_y) {
        drgstraight_cancel_y = true;
    }
    return mouse_report;
}
