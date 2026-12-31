#!/usr/bin/env python3
"""Compare kit/tools/export_botw190.py with MacNativeGames' C patches (export_check, built on the Mac) on synthetic main
images: every original instruction the patches check is planted at its site, a few exclusive-load windows (short ones
inside 16 instructions, one longer) in the text and in the patch area, everything else random words, and the text padding
after TEXT_END is zero as in a rewritten image.  usage: check_export.py <export_check binary>"""
import os, random, struct, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import export_botw190 as ex


def planted():
    return (ex.RENDER_CHECK + ex.PHONE_RENDER_CHECK + ex.REALTIME_CHECK + ex.PAD_REPEAT_CHECK + ex.BLEND_CHECK +
            ex.KF_ANGLE_CHECK + [(ex.UW_WRITER_AT + 4 * i, w) for i, w in enumerate(ex.UW_WRITER_ORIGINAL)])


def excl_words(rn, rt, pair_ld, pair_st):
    ld = (0x887f0000 if pair_ld else 0x085f7c00) | (rn << 5) | rt
    st = (0x88200000 if pair_st else 0x08007c00) | (rn << 5) | rt
    return ld, st


def image(text_end, file_size, patch_off, seed):
    rnd = random.Random(seed)
    b = bytearray(rnd.getrandbits(8) for _ in range(file_size)) if file_size < 1 << 16 else bytearray(os.urandom(file_size))
    pad_end = (text_end + 0x3fff) & ~0x3fff
    b[text_end:pad_end] = bytes(pad_end - text_end)
    for off, word in planted():
        struct.pack_into('<I', b, off, word)
    for base, offs in ((0, (0x1000, 0x1200, 0x1400, 0x1600)), (patch_off, (0x100, 0x140, 0x180))):
        for k, off in enumerate(offs):
            ld, st = excl_words(rn=(k % 3) + 1, rt=k % 5, pair_ld=k & 1, pair_st=(k >> 1) & 1)
            struct.pack_into('<I', b, base + off, ld)
            struct.pack_into('<I', b, base + off + 4 * (20 if k == 3 else 2), st)   # k == 3: the store is out of reach
    return bytes(b)


def main():
    harness = sys.argv[1]
    cases = [(0x2600010, 0x3b00000, 0x3a80000), (0x2600a04, 0x3b04000, 0x3b00000), (0x2603400, 0x3c00123, 0x3b00000)]
    with tempfile.TemporaryDirectory() as tmp:
        for i, (text_end, size, patch_off) in enumerate(cases):
            img = image(text_end, size, patch_off, i)
            src, out0, out1 = Path(tmp, 'main.bin'), Path(tmp, 'x0.bin'), Path(tmp, 'x1.bin')
            src.write_bytes(img)
            subprocess.run([harness, src, f'{text_end:x}', f'{patch_off:x}', out0, out1], check=True,
                           env={k: v for k, v in os.environ.items() if not k.startswith('TOTK_')})
            got0, got1 = ex.export_module('main', img, text_end, patch_off)
            for name, want, got, base in (('text', out0.read_bytes(), got0, 0), ('patch area', out1.read_bytes(), got1, patch_off)):
                if got != want:
                    diff = [hex(base + k) for k in range(0, len(want), 4) if got[k:k + 4] != want[k:k + 4]][:10]
                    raise SystemExit(f'case {i}: export_botw190.py differs from the C patches in the {name} at {diff}')
            def changed(got, base):
                # the image as loader.c maps it: zero-filled past the file (the padding after the file end is not a change)
                return sum(1 for k in range(0, len(got), 4) if got[k:k + 4] != img[base + k:base + k + 4].ljust(4, b'\0'))
            print(f'case {i}: identical ({changed(got0, 0)} words patched in the text, {changed(got1, patch_off)} in the patch area)')
    print('export_botw190.py matches runtime/game_patches_botw.c')


if __name__ == '__main__':
    main()
