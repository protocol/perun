/* Fictional Acme seed: CWE-120 fixed twin, the length is checked and the copy is bounded. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    char name[16];
    if (argc < 2 || strlen(argv[1]) >= sizeof name) return 1;
    snprintf(name, sizeof name, "%s", argv[1]);
    puts(name);
    return 0;
}
