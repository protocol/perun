/* Fictional Acme seed: CWE-121 fixed twin, the last element of the array is the last one written. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int acme_code(void) {
    char code[8];
    memset(code, 'A', 7);
    code[7] = '\0';
    return code[0];
}
