/* Fictional Acme seed: CWE-122 variant, strcpy() of a constant that does not fit the block. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int acme_tag(void) {
    char *tag = malloc(8);
    if (!tag) return -1;
    strcpy(tag, "acme-capital-ledger");
    int first = tag[0];
    free(tag);
    return first;
}
