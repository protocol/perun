/* Fictional Acme seed: CWE-121 stack buffer overflow, one element written past an 8-byte local array. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int acme_code(void) {
    char code[8];
    memset(code, 'A', 7);
    code[8] = '\0';
    return code[0];
}
