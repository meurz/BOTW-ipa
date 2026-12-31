#!/usr/bin/env python3
"""The 1.9.0 iOS export without a Mac: main's text and patch area with the game patches applied, as
`totk-native-botw190 <dir> export-ios` (runtime/loader.c export_ios_text) writes them for ios/tools/gen_embed.py.

This is a line-by-line port of what runtime/game_patches_botw.c writes into main when TOTK_EXPORT_IOS is set and no TOTK_*
option is (the iOS build's defaults: the docked and handheld render sizes, the ultrawide writer with its 16:9 start, the
real-time frame step with its pad repeat, camera blend and moving-platform veneers, and exclusive loads with acquire in the
text and the rewriter's patch area). Every original instruction is checked first, exactly as there. The phone checks the
same words again when it starts (the TARGET_OS_IPHONE branches of game_patches_botw.c), and kit/selftest/export_check.c
compares this port with the C code on the Mac.

The patches the export leaves out stay Mac only as there: the sound's frame floor, arrows' gravity, Havok deactivation,
particles' empty attempt, the native output size, the FOV, font and capture patches, pchtxt, stereo and VR.
"""
import struct

PAGE = 0x4000


class ExportError(Exception):
    pass


def page_up(x):
    return (x + 0x3fff) & ~0x3fff


def adrp(reg, pc, target):
    # the module base is page aligned, so offsets give the same page distance as addresses
    pages = (target >> 12) - (pc >> 12)
    if pages < -(1 << 20) or pages >= (1 << 20):
        raise ExportError('1.9.0 data outside ADRP range')
    imm = pages & 0x1fffff
    return 0x90000000 | ((imm & 3) << 29) | ((imm >> 2) << 5) | reg


def branch(pc, target):
    delta = target - pc
    if (delta & 3) or delta < -(1 << 27) or delta >= (1 << 27):
        raise ExportError('1.9.0 patch branch outside range')
    return 0x14000000 | ((delta >> 2) & 0x3ffffff)


class Image:
    """m->base of main as loader.c map_module maps it: the verified rewrite, zero-filled up to the private data page that
    follows it (m->size = page_up(file_size) + 0x4000; the page's offset is data_off)."""

    def __init__(self, image, text_end):
        self.text_end = text_end
        self.file_size = len(image)
        self.data_off = page_up(self.file_size)
        self.size = self.data_off + PAGE
        self.b = bytearray(image) + bytes(self.size - len(image))

    def word(self, off):
        return struct.unpack_from('<I', self.b, off)[0]

    def put(self, off, *words):
        for i, w in enumerate(words):
            struct.pack_into('<I', self.b, off + 4 * i, w & 0xffffffff)

    def zero(self, off, n):
        return not any(self.b[off:off + n])


def check(m, what, sites):
    """Every original instruction at its site, as the TARGET_OS_IPHONE=0 branches of game_patches_botw.c check them."""
    for off, original in sites:
        if m.word(off) != original:
            raise ExportError(f'1.9.0 {what}: main+{off:#x} is {m.word(off):#010x}, expected {original:#010x}')


# ---- the docked render size and the handheld one (game_patches_botw.c patch_render_1080, patch_render_phone,
# patch_phone_render). Both take their two floats from the data page after main at run time; the export only patches the
# two instructions each that load them.
RENDER_MOVZ, RENDER_MOVK = 0x12660bc, 0x12660c8
RENDER_CHECK = [(0x12660bc, 0xd2a89e08), (0x12660c0, 0x910003e2), (0x12660c4, 0x2a1f03e1),
                (0x12660c8, 0xf2e89908), (0x12660cc, 0xf9090a68)]
PHONE_RENDER = 0x1266114
PHONE_RENDER_CHECK = [(0x1266114, 0xd2a89408), (0x1266118, 0xf2e89408), (0x126611c, 0xf9090a68)]


def patch_render_1080(m):
    check(m, 'display-mode', RENDER_CHECK)
    # ios_code(): no native output size, the phone's docked scene
    m.put(RENDER_MOVZ, adrp(8, RENDER_MOVZ, m.data_off))   # adrp x8, <data page>
    m.put(RENDER_MOVK, 0xf9400908)                         # ldr x8, [x8, #16]: {screen, render width}


def patch_phone_render(m):
    check(m, 'handheld display-mode', PHONE_RENDER_CHECK)
    m.put(PHONE_RENDER, adrp(8, PHONE_RENDER, m.data_off))  # adrp x8, <data page>
    m.put(PHONE_RENDER + 4, 0xf9401508)                     # ldr x8, [x8, #0x28]: {screen, render width}


# ---- the ultrawide aspect writer (botw_aspect.h botw_aspect_install -> botw_aspect_writer): the camera update's aspect
# store takes the ratio from the data page after main (+0x20) while it is not 0.0; the export starts at 16:9.
UW_WRITER_AT = 0x10edae0
UW_WRITER_ORIGINAL = (0xbd406e80, 0x39006276, 0xbd00aa60, 0xbd407280, 0x39006276, 0xbd00ae60, 0x2d4806a0,
                      0x2d470ea2, 0x39006276, 0x1e233821, 0x1e223800, 0x1e211800, 0xbd00c260)
UW_WRITER_PATCHED = (0x39006276, 0x294da688, 0x29152668, 0x2d4806a0, 0x2d470ea2, 0x1e233821, 0x1e223800, 0x1e211800,
                     None, 0xbd402101, 0x1e202028, 0x1e201c20, 0xbd00c260)


def patch_aspect_writer(m):
    check(m, 'ultrawide camera update', [(UW_WRITER_AT + 4 * i, w) for i, w in enumerate(UW_WRITER_ORIGINAL)])
    patched = list(UW_WRITER_PATCHED)
    patched[8] = adrp(8, UW_WRITER_AT + 32, m.data_off)   # adrp x8, <data page>
    m.put(UW_WRITER_AT, *patched)


# ---- the real-time frame step (game_patches_botw.c patch_realtime, 1.9.0): the VFR ratio, the fade and UI animation
# steps and the physics substep count come from the data page after main; the pad repeat counts, the camera blend's first
# step and the moving-platforms turn angle get their veneer in the text padding after TEXT_END.
REALTIME_CHECK = [
    (0x151d484, 0x1e202020), (0x151d488, 0x3900a268), (0x151d48c, 0x54000040), (0x151d490, 0xbd003e61),
    (0x125f114, 0x97cc9001), (0x125f118, 0x1e230000), (0x125f11c, 0x1e2c1001), (0x125f120, 0xd0002208),
    (0x125f124, 0xbd42d662), (0x125f128, 0x1e210800), (0x125f12c, 0xbd417101), (0x125f130, 0x1e210801),
    (0x1280ec8, 0x97cc0894), (0x1280ecc, 0x1e230000), (0x1280ed0, 0xf0005db3), (0x1280ed4, 0x9112e273),
    (0x1280ed8, 0x1e2c1001), (0x1280edc, 0x2a1f03e0), (0x1280ee0, 0xf9400268), (0x1280ee4, 0x1e210800),
    (0x1280ee8, 0xbd0b2100),
    (0x1281064, 0x97cc6dc9), (0x1281068, 0xf94002a0), (0x128106c, 0x1e204009), (0x1281070, 0x97ccd7ce),
    (0x1281080, 0x1e204121), (0x1281084, 0x940bba19),
]
PAD_REPEAT_CHECK = [(0xeb0f78, 0xd00075e8), (0xeb0f7c, 0xaa1f03f5), (0xeb0f80, 0xf944f108),
                    (0xeb0f84, 0x52800036), (0xeb0f88, 0xbd400108)]
BLEND_CHECK = [(0xc33678, 0x2d410400), (0xc3367c, 0x1e2e1008), (0xc33680, 0xaa0003f3), (0xc33694, 0xbd401660),
               (0xc33698, 0xbd001261), (0xc336a4, 0x1e202821), (0xc33724, 0x1e201829), (0xc33730, 0x1e200921),
               (0xc33734, 0x17ffffd8)]
KF_ANGLE_CHECK = [(0x12d57f8, 0x3c9983a0), (0x12d57fc, 0x97b76bb6), (0x12d5800, 0x3cd883a6), (0x12d5804, 0x1e2008c0),
                  (0xb06d4, 0x3dc00000), (0xb06f8, 0x9453bdf6), (0x159ff10, 0xb0003ed0), (0x159ff14, 0xf9402a11),
                  (0x159ff1c, 0xd61f0220)]
BLEND_SITE, BLEND_BACK = 0xc33730, 0xc33734
KF_SITE, ATAN2F = 0x12d57fc, 0x159ff10


def patch_pad_repeat(m):
    """The 1.9.0 sead::ControllerBase::updateDerivativeParams_ counts held frames by a loaded constant; it now loads the
    VFR ratio from the data page instead."""
    check(m, 'pad repeat', PAD_REPEAT_CHECK)
    m.put(0xeb0f78, adrp(8, 0xeb0f78, m.data_off))   # adrp x8, <data page>
    m.put(0xeb0f80, 0xd503201f)                      # nop: the ldr s8, [x8] that follows reads the ratio


def patch_blend_first_step(m, stub):
    """Camera blends start with one 30 fps frame: the step fmul goes to a veneer that takes fmax(step, 1.0) before the
    ratio is applied."""
    check(m, 'camera blend', BLEND_CHECK)
    veneer = [0xbd401661,   # ldr s1, [x19, #20]
              0x1e202028,   # fcmp s1, #0.0
              0x54000041,   # b.ne +8
              0x1e284800,   # fmax s0, s0, s8
              0x1e200921,   # fmul s1, s9, s0
              branch(stub + 20, BLEND_BACK)]
    if stub + 4 * len(veneer) > ((m.text_end + 0xfff) & ~0xfff):
        raise ExportError('camera blend veneer layout')
    if not m.zero(stub, 4 * len(veneer)):
        raise ExportError('camera blend veneer padding not empty')
    m.put(stub, *veneer)
    m.put(BLEND_SITE, branch(BLEND_SITE, stub))


def patch_kf_angle(m, stub):
    """Moving platforms' turn angle goes to a veneer that returns 2 atan2(|xyz|, |w|) through the game's atan2f import
    instead of the rounded 2 acos(|w|)."""
    check(m, 'moving platforms', KF_ANGLE_CHECK)
    veneer = [0x3dc00000,   # ldr q0, [x0]
              0x6e20dc01,   # fmul v1.4s, v0.4s, v0.4s
              0x7e30d822,   # faddp s2, v1.2s
              0x5e140423,   # mov s3, v1.s[2]
              0x1e232842,   # fadd s2, s2, s3
              0x5e1c0401,   # mov s1, v0.s[3]
              0x1e20c021,   # fabs s1, s1
              0x1e21c040,   # fsqrt s0, s2
              0xa9bf7bfd,   # stp x29, x30, [sp, #-16]!
              0x910003fd,   # mov x29, sp
              0x94000000 | (((ATAN2F - (stub + 40)) >> 2) & 0x3ffffff),   # bl atan2f
              0xa8c17bfd,   # ldp x29, x30, [sp], #16
              0x1e202800,   # fadd s0, s0, s0
              0xd65f03c0]   # ret
    if stub + 4 * len(veneer) > ((m.text_end + 0xfff) & ~0xfff):
        raise ExportError('moving platforms veneer layout')
    if not m.zero(stub, 4 * len(veneer)):
        raise ExportError('moving platforms veneer padding not empty')
    m.put(stub, *veneer)
    delta = stub - KF_SITE
    if (delta & 3) or delta < -(1 << 27) or delta >= (1 << 27):
        raise ExportError('moving platforms turn angle branch outside range')
    m.put(KF_SITE, 0x94000000 | ((delta >> 2) & 0x3ffffff))   # bl veneer (getAngle's caller reads s0)


def patch_realtime(m):
    if m.data_off + 0x4000 != m.size or m.data_off & 0xfff:
        raise ExportError('real-time frame-step page layout')
    check(m, 'real-time frame step', REALTIME_CHECK)
    m.put(0x151d484, adrp(9, 0x151d484, m.data_off))   # adrp x9, <data page>
    m.put(0x151d48c, 0xbd400121)                       # ldr s1, [x9]
    m.put(0x125f118, adrp(8, 0x125f118, m.data_off))   # adrp x8, <data page>
    m.put(0x125f11c, 0xbd400100)                       # ldr s0, [x8]
    m.put(0x125f128, 0xd503201f)                       # nop: the fmul is already in the loaded value
    m.put(0x1280ecc, adrp(9, 0x1280ecc, m.data_off))   # adrp x9, <data page>
    m.put(0x1280ee4, 0xbd400120)                       # ldr s0, [x9]
    m.put(0x128106c, 0x1e2e1009)                       # fmov s9, #1.0: six physics substeps a frame at any frame rate
    patch_pad_repeat(m)
    # the veneers the export keeps (sound frame, arrow gravity, Havok pacing and the particles' empty attempt stay Mac
    # only; each has its own slot in the same padding after TEXT_END, so the offsets are the C code's)
    patch_blend_first_step(m, ((m.text_end + 15) & ~15) + 80)      # after the FOV stub (+32, 11 words)
    patch_kf_angle(m, ((m.text_end + 15) & ~15) + 0x300)           # past the VR and heap veneers (+0x80..+0x158)


# ---- exclusive loads with acquire (game_patches_botw.c excl_acquire): every plain ldxr / ldxp that opens a real exclusive
# window (a store-exclusive on the same base register within 16 instructions) gets the acquire bit, in the text and in the
# rewriter's patch area.
def excl_ld(w):
    return (w & 0x3ffffc00) == 0x085f7c00 or (w & 0xbfff8000) == 0x887f0000   # ldxr{b,h} / ldxp


def excl_st(w):
    return (w & 0x3fe07c00) == 0x08007c00 or (w & 0xbfe00000) == 0x88200000   # st{l}xr{b,h} / st{l}xp


def excl_acquire(m, base, n):
    done = 0
    words = n // 4
    for i in range(words):
        w = struct.unpack_from('<I', m.b, base + 4 * i)[0]
        if not excl_ld(w):
            continue
        rn = (w >> 5) & 31
        for j in range(i + 1, min(words, i + 17)):
            s = struct.unpack_from('<I', m.b, base + 4 * j)[0]
            if excl_st(s) and ((s >> 5) & 31) == rn:
                struct.pack_into('<I', m.b, base + 4 * i, w | 0x8000)
                done += 1
                break
    return done


def export_main(image, text_end, patch_off):
    """(x0, x1) as export_ios_text writes them for main: [0, page_up(TEXT_END)) and [PATCH_OFF, page_up(file size))."""
    if patch_off <= 0 or patch_off > len(image):
        raise ExportError('1.9.0 main: no patch area after the image')
    m = Image(image, text_end)
    patch_render_1080(m)
    patch_phone_render(m)
    patch_aspect_writer(m)
    patch_realtime(m)
    excl_acquire(m, 0, text_end)
    excl_acquire(m, patch_off, m.file_size - patch_off)
    x0 = bytes(m.b[:page_up(text_end)])
    x1 = bytes(m.b[patch_off:page_up(m.file_size)])
    return x0, x1


def export_module(name, image, text_end, patch_off):
    """(x0, x1) as export_ios_text writes them for a module the runtime patches nothing in (subsdk0, sdk)."""
    if name == 'main':
        return export_main(image, text_end, patch_off)
    x0 = bytes(image[:page_up(text_end)]).ljust(page_up(text_end), b'\0')
    x1 = bytes(image[patch_off:page_up(len(image))]).ljust(page_up(len(image)) - patch_off, b'\0')
    return x0, x1
