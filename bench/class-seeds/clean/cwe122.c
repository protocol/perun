/* Fictional Acme seed: CWE-122 fixed twin, writes no more than the block holds. */
#include <stdlib.h>
#include <string.h>

struct acme_tag { char text[8]; };

int acme_first(void) {
    struct acme_tag *tag = malloc(sizeof *tag);
    if (!tag) return -1;
    memset(tag->text, 0, sizeof tag->text);
    int first = tag->text[0];
    free(tag);
    return first;
}
