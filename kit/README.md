# BOTW-ipa kit

Make a Breath of the Wild IPA for iPhone and iPad from **your own** game dump and keys, on Linux or a Mac. The kit is
built by GitHub without any game file. Your dump and `prod.keys` stay on your computer.

It is built on [MacNativeGames](https://github.com/ly05010419/MacNativeGames), which does the real work: it rewrites the
game's code for Apple chips and rebuilds its graphics on Metal. This kit only moves the game-specific steps of its iOS
build (the 1.9.0 one) from a Mac to your computer.

## What you need

- The kit for your computer from this repository's Releases: `botw-ipa-kit-linux-x64.tar.gz` (Linux) or
  `botw-ipa-kit-macos-arm64.tar.gz` (Apple silicon Mac).
- **Base game 1.9.0** (`.nsp`) **and the 1.9.0 update** (`.nsp` or `.nsz`), dumped from your Switch; or a combined card
  image (`.xci`) that holds the 1.9.0 update. 1.9.0 is the version MacNativeGames has tested on iPhone and iPad for
  Breath of the Wild; this kit does not build 1.6.0.
- Your `prod.keys`, from the same Switch.
- The system fonts: neither the card image nor an NSP holds them. Give them as `--firmware <unpacked firmware NCA
  directory>` or `--shared-fonts <folder with the six .bfttf files>`.
- The add-on content (optional): the two pack NSPs (01007EF00011F001 and 01007EF00011F002), each with `--dlc`.
- Python 3.14 or newer (`uv python install 3.14` gets it).
- About 55 GB of free disk space.
- An iPhone 14 or newer (or a recent iPad) on iOS/iPadOS 26, and a sideloading tool: xtool, Sideloadly, AltStore…

## Make the IPA (Linux and macOS)

```sh
tar xzf botw-ipa-kit-linux-x64.tar.gz
cd botw-ipa-kit-linux-x64
python3.14 botw_import.py ~/Games/botw.nsp --update ~/Games/botw-1.9.0.nsp -k ~/keys/prod.keys \
    --shared-fonts ~/keys/shared-fonts -o ~/Games/BotW.ipa
```

A card image that holds the 1.9.0 update needs no `--update`; add `--dlc` once per pack NSP to put the add-on content in
the app (without them the game runs as a base game with no add-on content).

The import runs MacNativeGames' own steps on your files:

1. Check every file against the hashes of the supported version.
2. Rewrite the code for Apple chips and merge the base and update RomFS (15 GB).
3. Prepare the startup shaders.

Then it puts the result into the app shell and writes the IPA. The IPA is about 17 GB. Running the command again reuses
the work already done; the work folder is `BOTW_ipa_build` next to the game file.

Sign and install the IPA with your sideloading tool, keeping its entitlements: the game needs the increased memory limit.

**The IPA contains the game made from your files. It is for your own use only: do not share it.**

## What is different from building on a Mac

- **Shaders compile on the phone.** A Mac precompiles the startup shaders with Apple's Metal compiler, which runs only on
  Apple systems. Without it, each shader compiles on the phone the first time it is used, so the first launches stutter
  more until the phone's shader cache fills.
- **The game's tables and hashes are files.** The module tables, the RomFS and add-on content identities, the shared
  font rows and the hashes of the embedded code come from `GameData/game-data/` at startup, as MacNativeGames' own iOS
  build lays them out; the shell is built without any game file.
- **The game code goes into reserved space.** It is placed into empty sections the shell reserved for it (main's text and
  patch area with the 1.9.0 game patches applied, the data part), and the executable is signed again (ad hoc) afterwards.
- **Checks still run on the phone.** The phone checks every patched instruction and the hash of every embedded code
  part when it starts, as it does with a Mac build. A mistake stops the start with a message rather than running wrong
  code.

## Building the kit (maintainers)

The kit is built by the **Build BOTW-ipa kit** workflow (Actions → Run workflow). It builds:

- **App shell:** on a macOS 26 machine it builds MacNativeGames' iOS app for Breath of the Wild 1.9.0 with
  `kit/build_shell.py`.
- **Helper tools:** it builds hactool, SPIRV-Cross and the shader translator for Linux and macOS with
  `kit/build_tools.py`.
- **Self-tests:** they check that:
  - the Python port of the 1.9.0 game patches (`kit/tools/export_botw190.py`) writes exactly what MacNativeGames' C code
    writes, in the text and in the rewriter's patch area;
  - the embedded-part hashes `kit/tools/late_config.py` writes round-trip through the app's C reader;
  - the filled executable passes `codesign --verify` and keeps its entitlements;
  - the Mach-O fill and re-sign work on an lld-linked placeholder executable.

It then publishes the two kits as a release.
