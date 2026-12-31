/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

/* Build-time options written by the configurator's "Build & Flash" dialog
 * (git-ignored; absent = the defaults below). */
#if __has_include("build_opts.h")
#    include "build_opts.h"
#endif

#ifndef PK_OPT_LAYER_COUNT
#    define PK_OPT_LAYER_COUNT 8
#endif
#undef DYNAMIC_KEYMAP_LAYER_COUNT /* QMK's generated info_config.h may set a default */
#define DYNAMIC_KEYMAP_LAYER_COUNT PK_OPT_LAYER_COUNT

/* Wear-leveled RP2040 EEPROM datablock for VIA Custom Channel 0x50:
 * 0..191 pk_config_t, 192..287 tap/hold slots (pk_taphold.h). Never shrink or reorder. */
#define EECONFIG_USER_DATA_SIZE 288
/* QMK's default version is the size: without this, every size change would drop all settings.
 * It must stay 288 for good. */
#define EECONFIG_USER_DATA_VERSION 288

/* Live Matrix Test in the configurator (six mouse buttons, nothing sensitive to expose) */
#ifndef PK_OPT_MATRIX_TEST
#    define PK_OPT_MATRIX_TEST 1
#endif
#if PK_OPT_MATRIX_TEST
#    define VIA_INSECURE
#endif

/* firmware/common/ploopy_kde capabilities: PMW3360 sensor, six buttons, no wheels;
 * the board's optional LEDs stay off (RGBLIGHT not enabled, as in stock firmware) */
#define PK_DEVICE_TYPE PK_DEVICE_CLASSIC
#define PK_DPI_MIN 100
#define PK_DPI_MAX 12000

/* Hi-res wheel reports (1/120 notch), as on the A+ (stock Adept firmware has none): smooth
 * drag scroll on KDE, and the
 * shared drag-scroll divisors (tuned for hi-res units) mean the same on both devices. */
#ifndef PK_OPT_HIRES_SCROLL
#    define PK_OPT_HIRES_SCROLL 1
#endif
#if PK_OPT_HIRES_SCROLL
#    define POINTING_DEVICE_HIRES_SCROLL_ENABLE
#    ifdef PK_OPT_HIRES_MULTIPLIER
#        define POINTING_DEVICE_HIRES_SCROLL_MULTIPLIER PK_OPT_HIRES_MULTIPLIER
#    else
#        define POINTING_DEVICE_HIRES_SCROLL_MULTIPLIER 120
#    endif
#    define POINTING_DEVICE_HIRES_SCROLL_EXPONENT 0
#endif
#define WHEEL_EXTENDED_REPORT
