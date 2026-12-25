/* Fictional Acme seed: CWE-120 variant, text from the caller into a heap block of fixed size. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    if (argc < 2) return 1;
    char *name = malloc(16);
    if (!name) return 1;
    strcpy(name, argv[1]);
    puts(name);
    free(name);
    return 0;
}
