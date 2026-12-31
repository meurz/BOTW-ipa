#!/usr/bin/env python3
"""Write a synthetic embed.txt with kit/tools/late_config.py and read it back with kit/shim/botw_late.c (built with
MacNativeGames' runtime/game_data.c).  usage: embed_roundtrip.py <MacNativeGames checkout>"""
import hashlib, os, subprocess, sys, tempfile
from pathlib import Path
KIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KIT / 'tools'))
import late_config

STUB = Path(__file__).resolve().with_name('stub')   # TargetConditionals.h for the shared headers on Linux


def main():
    runtime = Path(sys.argv[1]) / 'games/totk/runtime'
    hashes = {n: tuple(hashlib.sha256(f'{n}-{part}'.encode()).hexdigest() for part in ('x0', 'w', 'x1')) for n in late_config.NAMES}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        game_data = tmp / 'game-data'; game_data.mkdir()
        number = late_config.write_embed(game_data / 'embed.txt', hashes)
        exe = tmp / 'embed_dump'
        includes = ['-I', KIT / 'shim', '-I', runtime]
        if sys.platform != 'darwin':
            includes[2:2] = ['-I', STUB]
        subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', *includes, KIT / 'shim/botw_late.c',
                        runtime / 'game_data.c', Path(__file__).with_name('embed_dump.c'), '-o', exe, '-lpthread'], check=True)
        out = subprocess.run([exe], env=dict(os.environ, TOTK_GAME_DATA=str(game_data)), capture_output=True, text=True,
                             check=True).stdout.splitlines()
        want = [f'{n} {hashes[n][0]} {hashes[n][1]} {hashes[n][2]} ' for n in late_config.NAMES]
        if out != want:
            raise SystemExit(f'embed.txt read back differently:\n  wrote {want}\n  read  {out}')
        print(f'embed.txt round trip: {number} values, {len(out)} modules identical')


if __name__ == '__main__':
    main()
