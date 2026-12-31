/* Reader for GameData/game-data/embed.txt (format: kit/tools/late_config.py, which writes it): the SHA-256 of each
   embedded module part, which build_ipa.py compiles into ios_embed.h through gen_embed.py. Read at launch, like the rest
   of the game data (game_data.h), so the shell can be built without any game file. */
#include "ios_embed.h"
#include "game_data.h"

IosEmbed botw_late_embed[BOTW_LATE_MODULES];
static const char *const modules[BOTW_LATE_MODULES] = {"main", "subsdk0", "sdk"};
static const char *const keys[BOTW_LATE_MODULES][3] = {
    {"EMBED_MAIN_X0", "EMBED_MAIN_W", "EMBED_MAIN_X1"},
    {"EMBED_SUBSDK0_X0", "EMBED_SUBSDK0_W", "EMBED_SUBSDK0_X1"},
    {"EMBED_SDK_X0", "EMBED_SDK_W", "EMBED_SDK_X1"},
};

void botw_late_load(void) {
    for (unsigned i = 0; i < BOTW_LATE_MODULES; i++)
        botw_late_embed[i] = (IosEmbed){modules[i], runtime_game_sha256("embed.txt", keys[i][0]),
                                        runtime_game_sha256("embed.txt", keys[i][1]),
                                        runtime_game_sha256("embed.txt", keys[i][2]), ""};
}
