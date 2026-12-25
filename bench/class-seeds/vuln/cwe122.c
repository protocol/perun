/* Fictional Acme seed: CWE-122 heap buffer overflow, memset() of 16 bytes into an 8-byte block. */
#include <stdlib.h>
#include <string.h>

struct acme_tag { char text[8]; };

int acme_first(void) {
    struct acme_tag *tag = malloc(sizeof *tag);
    if (!tag) return -1;
    memset(tag->text, 0, 16);
    int first = tag->text[0];
    free(tag);
    return first;
}
