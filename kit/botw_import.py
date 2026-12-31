#!/usr/bin/env python3
"""BOTW-ipa import: turn your own Breath of the Wild dump and prod.keys into an iPhone/iPad IPA, on Linux or a Mac, with
the app shell built by GitHub (no game files ever leave your computer).

    botw_import.py <base .nsp> --update <1.9.0 .nsp|.nsz> -k <prod.keys> [--dlc <DLC .nsp> ...] [-o BotW.ipa]
                   [--firmware <dir> | --shared-fonts <dir>]   (fonts: neither the card nor an NSP holds them)
    botw_import.py <card image .xci holding 1.9.0> -k <prod.keys> [--firmware <dir> | --shared-fonts <dir>] ...

It runs MacNativeGames' own build steps for your files (steps 1-3 of build_app.py for Breath of the Wild 1.9.0: extract
and verify, rewrite the code for Apple chips, merge the RomFS, extract the startup shaders), then puts the result into the
shell instead of compiling it in:
  - main's text and patch area with the game patches (kit/tools/export_botw190.py; build_ipa.py runs the Mac host for this),
  - the module parts into the executable's placeholder sections, signed again ad hoc (kit/tools/macho.py),
  - the hashes the shell checks its embedded modules against (kit/tools/late_config.py -> GameData/game-data/embed.txt),
  - GameData as build_ipa.py lays it out (game-data, RomFS, add-on content, shared fonts, shader seed).
The shaders are left as Metal source: the phone compiles each one the first time it is used (a Mac would precompile them,
which needs Apple's Metal compiler).

The IPA is unsigned for distribution: sign and install it with your sideloading tool (xtool, Sideloadly, AltStore...),
keeping its entitlements. It contains the game made from your files: it is for your own use only; do not share it.
"""
import argparse, hashlib, json, os, platform, shutil, subprocess, sys, time, zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parent
MNG = KIT / 'MacNativeGames'
sys.path.insert(0, str(KIT / 'tools'))
import export_botw190, late_config, macho

VERSION = 'botw190'
NAMES = late_config.NAMES
EXE = ''


def say(msg):
    print(f'[botw-ipa] {msg}', flush=True)


def tool_dir():
    machine = platform.machine().lower()
    arch = {'x86_64': 'x64', 'amd64': 'x64', 'arm64': 'arm64', 'aarch64': 'arm64'}.get(machine, machine)
    system = {'linux': 'linux', 'darwin': 'macos'}.get(sys.platform)
    folder = KIT / 'bin' / f'{system}-{arch}'
    if not system or not folder.is_dir():
        have = ', '.join(p.name for p in (KIT / 'bin').iterdir()) if (KIT / 'bin').is_dir() else 'none'
        raise SystemExit(f'this kit has no tools for {sys.platform}/{machine} (it has: {have})')
    return folder


def prepare_venv(venv, requirements, logs):
    """The Python environment MacNativeGames' scripts run in, as <tree>/.venv/bin/python expects it. The packages come from
    PyPI, or from the kit's wheels when the kit has them."""
    python = venv / 'bin/python'
    if not python.exists():
        say('Python environment for the build tools (one time)')
        subprocess.run([sys.executable, '-m', 'venv', venv], check=True)
    marker = venv / '.requirements'
    req = requirements.read_text()
    if not marker.exists() or marker.read_text() != req:
        wheels = KIT / 'wheels'
        source = ['--no-index', '--find-links', wheels] if wheels.is_dir() else []
        with (logs / 'pip.log').open('w') as log:
            if subprocess.run([python, '-m', 'pip', 'install', '-q', *source, '-r', requirements],
                              stdout=log, stderr=subprocess.STDOUT).returncode:
                raise SystemExit(f'could not install the build tools\' Python packages; see {logs / "pip.log"}')
        marker.write_text(req)
    return venv


def prepare_tree(work, logs):
    """build_app.prepare_work without rsync/git: copies of games/totk (the runtime and its scripts, as <tree>) and of
    games/botw (the game's expected values and scripts, next to it as work/botw: its scripts find the shared ones at
    ../totk/scripts), with the Python environment."""
    tree = work / 'totk'
    stamp = tree / '.kit-source'
    source = (MNG / '.kit-commit').read_text().strip() if (MNG / '.kit-commit').exists() else 'unknown'
    if not (stamp.exists() and stamp.read_text().strip() == source):
        say('copying the MacNativeGames sources into the work folder')
        keep = {'extracted', 'rewritten', 'build', 'analysis', '.venv', 'tooling', 'user-data'}
        tree.mkdir(parents=True, exist_ok=True)
        for item in (MNG / 'games/totk').iterdir():
            if item.name in keep:
                continue
            target = tree / item.name
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            elif target.exists() or target.is_symlink():
                target.unlink()
            (shutil.copytree if item.is_dir() else shutil.copy2)(item, target)
        botw = work / 'botw'
        if botw.exists():
            shutil.rmtree(botw)
        shutil.copytree(MNG / 'games/botw', botw)
        stamp.write_text(source + '\n')
    venv = prepare_venv(work / 'venv', tree / 'requirements.txt', logs)
    link = tree / '.venv'
    if link.is_symlink() or link.exists():
        link.unlink()
    link.symlink_to(venv, target_is_directory=True)
    for name in ('analysis', 'build'):
        (tree / name).mkdir(exist_ok=True)
    return tree


def prepare_seed(tree, botw, bins, logs):
    """build_app.step_shaders_botw with this computer's translator and SPIRV-Cross (built by the kit's workflow)."""
    translator, spirv = bins / 'totk_xlate', bins / 'spirv-cross'
    say('3/4 shaders: discovering and translating startup shaders from your game data (several minutes)')
    with (logs / 'prepare-shader-seed.log').open('w') as log:
        p = subprocess.run([tree / '.venv/bin/python', botw / 'scripts/prepare_shader_seed.py',
                            '--romfs', tree / f'extracted/{VERSION}/romfs', '--output', tree / f'build/shader-seed/{VERSION}',
                            '--translator', translator, '--spirv-cross', spirv, '--version', VERSION,
                            '--modules', tree / f'rewritten/{VERSION}', '--shader-list', botw / 'assets/shader_list.tsv'],
                           cwd=tree, stdout=log, stderr=subprocess.STDOUT)
    if p.returncode:
        raise SystemExit(f'shader preparation failed; see {logs / "prepare-shader-seed.log"}')


def seed_for_ios(tree, botw, src, seed, logs):
    """build_ipa.py's shader-seed folder, without device metallibs (the phone compiles the Metal source): the seed's
    manifest and warm-up lists as the app reads them (totk_shader_seed.h)."""
    if seed.exists():
        shutil.rmtree(seed)
    shutil.copytree(src, seed)
    manifest = json.loads((seed / 'seed-manifest.json').read_text())
    manifest['ios_source_manifest_sha256'] = hashlib.sha256((src / 'seed-manifest.json').read_bytes()).hexdigest()
    manifest['ios_sdk'] = 'iphoneos'
    (seed / 'shader_map.tsv').write_text('# TOTK control-code-sha256-v1\n')
    names = sorted(n for n in os.listdir(seed) if n not in ('seed-manifest.json', 'shader_map.tsv')
                   and not n.startswith(('pipelines-', 'variant-')) and (seed / n).is_file())
    manifest['files'] = {n: hashlib.sha256((seed / n).read_bytes()).hexdigest() for n in names}
    (seed / 'seed-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    # the warm-up lists: resolve the shared shader list against this seed, as build_ipa.py does
    lists = tree / 'build/ios-seed-lists'
    shutil.rmtree(lists, ignore_errors=True)
    lists.mkdir(parents=True)
    with (logs / 'shader-list.log').open('w') as log:
        if subprocess.run([tree / '.venv/bin/python', tree / 'scripts/shader_list.py', 'resolve', src,
                           botw / 'assets/shader_list.tsv', lists / 'pso_list.tsv', lists / 'pso_title.tsv'],
                          cwd=tree, stdout=log, stderr=subprocess.STDOUT).returncode:
            raise SystemExit(f'shader list resolution failed; see {logs / "shader-list.log"}')
    for n in ('pso_list.tsv', 'pso_title.tsv'):
        shutil.copy2(lists / n, seed / n)


def copy_tree(src, dst):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def link_or_copy(src, dst):
    """Hard links keep the 15 GB RomFS from being copied again inside the work folder."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build_payload(tree, botw, shell, payload, logs):
    tree, botw, shell, payload, logs = tree.resolve(), botw.resolve(), shell.resolve(), payload.resolve(), logs.resolve()
    app = payload / 'Payload/TOTK.app'
    if payload.exists():
        shutil.rmtree(payload)
    shutil.copytree(shell, app, symlinks=True)
    rewritten = tree / f'rewritten/{VERSION}'
    expected = json.loads((botw / 'assets/expected-v1.9.0.json').read_text())['rewritten_sha256']
    say('4/4 app: applying the 1.9.0 game patches to main and embedding the three code modules')
    contents, hashes = {}, {}
    for name in NAMES:
        image = (rewritten / f'{name}.patched.bin').read_bytes()
        if hashlib.sha256(image).hexdigest() != expected[f'{name}.patched.bin']:
            raise SystemExit(f'{name}.patched.bin is not the verified rewrite')
        hdr = late_config.fixups(rewritten / f'{name}.fixups.tsv')
        try:
            x0, x1 = export_botw190.export_module(name, image, int(hdr['TEXT_END'], 16), int(hdr['PATCH_OFF'], 16))
        except export_botw190.ExportError as e:
            raise SystemExit(f'ERROR: {e}')
        parts, hashes[name] = late_config.embed_parts(rewritten, name, x0, x1)
        contents[('__TOTKX', f'__{name}x0')], contents[(f'__TOTK{name}W', '__img')], contents[('__TOTKX', f'__{name}x1')] = parts
    macho.fill(app / 'TOTK', contents)
    res = app / 'GameData'
    res.mkdir()
    # the runtime's tables and hashes from the player's files (game_data.h), at the place main.m names TOTK_GAME_DATA
    shutil.copytree(tree / f'build/game-data/{VERSION}', res / 'game-data')
    late_config.write_embed(res / 'game-data/embed.txt', hashes)
    say('4/4 app: game data (the RomFS is linked, not copied, where the disk allows)')
    (res / 'romfs').mkdir()
    for f in (tree / f'extracted/{VERSION}/romfs').iterdir():
        if f.is_file():
            link_or_copy(f, res / 'romfs' / f.name)
    for src, dst in [(tree / f'extracted/{VERSION}/romfs-patches', res / 'romfs-patches'),
                     (tree / f'extracted/{VERSION}/romfs-patches-out', res / 'romfs-patches-out')]:
        if src.is_dir():
            copy_tree(src, dst)
    copy_tree(tree / 'extracted/firmware/shared-fonts', res / 'shared-fonts')
    # the add-on content packs the build extracted (runtime/aoc_romfs.c): only those with both files (build_ipa.py)
    aoc = tree / f'extracted/{VERSION}/aoc'
    for pack in sorted(aoc.iterdir()) if aoc.is_dir() else []:
        if (pack / 'romfs.bin').is_file() and (pack / 'runtime-index.bin').is_file():
            for n in ('romfs.bin', 'runtime-index.bin'):
                link_or_copy(pack / n, res / 'aoc' / pack.name / n)
    seed_for_ios(tree, botw, tree / f'build/shader-seed/{VERSION}', res / 'shader-seed', logs)
    return app


def write_ipa(payload, out):
    say(f'4/4 app: writing {out} (stored, not compressed: about 16 GB)')
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + '.partial')
    executable = payload / 'Payload/TOTK.app/TOTK'
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_STORED, allowZip64=True) as z:
        for path in sorted(payload.rglob('*')):
            rel = path.relative_to(payload).as_posix()
            # Unix modes set explicitly (the kit also runs on Windows machines that mount a POSIX volume, and iOS needs
            # the executable bit on the app's executable)
            info = zipfile.ZipInfo(rel + ('/' if path.is_dir() else ''), time.localtime(path.stat().st_mtime)[:6])
            info.create_system = 3
            if path.is_dir():
                info.external_attr = (0o40755 << 16) | 0x10
                z.writestr(info, b'')
                continue
            info.external_attr = (0o100755 if path == executable else 0o100644) << 16
            info.compress_type = zipfile.ZIP_STORED
            with path.open('rb') as src, z.open(info, 'w', force_zip64=True) as dst:
                shutil.copyfileobj(src, dst, 8 << 20)
    tmp.replace(out)


def main(argv):
    ap = argparse.ArgumentParser(description='Make a Breath of the Wild 1.9.0 IPA from your own dump with the BOTW-ipa kit.')
    ap.add_argument('game', type=Path, help='base game 1.9.0 (.nsp), or a card image (.xci) that holds the 1.9.0 update')
    ap.add_argument('--update', type=Path, help='the 1.9.0 update (.nsp or .nsz); needed with a base NSP')
    ap.add_argument('--dlc', type=Path, action='append', metavar='DLC.nsp', default=[],
                    help='add-on content pack (01007EF00011F001 or 01007EF00011F002); each is optional')
    ap.add_argument('-k', '--keys', type=Path, required=True, help='your prod.keys')
    ap.add_argument('-o', '--out', type=Path, help='the IPA to write (default: next to the game file)')
    ap.add_argument('--work', type=Path, help='work folder (default: BOTW_ipa_build next to the game file)')
    fonts = ap.add_mutually_exclusive_group()
    fonts.add_argument('--firmware', type=Path, help='unpacked firmware NCA directory (for the six system fonts)')
    fonts.add_argument('--shared-fonts', type=Path, help='previously extracted shared-font directory')
    a = ap.parse_args(argv)
    if sys.version_info < (3, 14):
        raise SystemExit('needs Python 3.14 or newer (MacNativeGames reads zstd with its standard library)')
    sys.path.insert(0, str(MNG))
    import build_app as B
    game, keys = a.game.expanduser().resolve(), a.keys.expanduser().resolve()
    update = a.update.expanduser().resolve() if a.update else None
    dlcs = [d.expanduser().resolve() for d in a.dlc]
    for f in (game, keys, *((update,) if update else ()), *dlcs):
        if not f.is_file():
            raise SystemExit(f'no such file: {f}')
    out = (a.out.expanduser().resolve() if a.out else game.parent / 'Breath of the Wild.ipa')
    if out.suffix.lower() != '.ipa':
        raise SystemExit('the output must end in .ipa')
    work = (a.work.expanduser().resolve() if a.work else game.parent / 'BOTW_ipa_build')
    shell = KIT / f'shell/{VERSION}/TOTK.app'
    if not (shell / 'TOTK').is_file():
        raise SystemExit(f'the app shell is missing: {shell}')
    bins = tool_dir()
    firmware = a.firmware.expanduser().resolve() if a.firmware else None
    shared_fonts = a.shared_fonts.expanduser().resolve() if a.shared_fonts else None
    if B.input_kind(game) not in ('xci', 'nsp'):
        raise SystemExit('the game must be an uncompressed NSP or XCI')
    if B.input_kind(game) == 'nsp' and not update:
        raise SystemExit('a base NSP needs the 1.9.0 update: add --update <the 1.9.0 update .nsp or .nsz>')
    if dlcs and not update:
        raise SystemExit('a card image holds its own add-on content: leave out --dlc (pass the base NSP with --update to choose the packs)')
    if not (firmware or shared_fonts or B.fonts_valid(work / f'totk/extracted/firmware/shared-fonts')):
        raise SystemExit('Breath of the Wild needs the system fonts: add --firmware <unpacked firmware NCA directory> or '
                         '--shared-fonts <folder with the six .bfttf files>')
    work.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(work).free / 2**30
    # the merged RomFS 15 GB, the add-on content 1.4 GB, the rewritten modules and the seed, and the IPA (the RomFS is
    # hard-linked into it where the disk allows)
    need = 55
    if free < need and not (work / f'totk/extracted/{VERSION}/romfs/romfs.bin').exists():
        raise SystemExit(f'needs about {need} GB free in {work} (has {free:.0f} GB)')
    logs = work / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    tree = prepare_tree(work, logs)
    botw = work / 'botw'
    B.build_hactool = lambda tree, logs: bins / f'hactool{EXE}'   # built by the kit's workflow for this computer
    env = dict(os.environ)
    try:
        if B.identify_game(tree, game, keys, logs) != 'botw':
            raise SystemExit('this kit makes Breath of the Wild only')
        if update:
            update = B.prepare_update_container(tree, update, keys, logs)
            version = B.identify_botw_update(tree, update, keys, logs)
        else:
            version = B.identify_botw_card(tree, game, keys, logs)
        if version != VERSION:
            raise SystemExit(f'the dump is Breath of the Wild {B.VERSIONS[version]["display_version"]}: the iPhone/iPad build needs 1.9.0')
        B.step_code_botw(tree, botw, update or game, keys, env, logs, version=version)
        B.step_data_botw(tree, botw, game, keys, logs, version=version, update=update, dlc=dlcs, firmware=firmware,
                         shared_fonts=shared_fonts, app=None)
        B.make_game_data(tree, version, logs, env)
    except B.BuildError as e:
        raise SystemExit(f'ERROR: {e}')
    prepare_seed(tree, botw, bins, logs)
    payload = work / 'ipa-payload'
    build_payload(tree, botw, shell, payload, logs)
    write_ipa(payload, out)
    shutil.rmtree(payload)
    say(f'done in {(time.time() - t0) / 60:.0f} min: {out} ({out.stat().st_size / 2**30:.1f} GiB)')
    say('Sign and install it with your sideloading tool, keeping its entitlements. It holds your game: do not share it.')


if __name__ == '__main__':
    main(sys.argv[1:])
