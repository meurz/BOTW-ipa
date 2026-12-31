/* BOTW-ipa: nvn_mtl.m defines mtl_display_holds_any() only for macOS (#if !TARGET_OS_OSX goes to front_display_link_hz),
   while hle_nvn.c's mfx_own_clock() calls it in every build. The iPhone / iPad app is paced by the display link (60 Hz,
   runtime/frontend_ios.m front_display_link_hz), so the answer there is 0, as on a Mac without a 120 Hz window. */
#include <TargetConditionals.h>
#if TARGET_OS_IPHONE
int mtl_display_holds_any(void) { return 0; }
#endif
