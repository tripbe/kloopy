/* SPDX-License-Identifier: GPL-2.0-or-later
 *
 * MIDI controls (build option PK_OPT_MIDI, needs PK_OPT_MORE_SETTINGS): the trackball is a MIDI device
 * besides mouse and keyboard. Up to 16 controls are set up once (pk_more_t) and then assigned like any key,
 * to buttons, wheels, gestures, long flicks, Tap / Hold slots and drag actions. It only sends.
 *
 * A control is 4 bytes:
 *   [0] type (PK_MIDI_*) in the high half, channel 0..15 in the low half; 0 = empty
 *   [1] number 0..127 (controller or note)
 *   [2] knob: amount per step 1..63     note: strength 1..127     fixed: value when pressed 0..127
 *   [3] knob: encoding PK_MIDI_REL_* or PK_MIDI_POSITION  note: 0                   fixed: value when released, or PK_MIDI_NO_RELEASE
 * Control n has two keys, PKC_MIDI_FIRST + 2n ("up") and + 2n + 1 ("down", knobs only).
 *
 * While the ball turns a knob (PKC_BALL_KNOB_*), the two wheels can turn two others (PK_CAP5_KNOB_WHEELS). Stored in
 * the bits a knob leaves unused, so that the settings keep their size: [3] bits 4..7 the left wheel's; the right one's
 * from bit 3 down in [3] bit 3, [2] bits 7 and 6, [1] bit 7. Each is the control's number XOR the knob's own, so 0 (what
 * older firmware left) is the knob itself and means: the wheel does what the layer says.
 *
 * VAL_MIDI (custom channel), data[3] = 0..3: four controls from number 4 * data[3] on, in [4..19].
 *   Without those bits: an older app knows nothing of them, and a knob it writes keeps its wheels.
 * data[3] = PK_MIDI_WHEELS: [4..19] a byte for each control, left << 4 | right, both XOR the control's own number.
 * Set only, data[3] = PK_MIDI_TEST: send the control in [4..7], which needs not be stored;
 *   [8] = PK_MIDI_TEST_UP, _DOWN or _RELEASE.
 * Advertised by PK_CAP5_MIDI in VAL_CAPS byte 3.
 */
#pragma once

#include <stdbool.h>
#include <stdint.h>

#ifndef PK_OPT_MIDI
#    define PK_OPT_MIDI 0
#endif

#define PK_MIDI_CONTROLS 16
#define PK_MIDI_SIZE 4 /* bytes of one control */

#define PK_MIDI_KNOB 1
#define PK_MIDI_NOTE 2
#define PK_MIDI_FIXED 3

/* How a step is written, by the names REAPER uses */
#define PK_MIDI_REL_TWOS 1   /* Relative 1: two's complement, 1 up and 127 down */
#define PK_MIDI_REL_OFFSET 2 /* Relative 2: around 64, 65 up and 63 down */
#define PK_MIDI_REL_SIGN 3   /* Relative 3: bit 6 is the sign, 1 up and 65 down */
#define PK_MIDI_POSITION 4   /* no step but where the knob stands, 0..127: the trackball counts, from 64 on after a start */
#define PK_MIDI_MAX_STEP 63
#define PK_MIDI_NO_RELEASE 0x80

#define PK_MIDI_WHEELS 4
#define PK_MIDI_TEST 0xFE
#define PK_MIDI_TEST_UP 0
#define PK_MIDI_TEST_DOWN 1
#define PK_MIDI_TEST_RELEASE 2

#define PK_CAP5_MIDI 0x01 /* VAL_CAPS byte 3: VAL_MIDI and PKC_MIDI_FIRST.. */
#define PK_CAP5_BALL_KNOBS 0x02 /* VAL_CAPS byte 3: PKC_BALL_KNOB_*, PKC_BALL_SCROLL, PKC_BALL_SIDE_*, PK_EVT_BALL_MODE bytes 6-8 */

#define PK_CAP5_KNOB_WHEELS 0x04 /* VAL_CAPS byte 3: PK_MIDI_WHEELS has an effect (devices with PK_HAS_WHEELS) */

#if PK_OPT_MIDI
#    ifdef PK_HAS_WHEELS
#        define PK_CAP5_MIDI_IF_BUILT (PK_CAP5_MIDI | PK_CAP5_BALL_KNOBS | PK_CAP5_KNOB_WHEELS)
#    else
#        define PK_CAP5_MIDI_IF_BUILT (PK_CAP5_MIDI | PK_CAP5_BALL_KNOBS)
#    endif
/* A key pressed or released: true if it is one of the 32. A release belongs to what its press sent, even if
 * the control was changed meanwhile. */
bool pk_midi_process(uint16_t kc, bool pressed);
bool pk_midi_get(uint8_t *data);       /* the 32-byte VIA buffer; false: no such controls */
bool pk_midi_set(const uint8_t *data);
bool pk_midi_is_knob(uint8_t n);
bool pk_midi_turn(uint8_t n, bool down); /* one step by the ball; false: no knob (any more) */
uint8_t pk_midi_wheel(uint8_t n, bool right); /* the control this wheel turns while the ball turns n; n itself: none */
void pk_midi_clean(void);              /* what can't be a control becomes empty */
#else
#    define PK_CAP5_MIDI_IF_BUILT 0
static inline bool pk_midi_process(uint16_t kc, bool pressed) { (void)kc; (void)pressed; return false; }
static inline bool pk_midi_is_knob(uint8_t n) { (void)n; return false; }
static inline uint8_t pk_midi_wheel(uint8_t n, bool right) { (void)right; return n; }
static inline bool pk_midi_turn(uint8_t n, bool down) { (void)n; (void)down; return false; }
#endif
