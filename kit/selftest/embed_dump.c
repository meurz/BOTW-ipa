/* Prints what kit/shim/botw_late.c reads from embed.txt, for embed_roundtrip.py. TOTK_GAME_DATA points at the folder. */
#include "ios_embed.h"
#include <stdio.h>
#include <stdlib.h>

_Noreturn void runtime_fail(const char *message) { fprintf(stderr, "FAIL: %s\n", message); exit(1); }

int main(void) {
    botw_late_load();
    for (unsigned i = 0; i < BOTW_LATE_MODULES; i++)
        printf("%s %s %s %s %s\n", botw_late_embed[i].name, botw_late_embed[i].x0, botw_late_embed[i].w, botw_late_embed[i].x1,
               botw_late_embed[i].x0alt);
    return 0;
}
