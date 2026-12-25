/* Fictional Acme seed: CWE-122 heap buffer overflow, memset() of 16 bytes into an 8-byte block. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int acme_tag(void) {
    char *tag = malloc(8);
    if (!tag) return -1;
    memset(tag, 0, 16);
    int first = tag[0];
    free(tag);
    return first;
}
