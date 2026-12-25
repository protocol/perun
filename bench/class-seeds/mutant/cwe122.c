/* Fictional Acme seed: CWE-122 variant, strcpy() of a constant that does not fit the block. */
#include <stdlib.h>
#include <string.h>

struct acme_tag { char text[8]; };

int acme_first(void) {
    struct acme_tag *tag = malloc(sizeof *tag);
    if (!tag) return -1;
    strcpy(tag->text, "acme-capital-ledger");
    int first = tag->text[0];
    free(tag);
    return first;
}
