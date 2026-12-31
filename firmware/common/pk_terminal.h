/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Terminal protection: while a terminal is in front on the computer, the on-screen guide names
 * shortcuts that mean harm there. The trackball then sends another one instead (Ctrl+Shift+C for
 * Ctrl+C, which would stop the running program) or nothing at all.
 *
 * Buttons, gestures, long flicks, Tap / Hold slots, wheels and drag actions; not macros. Which keys
 * these are comes from the computer (they depend on its keyboard layout and system), is kept in RAM
 * only and forgotten after the lease: if the guide ends, every key is itself again.
 *
 * VAL_TERMINAL (get, as a set would end an open bootloader confirmation, see via_command_kb):
 *   request [3] lease in seconds (0 = off, at most PK_TERM_MAX_LEASE_S)
 *           [4] number of replaced shortcuts n, at most PK_TERM_SWAPS
 *           [5..] n times: shortcut (BE), what to send instead (BE)
 *           then up to PK_TERM_BLOCKS shortcuts to hold back (BE), 0 ends the list
 *   reply   [3] lease granted (0 also when the list isn't valid: then nothing is protected)
 * Only keys with a modifier can be named, without telling left and right modifiers apart.
 * Advertised by PK_CAP4_TERMINAL in VAL_INFO byte 18.
 *
 * Build option PK_OPT_TERMINAL (off by default, also in the ready-made firmware): without it all of this
 * is left out, and keys go straight through.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifndef PK_OPT_TERMINAL
#    define PK_OPT_TERMINAL 0
#endif

#define PK_CAP4_TERMINAL 0x80 /* VAL_INFO byte 18: VAL_TERMINAL */
#define PK_TERM_MAX_LEASE_S 30
#define PK_TERM_SWAPS 4
#define PK_TERM_BLOCKS 9
#define PK_TERM_TELL_MS 500 /* PK_EVT_HELD_BACK at most this often (a drag action repeats) */

#if PK_OPT_TERMINAL
#define PK_CAP4_TERMINAL_IF_BUILT PK_CAP4_TERMINAL
void pk_terminal_request(uint8_t *data); /* the 32-byte VIA buffer, replied in place */
/* A key about to be tapped: itself, another one, or KC_NO to send nothing. */
uint16_t pk_terminal_key(uint16_t kc);
/* A key pressed or released: true if it was dealt with here. A release always matches its press,
 * whatever came to the front meanwhile. */
bool pk_terminal_process(uint16_t kc, bool pressed);
#else
#define PK_CAP4_TERMINAL_IF_BUILT 0
static inline uint16_t pk_terminal_key(uint16_t kc) { return kc; }
static inline bool pk_terminal_process(uint16_t kc, bool pressed) { (void)kc; (void)pressed; return false; }
#endif
