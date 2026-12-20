/* Drag-scroll straightening.
 *
 * Copied from plodah/qmk_modules (dragscroll_straighten), GPL-2.0,
 * https://github.com/plodah/qmk_modules — itself adapted from Obosob's Madromys keymap.
 * Changes: globals declared extern here and defined in the .c (avoids duplicate
 * definitions with -fno-common); used as plain source, not as a community module.
 *
 * License: plodah's terms, GPL-2.0 as shipped there (no "or later" notice; confirmation
 * of GPL-2.0-or-later pending, see THIRD_PARTY_NOTICES.md). Kloopy's own changes:
 * GPL-2.0-or-later.
 */
#pragma once

#include QMK_KEYBOARD_H

#if !defined(SCROLL_HISTORY_SIZE)
#    if defined(QMK_MCU_RP2040)
#        define SCROLL_HISTORY_SIZE 25
#    else
#        define SCROLL_HISTORY_SIZE 10
#    endif
#endif
#if !defined(SCROLL_HISTORY_FREQ)
#    if defined(QMK_MCU_RP2040)
#        define SCROLL_HISTORY_FREQ 10
#    else
#        define SCROLL_HISTORY_FREQ 25
#    endif
#endif

/* Set by pointing_device_task_dragscroll_straighten(): the lesser axis should be dropped */
extern bool drgstraight_cancel_x;
extern bool drgstraight_cancel_y;

void           drgstraight_reset(void);
uint8_t        drgstraight_get_sensitivity(void);
void           drgstraight_set_sensitivity(uint8_t value); /* 0 = off, 100 = fully one-dimensional */
report_mouse_t pointing_device_task_dragscroll_straighten(report_mouse_t mouse_report);
