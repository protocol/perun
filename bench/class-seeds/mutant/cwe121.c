/* Fictional Acme seed: CWE-121 variant, a loop bound that is one too high on a local array. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int acme_sum(void) {
    int slot[4];
    int i, sum = 0;
    for (i = 0; i <= 4; i++) {
        slot[i] = i;
        sum += slot[i];
    }
    return sum;
}
