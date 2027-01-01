/* Paths made on the computer for pk_circle.c; compiled and run by test_firmware_circle.py. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "pk_circle.h"

#define PIECE 24
#define STEP 45

static int         failed = 0;
static pk_circle_t c;
static float       rest_x, rest_y; /* what rounding left over, as in the sensor */
static int         up, down;

static void begin(void) {
    pk_circle_reset(&c);
    rest_x = rest_y = 0;
    up = down = 0;
}

static void roll(float dx, float dy) {
    rest_x += dx;
    rest_y += dy;
    int16_t ix = (int16_t)lrintf(rest_x), iy = (int16_t)lrintf(rest_y);
    rest_x -= ix;
    rest_y -= iy;
    int8_t n = pk_circle_move(&c, ix, iy, PIECE, STEP);
    if (n > 0) up += n;
    if (n < 0) down -= n;
}

/* turns > 0: clockwise on screen; reports: movements per turn */
static void circle(float rx, float ry, float turns, int reports, float noise) {
    int   n = (int)(fabsf(turns) * reports);
    float way = turns < 0 ? -1 : 1, last_x = rx, last_y = 0;
    for (int i = 1; i <= n; i++) {
        float a = way * i * 6.2831853f / reports, x = rx * cosf(a), y = ry * sinf(a);
        float nx = noise * (rand() % 3 - 1), ny = noise * (rand() % 3 - 1);
        roll(x - last_x + nx, y - last_y + ny);
        last_x = x;
        last_y = y;
    }
}

static void check(const char *what, int ok) {
    if (!ok) {
        printf("%s: %d up, %d down\n", what, up, down);
        failed++;
    }
}

int main(void) {
    srand(1);
    static const float radius[] = {25, 40, 80, 200, 600};
    static const int   speed[]  = {12, 60, 300, 1000}; /* fast and slow */
    for (int r = 0; r < 5; r++) {
        for (int s = 0; s < 4; s++) {
            char what[60];
            snprintf(what, sizeof(what), "radius %.0f, %d reports a turn", radius[r], speed[s]);
            begin();
            circle(radius[r], radius[r], 5, speed[s], 0);
            check(what, down == 0 && up >= 36 && up <= 40); /* 8 a turn, less the start */
            begin();
            circle(radius[r], radius[r], -5, speed[s], 0);
            check(what, up == 0 && down >= 36 && down <= 40);
        }
    }
    begin();
    circle(100, 50, 5, 200, 0);
    check("oval", down == 0 && up >= 35 && up <= 40);
    begin();
    circle(80, 80, 5, 200, 1);
    check("uneven circle", down == 0 && up >= 35 && up <= 41);

    begin();
    circle(80, 80, 3, 200, 0);
    int before = up;
    circle(80, 80, -3, 200, 0);
    check("turning back", up <= before + 1 && down >= 19 && down <= 24);

    for (int a = 0; a < 360; a += 15) {
        char what[40];
        snprintf(what, sizeof(what), "straight at %d", a);
        begin();
        for (int i = 0; i < 2000; i++) {
            roll(3 * cosf(a / 57.3f) + (rand() % 3 - 1), 3 * sinf(a / 57.3f) + (rand() % 3 - 1));
        }
        check(what, up + down == 0);
        begin();
        for (int i = 0; i < 2000; i++) { /* to and fro */
            float way = i / 40 % 2 ? -4 : 4;
            roll(way * cosf(a / 57.3f) + (rand() % 3 - 1), way * sinf(a / 57.3f) + (rand() % 3 - 1));
        }
        check(what, up + down <= 2);
    }
    begin();
    for (int i = 0; i < 200; i++) roll(3, 0);
    for (int i = 0; i < 200; i++) roll(0, 3);
    check("one corner", up + down == 0);
    begin();
    for (int i = 0; i < 400; i++) roll(3, i / 50 % 2 ? 2 : -2);
    check("zigzag", up + down == 0);
    begin();
    for (int i = 0; i < 1000; i++) roll(rand() % 3 - 1, rand() % 3 - 1);
    check("a resting ball", up + down <= 1);

    begin();
    pk_circle_move(&c, -16, -16, PIECE, STEP); /* on top of what is left over */
    check("the largest movement", pk_circle_move(&c, -32767, -32767, PIECE, STEP) == 0);
    check("no step size", pk_circle_move(&c, 100, 100, PIECE, 0) == 0);
    printf(failed ? "%d checks failed\n" : "OK\n", failed);
    return failed ? 1 : 0;
}
