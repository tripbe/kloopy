/* Prints pk_layer_next() for every start and direction; test_layer_step.py compares it with the app. */
#include <stdio.h>
#include <stdlib.h>
#include "pk_layers.h"
int main(int argc, char **argv) {
    if (argc != 3) return 1;
    uint8_t first = atoi(argv[1]), count = atoi(argv[2]);
    for (uint32_t used = 0; used < (1UL << count); used++)
        for (uint8_t now = 0; now < count; now++)
            printf("%u %u %u %u\n", (unsigned)used, now, pk_layer_next(now, first, count, used, true),
                   pk_layer_next(now, first, count, used, false));
    return 0;
}
