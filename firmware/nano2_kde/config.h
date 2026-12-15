/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#define DYNAMIC_KEYMAP_LAYER_COUNT 8

/* 192-byte wear-leveled RP2040 EEPROM datablock for VIA Custom Channel 0x50 */
#define EECONFIG_USER_DATA_SIZE 192

/* Live Matrix Test in the configurator (single button, nothing sensitive to expose) */
#define VIA_INSECURE

/* firmware/common/ploopy_kde capabilities: PAW3222 sensor, one button, no wheels/LEDs */
#define PK_DEVICE_TYPE PK_DEVICE_NANO2
#define PK_DPI_MIN 480
#define PK_DPI_MAX 4020

/* Hi-res wheel reports (1/120 notch), as on the A+: smooth drag scroll on KDE, and the
 * shared drag-scroll divisors (tuned for hi-res units) mean the same on both devices. */
#define POINTING_DEVICE_HIRES_SCROLL_ENABLE
#define POINTING_DEVICE_HIRES_SCROLL_MULTIPLIER 120
#define POINTING_DEVICE_HIRES_SCROLL_EXPONENT 0
#define WHEEL_EXTENDED_REPORT
