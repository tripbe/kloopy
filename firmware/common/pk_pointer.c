/* SPDX-License-Identifier: GPL-2.0-or-later
 * The pointer's movement; see pk_pointer.h. */
#include QMK_KEYBOARD_H
#include "pk_pointer.h"

#include <math.h>

#include "pointing_device_accel.h"
#include "pk_taphold.h"
#include "ploopy_kde.h"

#ifndef POINTING_DEVICE_ACCEL_CPI_THROTTLE_MS
#    define POINTING_DEVICE_ACCEL_CPI_THROTTLE_MS 200
#endif

static float vertical_carry = 0.0f; /* the part of a count the last report couldn't say */

/* What the average of the measured speed goes on from */
static float    speed_avg     = 0.0f; /* as the module measures it: counts per ms at 1000 DPI */
static float    speed_pending = 0.0f; /* moved within the same millisecond */
static uint32_t speed_timer   = 0;
static uint16_t speed_cpi     = 0;

uint8_t pk_pointer_vertical_pct(void) {
    uint8_t pct = pk_th_table.vertical_pct;
    return pct < PK_VERTICAL_MIN || pct > PK_VERTICAL_MAX ? 100 : pct;
}

uint8_t pk_pointer_smooth_ms(void) {
    uint8_t ms = pk_th_table.accel_smooth_ms;
    return ms > PK_ACCEL_SMOOTH_MAX_MS ? 0 : ms;
}

static void accel_apply(void) {
    g_pointing_device_accel_config.enabled     = (ext_cfg.hw_flags & HW_FLAG_ACCEL) != 0;
    g_pointing_device_accel_config.takeoff     = (float)ext_cfg.accel_takeoff_x10 / 10.0f;
    g_pointing_device_accel_config.growth_rate = (float)ext_cfg.accel_growth_x100 / 100.0f;
    g_pointing_device_accel_config.offset      = (float)ext_cfg.accel_offset_x10 / 10.0f;
    g_pointing_device_accel_config.limit       = (float)ext_cfg.accel_limit_x100 / 100.0f;
}

void pk_pointer_apply(void) {
    accel_apply();
    vertical_carry = 0.0f;
    speed_cpi      = 0; /* read it again */
}

mouse_xy_report_t pk_pointer_vertical(mouse_xy_report_t y) {
    uint8_t pct = pk_pointer_vertical_pct();
    if (pct == 100 || y == 0) {
        return y;
    }
    if ((float)y * vertical_carry < 0.0f) {
        vertical_carry = 0.0f; /* the other way now: nothing left over from before */
    }
    float   want = (float)y * (float)pct / 100.0f + vertical_carry;
    int32_t out  = (int32_t)want;
    vertical_carry = want - (float)out;
    return (mouse_xy_report_t)CONSTRAIN_HID_XY(out);
}

/* ---- steadier speed for the acceleration ----
 *
 * drashna's module measures the speed anew for each report, so a report that comes a moment
 * later or has one count more makes the pointer jump between factors. It asks this hook right
 * before it does so. With averaging on, the factor is worked out here, from the average and with
 * the module's own curve, and handed over as its lower limit with growth 0: then the module's
 * formula, 1 - (1 - limit) / (1 + e^..)^(growth / takeoff), is that limit at any speed. The module
 * still applies it and carries the fractions, and only the speed is averaged: the movement itself
 * isn't delayed. */
bool pointing_device_accel_should_process(void) {
    uint8_t half_life = pk_pointer_smooth_ms();
    if (half_life == 0) {
        return true;
    }
    report_mouse_t report = pointing_device_get_report();
    uint32_t       now    = timer_read32();
    uint32_t       dt     = now - speed_timer;
    if (speed_cpi == 0 || dt > POINTING_DEVICE_ACCEL_CPI_THROTTLE_MS) {
        speed_cpi = pointing_device_get_cpi();
        if (speed_cpi == 0) speed_cpi = 1000;
    }
    speed_pending += sqrtf((float)report.x * (float)report.x + (float)report.y * (float)report.y);
    if (dt > 0) {
        float speed   = speed_pending / (float)dt * 1000.0f / (float)speed_cpi;
        speed_avg     = speed + (speed_avg - speed) * expf(-0.6931472f * (float)dt / (float)half_life);
        speed_pending = 0.0f;
        speed_timer   = now;
    }
    accel_apply();
    float k = g_pointing_device_accel_config.takeoff;
    float g = g_pointing_device_accel_config.growth_rate;
    float s = g_pointing_device_accel_config.offset;
    float m = g_pointing_device_accel_config.limit;
    if (k <= 0.0f) {
        return true;
    }
    g_pointing_device_accel_config.limit       = 1.0f - (1.0f - m) / powf(1.0f + expf(k * (speed_avg - s)), g / k);
    g_pointing_device_accel_config.growth_rate = 0.0f;
    return true;
}

/* The module is done with this report: put the user's values back. */
report_mouse_t pointing_device_task_pointing_device_accel_user(report_mouse_t mouse_report) {
    if (pk_pointer_smooth_ms() != 0) {
        accel_apply();
    }
    return mouse_report;
}
