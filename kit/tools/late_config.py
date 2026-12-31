#!/usr/bin/env python3
"""GameData/game-data/embed.txt (read by kit/shim/botw_late.c) and the embedded module parts (ios/tools/gen_embed.py's split).

What build_ipa.py compiles into the app as ios_embed.h is the SHA-256 of each module's three parts: its exported text (x0),
the rewritten image's data between text and the rewriter's patch area (w), and its exported patch area (x1). The shell
holds an empty placeholder per part (kit/shim/embed.S) and takes the hashes from embed.txt at launch.

embed.txt: one "KEY VALUE" line per part (README of game_data.h), VALUE the 64 lowercase hex digits.
"""
import hashlib
from pathlib import Path

PG = 0x4000
NAMES = ('main', 'subsdk0', 'sdk')   # the loader's order: main, subsdk0, sdk


def up(n):
    return (n + PG - 1) & ~(PG - 1)


def fixups(path):
    return dict(line[2:].split() for line in Path(path).read_text().splitlines())


def embed_parts(rewritten, name, x0, x1):
    """gen_embed.py for one module: the bytes of its sections x0 (__TOTKX), w (__TOTK<name>W) and x1 (__TOTKX), and
    their SHA-256. `x0` and `x1` are the exported text and patch area (export_botw190); the data part is the rewritten
    image's own bytes between them (relocations never reach x0 or x1)."""
    rewritten = Path(rewritten)
    data = (rewritten / f'{name}.patched.bin').read_bytes()
    hdr = fixups(rewritten / f'{name}.fixups.tsv')
    text_end, patch, key = int(hdr['TEXT_END'], 16), int(hdr['PATCH_OFF'], 16), int(hdr['KEY_PAGE_OFF'], 16)
    x0_end, x1_end = up(text_end), up(len(data))
    if patch < 0:
        raise ValueError(f'{name}: a leading patch area is not an iPhone / iPad module layout')
    if patch % PG or x0_end > key or key + PG > patch:
        raise ValueError(f'{name}: invalid patch layout')
    if len(x0) != x0_end:
        raise ValueError(f'{name}: exported text must be exactly {x0_end:#x} bytes, got {len(x0):#x}')
    if len(x1) != x1_end - patch:
        raise ValueError(f'{name}: exported patch area must be exactly {x1_end - patch:#x} bytes, got {len(x1):#x}')
    w = data[x0_end:patch]
    if len(w) != patch - x0_end:
        raise ValueError(f'{name}: the rewritten image is shorter than its fixups name')
    parts = [bytes(x0), w, bytes(x1)]
    return parts, [hashlib.sha256(p).hexdigest() for p in parts]


def write_embed(out, hashes):
    """embed.txt from {name: (x0, w, x1)} (the SHA-256 strings embed_parts returns), in the loader's module order."""
    lines = ['# BOTW-ipa: the embedded module parts, read by botw_late.c instead of gen_embed.py\'s ios_embed.h']
    for name in NAMES:
        for part, value in zip(('X0', 'W', 'X1'), hashes[name]):
            if len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
                raise ValueError(f'{name}: not a SHA-256: {value!r}')
            lines.append(f'EMBED_{name.upper()}_{part} {value}')
    Path(out).write_text('\n'.join(lines) + '\n')
    return len(lines) - 1
