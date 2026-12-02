# Undead Knights Windows recompilation

An **experimental Windows x64 recompilation** of Undead Knights (USA), built with
[Nakagawa Recomp](https://github.com/Jstar269/Nakagawa-Recomp). Supply your own
compatible disc image; the project and downloads contain no retail game code or assets.

## Download and install

1. Open [GitHub Releases](https://github.com/cocoaprime/Undead-Knights-Recomp/releases)
   and download **UndeadKnightsSetup.exe** from the newest experimental release.
2. Run setup, browse to your **Undead Knights (USA), ULUS10453, revision 1.04** ISO,
   and wait for exact size/SHA-256 validation. Other dumps are not currently supported.
3. Choose an empty installation folder and click **Install**. Setup downloads about
   **102 MB** of verified build tools and recompiles locally with the patches below.
   Allow **8 GiB** free on the build and destination volumes.
4. Open the installed **Undead Knights** launcher and choose **Play**.

Use Windows x64 with a Vulkan-capable graphics driver and .NET Framework 4.8 or
later. The connected setup bundles Python and public framework sources; you do
not manually install Python, Git or MSYS2. Clean-PC, Windows trust-profile and
broader hardware qualification remain pending. The installer is currently unsigned.

Your ISO is read in place, remains required to play, and is never uploaded.
Application files default to `%LOCALAPPDATA%\Programs\Undead Knights`; saves,
settings and logs use `%LOCALAPPDATA%\UndeadKnightsRecomp`. Reinstall/update/default
uninstall preserve user data and original media. Keep the ISO at the selected path.
**Esc** or **F1** opens the runtime pause menu.

## Included patches and fixes

| Change | Result and verification scope |
| --- | --- |
| DXT texture colour decoding | Corrects red/blue RGB565 endpoint order; blood and effects render red. User confirmed on the first level; synthetic format checks pass. |
| GPU mip/LOD fallback | Avoids an unnecessary full-screen CPU fallback for the affected constant-LOD textures, reducing host rendering cost. Pixel-equivalence and regression checks support the change. |
| Linear CLUT texture decoding | Optimizes bounded 16/32-bit palette rows while retaining cache coherence and the original fallback. Captured replay render cost fell from about 10.9 ms to 5.6 ms; this is a replay measurement. |
| Narrated-text timing | Doubles eight narration-script waits locally, allowing spoken sentences to finish before the next passage. First-level text/voice alignment is user-confirmed. Gameplay, PCM sample rates and movie timestamps stay unchanged. |
| Pause-menu asset paths | Supplies the runtime UI/font roots so Esc draws its menu and resumes correctly. User confirmed. |
| Input/package integrity and setup | Pins the supported ISO and framework, checks generated packages, compiles locally, stages replacements, and preserves external saves/settings. |

Current first-level gameplay is user-reported smooth at **60 FPS**, with correct
colours, normal gameplay audio and working save/load and Esc. This does not certify
all campaign content, every machine or zero audio underruns. **Native 120 FPS is
not implemented.** Steam integration and new camera/multiplayer features are not
included. Similar shadow flicker is also observed in the unchanged reference.

## Updates

Setup checks the public GitHub release feed on opening and prompts when a newer
setup is available. It verifies the asset size and SHA-256 before running it and
passes on your selected ISO/destination. Declining or an unavailable network leaves
local installation available. The installed launcher offers **Check for updates**;
automatic launcher checks are opt-in. All update installation requires approval.
This initial **experimental channel includes GitHub prereleases** with numeric
`vX.Y.Z` tags. A newer setup rebuilds locally before replacing the installed game.
No live gameplay timing setting is changed by checking for updates.

## Build from source

On Windows, use Python 3.14 or 3.15 and the Windows .NET Framework C# compiler:

```powershell
python tools/audit_release.py --worktree
python tools/build_installer.py
```

Output: `build/installer/UndeadKnightsSetup.exe`. Setup can be built from this
source checkout without an ISO or private maintainer metadata. Public compatibility
fingerprints live in `installer/compatibility.json`. Dependencies are pinned in
`nakagawa.lock.json` and the upstream prerequisite manifest. Project/runtime changes
remain in `patches/`; no downloaded framework tree is committed.

For a direct developer game build with your own ISO:

```powershell
python tools/recomp.py setup
python tools/recomp.py pin-input --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py bringup --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py prepare-narration --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py play --iso 'D:\Games\Undead Knights (USA).iso'
```

A bounded bring-up can end as `LAUNCH_TIMEOUT_PRESENTING`: inspect its report;
that result is neither a build failure nor proof of gameplay. Original-narration
comparison is available through the developer `--narration-timing original` option.

## Contributing and project policies

See [CONTRIBUTING](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md),
[Privacy](PRIVACY.md), [Security](SECURITY.md), [Changelog](CHANGELOG.md) and
[release procedure](release/README.md). Use synthetic test data; never submit an
ISO, game executable/assets, saves, credentials, private logs or device keys.
This unofficial project is not affiliated with the game's rights holders.
See [LICENSE](LICENSE) and [dependency notices](NOTICE.md).
