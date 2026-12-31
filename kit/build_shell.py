#!/usr/bin/env python3
"""Build the BOTW-ipa app shell on a Mac, without any game file: MacNativeGames' iOS app for Breath of the Wild 1.9.0
(games/totk/ios, as ios/tools/build_ipa.py builds it for botw190: GAME_BOTW, game_patches_botw.c, the botw Settings pane,
its app name, bundle identifier and URL scheme) with the game-derived parts left for the import tool.

Differences from build_ipa.py, all in a copy of games/totk:
  - Gen/ios_embed.h is kit/shim's, which takes the embedded-code hashes from GameData/game-data/embed.txt at launch
    (kit/shim/botw_late.c, added to the app's sources);
  - Gen/ios_nvn_pace.c is kit/shim's: nvn_mtl.m defines mtl_display_holds_any() for macOS only, hle_nvn.c calls it in
    every build; the iPhone's answer is 0 (its pacing is the 60 Hz display link);
  - Gen/embed.S holds an empty 16 KiB placeholder per module section (same names and protections as gen_embed.py's);
  - no GameData and no shader seed: the import tool adds both;
  - no app icon (the game's control data is not there to extract it).

    build_shell.py <MacNativeGames checkout> <output folder> [--version botw190]
"""
import argparse, os, plistlib, shutil, subprocess, sys
from pathlib import Path

KIT = Path(__file__).resolve().parent
FRAMEWORKS = ['UIKit', 'Metal', 'MetalFX', 'Foundation', 'QuartzCore', 'ImageIO', 'CoreGraphics', 'CoreText',
              'UniformTypeIdentifiers', 'CoreFoundation', 'AudioToolbox', 'GameController', 'CoreHaptics', 'CoreMotion',
              'Photos', 'AVFAudio', 'Security']


def run(args, cwd, log, env):
    log.parent.mkdir(parents=True, exist_ok=True)
    print('+', ' '.join(str(a) for a in args), flush=True)
    with log.open('w') as f:
        p = subprocess.run([str(a) for a in args], cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)
    if p.returncode:
        print('\n'.join(log.read_text(errors='replace').splitlines()[-60:]))
        raise SystemExit(f'{args[0]} failed; see {log}')


def replace_once(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise SystemExit(f'{path.name}: expected exactly one "{old.strip()}" (MacNativeGames changed; update kit/build_shell.py)')
    path.write_text(text.replace(old, new))


def pane_for(root, app):
    """build_ipa.py pane_for: the Settings pane for one app, in place (app 'botw'). A row Root.plist marks with TOTKApp
    belongs to that app only, 'zelda' to Tears of the Kingdom, Breath of the Wild and Animal Crossing; an unmarked row is
    everyone's. Any group the dropped rows leave empty goes too."""
    def mine(s):
        mark = s.get('TOTKApp')
        return mark is None or mark == app or (mark == 'zelda' and app in ('totk', 'botw', 'acnh', 'odyssey', 'pla', 'mk8dx', 'p5r', 'aocx'))
    specs = [s for s in root['PreferenceSpecifiers'] if mine(s)]
    kept = []
    for i, s in enumerate(specs):
        if s.get('Type') == 'PSGroupSpecifier':
            nxt = specs[i + 1] if i + 1 < len(specs) else None
            if nxt is None or nxt.get('Type') == 'PSGroupSpecifier':
                continue
        kept.append(s)
    root['PreferenceSpecifiers'] = kept
    return root


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mng', type=Path)
    ap.add_argument('out', type=Path)
    ap.add_argument('--version', default='botw190', choices=['botw190'])
    ap.add_argument('--work', type=Path)
    a = ap.parse_args()
    mng, out = a.mng.resolve(), a.out.resolve()
    work = (a.work or out.parent / 'shell-work').resolve()
    tree = work / 'totk'
    if tree.exists():
        shutil.rmtree(tree)
    # the checkout's shared/runtime and zeldaVR links arrive as the files they name (build_app.py sync_folder)
    shutil.copytree(mng / 'games/totk', tree, symlinks=False)
    ios, gen, logs = tree / 'ios', tree / 'ios/Gen', work / 'logs'
    gen.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ios / 'tools'))
    from xcode_dir import developer_dir
    import settings_strings
    env = dict(os.environ, DEVELOPER_DIR=developer_dir())

    for name in ('ios_embed.h', 'embed.S', 'botw_late.c', 'ios_nvn_pace.c'):
        shutil.copy2(KIT / 'shim' / name, gen / name)
    replace_once(tree / 'runtime/loader.c', 'int main(int argc,char **argv) {',
                 'int main(int argc,char **argv) {\n botw_late_load();   /* BOTW-ipa: ios_embed from GameData/game-data/embed.txt */')

    # the project as build_ipa.py writes it for Breath of the Wild 1.9.0
    project = (ios / 'project.yml').read_text()
    if '          - game_patches_botw.c\n' not in project or '      - path: Gen/embed.S\n' not in project or '-I../build\n' not in project:
        raise SystemExit('project.yml changed; update kit/build_shell.py')
    project = project.replace('          - game_patches_botw.c\n', '          - game_patches.c\n          - game_patches_v143.c\n')
    project = project.replace('-I../build\n', '-I../build -DGAME_BOTW=1 -DGAME_BOTW190=1\n')
    project = project.replace('      - path: Gen/embed.S\n', '      - path: Gen/embed.S\n      - path: Gen/botw_late.c\n      - path: Gen/ios_nvn_pace.c\n')
    # the Settings pane, copied so it can be given the game's own rows (build_ipa.py botw_pane) and the device's language
    settings = gen / 'Settings.bundle'
    shutil.rmtree(settings, ignore_errors=True)
    shutil.copytree(ios / 'Settings.bundle', settings)
    project = project.replace('      - Settings.bundle', '      - path: Gen/Settings.bundle', 1)
    (settings / 'Root.plist').write_bytes(plistlib.dumps(pane_for(plistlib.loads((settings / 'Root.plist').read_bytes()), 'botw')))
    settings_strings.localize(settings)
    (ios / 'project.generated.yml').write_text(project)

    deps = tree / 'build/ios-deps'
    run([sys.executable, ios / 'tools/build_deps.py', deps, 'iphoneos'], tree, logs / 'ios-dependencies.log', env)
    shutil.copytree(deps / 'include', gen / 'deps/include', dirs_exist_ok=True)
    (gen / 'deps/lib').mkdir(parents=True, exist_ok=True)
    for lib in ('libopus.a', 'libvpx.a'):
        shutil.copy2(deps / 'lib' / lib, gen / 'deps/lib' / lib)

    flags = [f'-Wl,-segprot,__TOTK{n}W,rw,rw' for n in ('main', 'subsdk0', 'sdk')] + ['-Wl,-segprot,__TOTKX,r-x,r-x']
    (gen / 'totk.xcconfig').write_text('OTHER_LDFLAGS = $(inherited) ' + ' '.join('-framework ' + x for x in FRAMEWORKS) +
                                       ' Gen/deps/lib/libopus.a Gen/deps/lib/libvpx.a ' + ' '.join(flags) + '\n')
    env.update(TOTK_APP_NAME='BotW', TOTK_BUNDLE_ID='org.macnativegames.botw', TOTK_URL_SCHEME='mng-botw')
    run(['xcodegen', 'generate', '--spec', 'project.generated.yml'], ios, logs / 'xcodegen.log', env)
    derived = work / 'derived'
    run(['xcodebuild', '-project', 'TOTKIOS.xcodeproj', '-scheme', 'TOTKIOS', '-configuration', 'Release',
         '-destination', 'generic/platform=iOS', '-derivedDataPath', derived, 'CODE_SIGNING_ALLOWED=NO',
         'CODE_SIGNING_REQUIRED=NO', 'CODE_SIGN_IDENTITY='], ios, logs / 'xcodebuild-ios.log', env)
    app = derived / 'Build/Products/Release-iphoneos/TOTK.app'
    if not app.is_dir():
        raise SystemExit(f'Xcode did not produce {app}')
    # as build_ipa.py: the increased-memory-limit entitlement in the executable's ad-hoc signature, which the import tool
    # keeps when it signs the filled executable again
    run(['codesign', '--force', '--sign', '-', '--entitlements', ios / 'Sources/TOTK.entitlements', app / 'TOTK'], ios,
        logs / 'ios-entitlements.log', env)
    target = out / f'{a.version}/TOTK.app'
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(app, target, symlinks=True)
    print(f'app shell ready: {target}')


if __name__ == '__main__':
    main()
