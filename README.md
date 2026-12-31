# BOTW-ipa

Build an iPhone/iPad IPA of Breath of the Wild from **your own** dump, without a Mac and without uploading your game
anywhere.

GitHub builds a game-free kit: the app shell (MacNativeGames' iOS app with empty space for the game) and the helper
tools. You download the kit and run its import script with your dump and `prod.keys`. The script makes the IPA on your
computer, and you sideload it.

- **Linux and macOS players:** download the kit from Releases and follow [kit/README.md](kit/README.md).
- **Maintainers:** run the **Build BOTW-ipa kit** workflow in Actions to build and publish the kit. It builds from the
  MacNativeGames commit in `kit/MNG_COMMIT`; to move to a newer one, change that file and let the self-tests confirm.

Breath of the Wild 1.9.0 only. Based on [MacNativeGames](https://github.com/ly05010419/MacNativeGames) (MIT) and
[TOTK-ipa](https://github.com/NawafLc/TOTK-ipa), the same kit for Tears of the Kingdom. Not affiliated with Nintendo.
You must own the game; the IPA you make contains it and is for your own use only.
