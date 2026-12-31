#!/usr/bin/env python3
"""Build the import tool's helper programs for this computer (Linux or macOS arm64), from MacNativeGames' pinned sources:

  hactool      the update merge (build_app.build_hactool's pinned commit and patches; on Linux the bounded base-file
               view uses glibc's fopencookie instead of BSD funopen)
  spirv-cross  SPIRV-Cross at build_app.SPIRV_CROSS with its Release flags
  totk_xlate   the shader translator (games/totk/tools/totk_xlate, NativeAOT), with SPIRV-Cross compiled into it as
               publish_native.sh does (the patches of games/totk/prebuilt/macos-arm64/totk_xlate.patches, and
               spirv_cross_inproc.cpp) - on macOS arm64 the repository's prebuilt

    build_tools.py <MacNativeGames checkout> <output folder> [--dotnet dotnet]
"""
import argparse, concurrent.futures, os, platform, shutil, subprocess, sys
from pathlib import Path

LINUX_SEEK = [
    ('static int mng_base_read(void *cookie, char *buffer, int count) {',
     'static ssize_t mng_base_read(void *cookie, char *buffer, size_t count) {'),
    ('    if (left < count) count = (int)left;', '    if (left < (off_t)count) count = (size_t)left;'),
    ('static fpos_t mng_base_seek(void *cookie, fpos_t offset, int whence) {',
     'static int mng_base_seek(void *cookie, off64_t *where, int whence) {\n    off64_t offset = *where;'),
    ('return (fpos_t)-1;', 'return -1;'),
    ('    return (fpos_t)(range->position = base + offset);', '    *where = range->position = base + offset;\n    return 0;'),
    ('    FILE *view = funopen(range, mng_base_read, NULL, mng_base_seek, mng_base_close);',
     '    FILE *view = fopencookie(range, "rb", (cookie_io_functions_t){ .read = mng_base_read, .write = NULL, '
     '.seek = mng_base_seek, .close = mng_base_close });'),
    ('#define _DARWIN_C_SOURCE 1\n', '#define _GNU_SOURCE 1\n#define _DARWIN_C_SOURCE 1\n'),
]

# the SPIRV-Cross objects of the static library the translator links: the same sources as its program, and its main.cpp
# inside spirv_cross_inproc.cpp (publish_native.sh)
SPIRV_CROSS_LIB_FLAGS = ('-O3', '-DNDEBUG', '-std=c++11', '-Wno-deprecated-declarations', '-fPIC')


def sh(args, cwd=None, env=None):
    print('+', ' '.join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], cwd=cwd, check=True, env=env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mng', type=Path)
    ap.add_argument('out', type=Path)
    ap.add_argument('--dotnet', default='dotnet')
    a = ap.parse_args()
    mng, out = a.mng.resolve(), a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(mng))
    import build_app as B
    work = out.parent / 'tools-work'
    tree = work / 'totk'
    (tree).mkdir(parents=True, exist_ok=True)
    logs = work / 'logs'
    logs.mkdir(exist_ok=True)
    linux = sys.platform.startswith('linux')

    # hactool: build_app's own fetch and patches; the Linux file view is swapped in just before make
    real_run = B.run
    def run(cmd, log, cwd=None, env=None, quiet=True):
        if linux and cmd and cmd[0] == 'make':
            main_c = Path(cwd) / 'main.c'
            text = main_c.read_text()
            if 'fopencookie(' not in text:
                for old, new in LINUX_SEEK:
                    if text.count(old) != 1:
                        raise SystemExit(f'hactool main.c: expected one "{old}" (MacNativeGames changed its hactool patch)')
                    text = text.replace(old, new)
                main_c.write_text(text)
        try:
            return real_run(cmd, log, cwd=cwd, env=env, quiet=quiet)
        except B.BuildError:
            print(Path(log).read_text(errors='replace')[-4000:])
            raise
    B.run = run
    built = B.build_hactool(tree, logs)
    shutil.copy2(built, out / 'hactool')

    # SPIRV-Cross with build_app's pinned commit and Release flags
    src = work / 'src/SPIRV-Cross'
    B.git_fetch(*B.SPIRV_CROSS, src, logs / 'fetch-spirv-cross.log')
    flags = [f for f in B.SPIRV_CROSS_FLAGS if f not in ('-arch', 'arm64')]
    objs = work / 'spirv-obj'
    objs.mkdir(exist_ok=True)
    cxx = 'clang++' if shutil.which('clang++') else 'c++'
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        list(pool.map(lambda n: sh([cxx, *flags, '-c', src / n, '-o', objs / (n + '.o')]), B.SPIRV_CROSS_SOURCES))
    sh([cxx, *[objs / (n + '.o') for n in B.SPIRV_CROSS_SOURCES], '-o', out / 'spirv-cross'])

    # the shader translator
    prebuilt = mng / 'games/totk/prebuilt/macos-arm64/totk_xlate'
    if sys.platform == 'darwin' and platform.machine() == 'arm64':
        if B.sha256(prebuilt) != (prebuilt.parent / 'totk_xlate.sha256').read_text().strip():
            raise SystemExit('the prebuilt translator does not match its .sha256')
        shutil.copy2(prebuilt, out / 'totk_xlate')
    else:
        rid = {('linux', 'x86_64'): 'linux-x64', ('linux', 'aarch64'): 'linux-arm64'}[
            ('linux' if linux else sys.platform, platform.machine())]
        here = mng / 'games/totk/tools/totk_xlate'
        # the translator is built with the patches its prebuilt folder's recipe names, in that order
        recipe = mng / 'games/totk/prebuilt/macos-arm64/totk_xlate.patches'
        patches = [line.strip() for line in recipe.read_text().splitlines() if line.strip() and not line.startswith('#')]
        x = work / 'xlate'
        if x.exists():
            shutil.rmtree(x)
        shutil.copytree(mng / 'vendor/ryujinx', x / 'ryujinx-src')
        for d in (x / 'ryujinx-src/src').glob('*/'):
            for sub in ('obj', 'bin'):
                shutil.rmtree(d / sub, ignore_errors=True)
        for name in patches:   # git apply: the same on every system (publish_native.sh uses patch)
            # outside any repository (else git apply takes the paths relative to the enclosing checkout)
            sh(['git', 'apply', '-p1', '--whitespace=nowarn', here / 'patches' / name], cwd=x / 'ryujinx-src',
               env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(x)))
        (x / 'app').mkdir()
        for f in list(here.glob('*.cs')) + [here / 'totk_xlate.csproj']:
            shutil.copy2(f, x / 'app' / f.name)
        # SPIRV-Cross's sources and its in-process entry (spirv_cross_inproc.cpp includes main.cpp) as a static library,
        # built with this system's C++ library (libstdc++ with clang / g++ on Linux). The csproj's own path
        # (TotkSpirvCrossLib) adds macOS's -lc++, which would leave the Linux translator needing libc++.so.1 at run time;
        # Directory.Build.props puts the library and -lstdc++ into the link instead, so the translator needs only the C++
        # runtime every Linux desktop has.
        libflags = list(SPIRV_CROSS_LIB_FLAGS)
        lib_obj = work / 'spirv-lib-objects'
        lib_obj.mkdir(exist_ok=True)
        lib_sources = [src / n for n in B.SPIRV_CROSS_SOURCES if n != 'main.cpp']
        with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 4) as pool:
            list(pool.map(lambda s: sh([cxx, *libflags, '-c', s, '-o', lib_obj / (s.name + '.o')]), lib_sources))
        sh([cxx, *libflags, '-I', src, '-c', here / 'spirv_cross_inproc.cpp', '-o', lib_obj / 'spirv_cross_inproc.cpp.o'])
        lib = x / 'app/libtotk_spirv_cross.a'
        sh(['ar', 'rcs', lib, *sorted(lib_obj.glob('*.o'))])
        (x / 'app/Directory.Build.props').write_text(
            '<Project>\n'
            '  <!-- BOTW-ipa: the translator\'s SPIRV-Cross static library and the system C++ runtime (libstdc++); the\n'
            '       csproj\'s TotkSpirvCrossLib path links macOS\'s -lc++ instead. -->\n'
            '  <ItemGroup>\n'
            '    <NativeLibrary Include="libtotk_spirv_cross.a" />\n'
            '    <LinkerArg Include="-lstdc++" />\n'
            '  </ItemGroup>\n'
            '</Project>\n')
        sh([a.dotnet, 'publish', x / 'app/totk_xlate.csproj', '-c', 'Release', '-r', rid, '-p:PublishAot=true',
            '-p:InvariantGlobalization=true', f'-p:RyuSrc={x / "ryujinx-src"}', '-o', x / 'out'])
        shutil.copy2(x / 'out/totk_xlate', out / 'totk_xlate')
    for name in ('hactool', 'spirv-cross', 'totk_xlate'):
        (out / name).chmod(0o755)
    print('tools ready:', ', '.join(sorted(p.name for p in out.iterdir())))


if __name__ == '__main__':
    main()
