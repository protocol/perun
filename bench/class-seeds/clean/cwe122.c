/* Fictional Acme seed: CWE-122 fixed twin, the block has the size that is written. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int acme_tag(void) {
    char *tag = malloc(16);
    if (!tag) return -1;
    memset(tag, 0, 16);
    int first = tag[0];
    free(tag);
    return first;
}
