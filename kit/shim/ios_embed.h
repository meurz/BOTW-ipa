/* BOTW-ipa: the embedded-code hashes that gen_embed.py would compile into this header come from GameData/game-data/embed.txt
   at launch (botw_late.c), not from the game files at build time. The app shell is then built without any game file. */
#pragma once
typedef struct { const char *name, *x0, *w, *x1, *x0alt; } IosEmbed;
#define BOTW_LATE_MODULES 3
extern IosEmbed botw_late_embed[BOTW_LATE_MODULES];   /* main, subsdk0, sdk: the order of runtime-tables.bin */
#define ios_embed botw_late_embed
void botw_late_load(void);   /* idempotent; stops the start with a message when the file is missing or malformed */
