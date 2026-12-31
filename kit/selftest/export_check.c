/* Runs MacNativeGames' own runtime/game_patches_botw.c the way `export-ios` does (TOTK_EXPORT_IOS set, GAME_BOTW190) on a
   synthetic main image and writes main's exported text and patch area, so kit/selftest/check_export.py can compare
   kit/tools/export_botw190.py with it.
   usage: export_check <image> <text_end hex> <patch_off hex> <x0 out> <x1 out> */
#include "runtime.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
void runtime_game_patches(Module *m);
_Noreturn void runtime_fail(const char *message) { fprintf(stderr, "FAIL: %s\n", message); exit(1); }
void runtime_survey_init(Module *m) { (void)m; }
int vr_labo_enabled(void) { return 0; }
int runtime_setting_word(const char *name, char *word, size_t size) { (void)name; (void)word; (void)size; return 0; }
void *runtime_hle_wrap_named(void *fn, const char *name) { (void)name; return fn; }
void *runtime_hle_wrap(void *fn) { return fn; }
uint32_t runtime_thread_current_handle(void) { return 0; }
void runtime_oe_push_message(uint32_t message) { (void)message; }
int mfxup_enabled(void) { return 0; }
void dm_gfx_set_flag(const char *name, int on) { (void)name; (void)on; }
void *runtime_symbol(const char *name) { (void)name; return NULL; }
void botw_phys_tick_trampoline(void) {}
/* what the Mac game binary's other objects (zeldaVR, world_survey.c, mouse) define; not reached in export mode */
void *g_vr_headlook;
void vr_camera_control_read(void *out) { (void)out; }
int vr_labo_active(void) { return 0; }
int runtime_mouse_enabled(void) { return 0; }
uint64_t runtime_now_ns(void) { return 0; }
void runtime_player_init(Module *m) { (void)m; }
uintptr_t runtime_player_pos_address(void) { return 0; }
int main(int argc, char **argv) {
    if (argc != 6) return 2;
    FILE *f = fopen(argv[1], "rb"); if (!f) return 2;
    fseek(f, 0, SEEK_END); size_t n = (size_t)ftell(f); fseek(f, 0, SEEK_SET);
    Module m = {0}; m.name = "main"; m.file_size = n; m.text_end = strtoull(argv[2], NULL, 16);
    m.patch_off = strtoull(argv[3], NULL, 16);
    m.size = ((n + 0x3fff) & ~(size_t)0x3fff) + 0x4000;
    void *base = NULL; if (posix_memalign(&base, 0x4000, m.size)) return 2;
    memset(base, 0, m.size); m.base = base;
    if (fread(m.base, 1, n, f) != n) return 2; fclose(f);
    setenv("TOTK_EXPORT_IOS", "1", 1);
    runtime_game_patches(&m);
    size_t x0 = (m.text_end + 0x3fff) & ~(size_t)0x3fff, p1 = (m.file_size + 0x3fff) & ~(size_t)0x3fff;
    FILE *o = fopen(argv[4], "wb"); if (!o || fwrite(m.base, 1, x0, o) != x0 || fclose(o)) return 2;
    o = fopen(argv[5], "wb"); if (!o || fwrite(m.base + m.patch_off, 1, p1 - m.patch_off, o) != p1 - m.patch_off || fclose(o)) return 2;
    return 0;
}
