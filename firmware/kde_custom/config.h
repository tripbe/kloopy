/* SPDX-License-Identifier: GPL-2.0-or-later */
#pragma once

#define DYNAMIC_KEYMAP_LAYER_COUNT 8

/* 192-byte wear-leveled RP2040 EEPROM datablock for VIA Custom Channel 0x50 */
#define EECONFIG_USER_DATA_SIZE 192

/* Let VIA report the live switch matrix (used by the configurator's Live Matrix Test).
 * Trade-off: any host app can read which buttons are held. This device has only
 * 8 mouse buttons, so there is nothing keylogger-sensitive to expose. */
#define VIA_INSECURE

/* firmware/common/ploopy_kde capabilities */
#define PK_DEVICE_TYPE PK_DEVICE_APLUS
#define PK_HAS_WHEELS
#define PK_DPI_MIN 100
#define PK_DPI_MAX 12000
