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

/* Let VIA report the live switch matrix (used by the configurator's Live Matrix Test).
 * Trade-off: any host app can read which buttons are held. This device has only
 * 8 mouse buttons, so there is nothing keylogger-sensitive to expose. */
#ifndef PK_OPT_MATRIX_TEST
#    define PK_OPT_MATRIX_TEST 1
#endif
#if PK_OPT_MATRIX_TEST
#    define VIA_INSECURE
#endif

/* Hi-res wheel reports are enabled by keyboards/ploopyco/aplus/config.h */
#ifndef PK_OPT_HIRES_SCROLL
#    define PK_OPT_HIRES_SCROLL 1
#endif
#if !PK_OPT_HIRES_SCROLL
#    undef POINTING_DEVICE_HIRES_SCROLL_ENABLE
#elif defined(PK_OPT_HIRES_MULTIPLIER)
#    undef POINTING_DEVICE_HIRES_SCROLL_MULTIPLIER
#    define POINTING_DEVICE_HIRES_SCROLL_MULTIPLIER PK_OPT_HIRES_MULTIPLIER
#endif

/* firmware/common/ploopy_kde capabilities */
#define PK_DEVICE_TYPE PK_DEVICE_APLUS
#define PK_HAS_WHEELS
#define PK_DPI_MIN 100
#define PK_DPI_MAX 12000
