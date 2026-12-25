/* Fictional Acme seed: CWE-120 copy without a size check, text from the caller into a stack buffer. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    char name[16];
    if (argc < 2) return 1;
    strcpy(name, argv[1]);
    puts(name);
    return 0;
}
