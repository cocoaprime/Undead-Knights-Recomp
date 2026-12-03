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

Setup reads your ISO in place and extracts game assets into the installation.
After installation, Play uses these verified local assets without the ISO. Keep
your original ISO somewhere safe for reinstalling or recompilation updates; it
is never uploaded.
Application files default to `%LOCALAPPDATA%\Programs\Undead Knights`; saves,
settings and logs use `%LOCALAPPDATA%\UndeadKnightsRecomp`. Reinstall/update/default
uninstall preserve user data and original media. Setup will ask for your ISO again when rebuilding if it has moved.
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

Use **Check for updates** to query the public GitHub release feed. Automatic
launcher checks are optional. A newer release offers to open its GitHub page in
your browser; setup does not download or launch update executables. Download the
new setup yourself, then select your ISO and existing destination to rebuild.
The experimental channel includes published prereleases with numeric `vX.Y.Z`
tags. Offline play never depends on a successful update check.

Version **0.1.2** includes an installer simplification following
antivirus reports against v0.1.1. It uses ordinary user permissions, cooperative
cancellation, and no direct native interop, registry registration, shortcut
scripting, or copied-executable remover. Cancel waits for an active compile step
before stopping. Setup does not modify antivirus settings or install drivers,
services or scheduled tasks. The bundled Python/compiler still run locally to
build the game; the unsigned installer requires renewed antivirus qualification.

Open `UndeadKnights.exe` in the selected game folder to play. To remove it, close
the game and launcher, open setup, select that installation folder and choose
**Remove installed game**. Only owned files are removed; saves and settings stay
in their separate folder. Older releases' Windows uninstall entries/shortcuts may
remain; this setup does not alter their registry entries.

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

The user tested the 0.1.2 installed route: narration finishes and matches text,
combat is smooth at the reported 60 FPS, colours and Esc resume work, and save/load
has no reported issue. No Defender alert occurred on that test PC. This focused
observation does not clear the earlier antivirus classifications or establish broad
Windows trust/hardware compatibility. Keep protections enabled. Camera/aim and
graphics enhancements are planned independently and are not included in 0.1.2.

For a direct developer game build with your own ISO:

```powershell
python tools/recomp.py setup
python tools/recomp.py pin-input --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py bringup --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py prepare-narration --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py inspect-input --iso 'D:\Games\Undead Knights (USA).iso'
python tools/recomp.py play --iso 'D:\Games\Undead Knights (USA).iso'
```

A bounded bring-up can end as `LAUNCH_TIMEOUT_PRESENTING`: inspect its report;
that result is neither a build failure nor proof of gameplay. Original-narration
comparison is available through the developer `--narration-timing original` option.

`inspect-input` verifies your input and records an ignored original-controller
import/call census. Native tests exercise production remapping, proportional analog
values and interface capture with synthetic input. These are investigation tools;
they do not enable enhanced right-stick camera/aiming or establish game-owned
aiming state. No game instructions or timing are changed by inspection.

Camera development includes a native response/router and a separate opt-in
**camera and R-guidance test candidate**. Maintained hooks feed the original camera's
direction queries and proportionally scale its native angle deltas, retaining
inversion, restrictions and timing. They never add global D-pad menu input.
Original D-pad input takes priority on each camera axis. Right-stick camera input
is suspended while logical R is held. During the game's original zombie-guidance
callback, the right stick can supply the original normalized target-selection
input. A deflected right stick owns the whole analog pair; a neutral right stick
leaves original R-plus-left-stick input untouched. This is bound to the original
guidance callable and human provider, rather than R alone. Capture, focus loss
and disconnect clear the enhancement and require returning the right stick to neutral.

The original guidance consumer selects targets horizontally with authored
thresholds/repeat timing. The adapter feeds that behavior and does not introduce
vertical free aiming. It passes normalized values directly to those consumers,
avoiding another PSP byte dead zone. It does not replace global guest analog
state, navigation buttons, camera matrices or gameplay clocks.

The candidate uses fixed test defaults (15% radial dead zone, exponent 1.6,
sensitivity 1, 40 ms smoothing); ESC controls/persistence and gameplay qualification
remain pending. If the original analog mapping uses the enhancement's axes, the
enhancement yields to it. The published 0.1.2 installer and working package retain
their current controls; this candidate is not installed or released.

Developer commands, with the pinned prerequisites and locally verified private
original-input contract already prepared:

```powershell
python -m unittest discover -s tests -p test_controller_input.py -v
python -m unittest discover -s tests -p test_camera_candidate.py -v
python tools/camera_candidate.py build
python tools/camera_candidate.py smoke
python tools/camera_candidate.py play
python tools/camera_candidate.py play --original-controls
```

Builds go to `build/camera-candidate`; test saves/settings use a disposable
`camera-normal` profile. The comparison command disables both enhancements in the
same binary; close the previous game first. Missing/mismatched private contract
or changed source refuses activation: establish original consumer evidence and rebuild.
`capture --profile-controls` records bounded, read-only original state/input
diagnostics when its private probe contract is present. The candidate defaults to
bounded guidance-context/ownership logs; its optional `play --profile-controls`
adds the broader state probe. Neither those traces nor
passing synthetic tests replace observed camera/aim transitions in gameplay.

The next hybrid-aiming phase has an unlinked prototype core in
`runtime/hybrid_aim.c`: free two-axis reticle motion plus nearby eligible-target
snapping, release hysteresis and capture rearming. Its default is Off. Original
world projection, eligibility and command-target adapters are still being mapped;
**vertical/hybrid aiming is not available in the game candidate yet**.

## Credits and acknowledgements

This project builds on the work of other developers and preservation projects.
The Undead Knights integration and patches depend on that foundation.

- **[Jstar269](https://github.com/Jstar269), creator and maintainer of
  [Nakagawa Recomp](https://github.com/Jstar269/Nakagawa-Recomp), and its
  contributors** — provide the static recompilation framework, PSP runtime,
  renderer, analysis/build pipeline and supporting tools used by this project.
- **[sal063 and the PSP Recompilation Project contributors](https://github.com/sal063/PSP-recompilation-project)**
  — created the toolkit from which Nakagawa originated, including substantial
  recompiler, runtime and renderer foundations.
- **[PPSSPP](https://github.com/hrydgard/ppsspp), Henrik Rydgard and contributors**
  — provide important upstream PSP subsystem lineage within Nakagawa. PPSSPP was
  also our independent gameplay reference, and its texture decoder was consulted
  when correcting DXT colour order.
- **[John-K/pspdecrypt](https://github.com/John-K/pspdecrypt), John Kelley and
  contributors, and Draan's KIRK-ENGINE** — underpin Nakagawa's local game
  decryption support, alongside its credited PPSSPP-derived components.
- **[FFmpeg](https://ffmpeg.org/) developers and
  [minimp3](https://github.com/lieff/minimp3) contributors** — supply audio/video
  decoding components incorporated into Nakagawa.
- **[JPCSP](https://github.com/jpcsp/jpcsp), [uOFW](https://github.com/uofw/uofw)
  and [PSPDEV/PSPSDK](https://github.com/pspdev/pspsdk) contributors** — provide
  credited PSP implementation references, interfaces and fixtures used upstream.
- **[SDL and SDL_ttf](https://www.libsdl.org/) contributors and the
  [Khronos Vulkan](https://www.vulkan.org/) ecosystem** — provide the window,
  input, audio, text and graphics infrastructure used by the Windows runtime.
  Their supporting font, shaping and compression libraries retain their notices.
- **[Python Software Foundation](https://www.python.org/psf/),
  [MSYS2](https://www.msys2.org/), [GCC](https://gcc.gnu.org/) and
  [GNU Make](https://www.gnu.org/software/make/) contributors** — provide the
  Python bootstrap and Windows build tools used to prepare and compile the game.
- **[Clay](https://github.com/nicbarker/clay), Nic Barker, and the font, UI,
  image-processing and other library authors credited by Nakagawa** — supply
  additional components carried by the framework. Credit also belongs to the
  [Redump](https://redump.info/) contributors for the disc-identification data
  used by its inspection tools.

For the complete inherited attribution list, optional components, authors and
per-component terms, see Nakagawa's
[credits](https://github.com/Jstar269/Nakagawa-Recomp/blob/94b7a92005177c78207f43b839ea65a891b9670c/CREDITS.md)
and [notices](https://github.com/Jstar269/Nakagawa-Recomp/blob/94b7a92005177c78207f43b839ea65a891b9670c/NOTICE.md)
at our pinned revision, plus this project's [dependency notice](NOTICE.md).
Those upstream notices are preserved with the dependency and generated package.
Undead Knights itself belongs to its original developers, publishers and other
rights holders; this community project does not claim their work as its own.

## Contributing and project policies

See [CONTRIBUTING](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md),
[Privacy](PRIVACY.md), [Security](SECURITY.md), [Changelog](CHANGELOG.md) and
[release procedure](release/README.md). Use synthetic test data; never submit an
ISO, game executable/assets, saves, credentials, private logs or device keys.
This unofficial project is not affiliated with the game's rights holders.
See [LICENSE](LICENSE) and [dependency notices](NOTICE.md).
