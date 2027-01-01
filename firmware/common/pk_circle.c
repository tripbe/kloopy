/* SPDX-License-Identifier: GPL-2.0-or-later
 * See pk_circle.h. */

#include "pk_circle.h"

#include <math.h>
#include <string.h>

/* The first step, and the first one the other way round, take this much: a curved roll is no circle yet. */
#define PK_CIRCLE_START_DEG 120
/* A sharper turn than this is the ball going back, not round. */
#define PK_CIRCLE_BACK_DEG 120

void pk_circle_reset(pk_circle_t *c) {
    memset(c, 0, sizeof(*c));
}

int8_t pk_circle_move(pk_circle_t *c, int16_t dx, int16_t dy, uint16_t piece, uint8_t step) {
    c->x += dx;
    c->y += dy;
    if (step == 0 || (int64_t)c->x * c->x + (int64_t)c->y * c->y < (int64_t)piece * piece) {
        return 0;
    }
    int32_t x = c->x, y = c->y;
    c->x = 0;
    c->y = 0;
    float turn = 0;
    if (c->last_x != 0 || c->last_y != 0) {
        /* y grows downwards, so a positive angle is clockwise */
        float cross = (float)c->last_x * y - (float)c->last_y * x;
        float dot   = (float)c->last_x * x + (float)c->last_y * y;
        turn        = atan2f(cross, dot) * 57.29578f;
    }
    c->last_x = x;
    c->last_y = y;
    if (fabsf(turn) > PK_CIRCLE_BACK_DEG) {
        c->turned = 0;
        c->going  = 0;
        return 0;
    }
    c->turned += turn;
    int8_t way = c->turned < 0 ? -1 : 1;
    if (way != c->going) {
        if (fabsf(c->turned) < PK_CIRCLE_START_DEG) {
            return 0;
        }
        c->going = way;
        c->turned -= (float)way * PK_CIRCLE_START_DEG;
        return way;
    }
    int8_t steps = (int8_t)(fabsf(c->turned) / step);
    c->turned -= (float)way * steps * step;
    return way * steps;
}
