# Undead Knights 0.1.2 - experimental Windows setup

This update simplifies setup to ordinary user-level preparation and installation.
It removes direct native process interop, registry/shortcut scripting and the
copied-executable remover. Cancel waits for the active compilation stage to finish.
The refreshed dark setup/launcher UI has clear actions and expandable details.
Updates offer the fixed GitHub release page in your browser; the app does not
download or launch an update executable. Automatic launcher checks remain opt-in.

Download **UndeadKnightsSetup.exe**, select your own exact supported **Undead Knights
(USA), ULUS10453 revision 1.04 ISO**, and choose your destination. Setup reads the
ISO in place, obtains hash-verified build tools and recompiles locally. Installed
Play uses verified extracted assets without needing the ISO. Keep the ISO for
reinstallation/recompilation updates. No game code/assets or ISO is distributed.
Close the game and launcher before updating or removing it through setup.
Saves/settings and original media are preserved; old releases' registry entries
and shortcuts are not altered by this setup.

Requires Windows x64, Vulkan-capable graphics and .NET Framework 4.8+. Setup
downloads about 102 MB of verified build tools; allow 8 GiB free. The five assets
are setup, exact corresponding project-source ZIP, SHA256SUMS, bundle audit and
release manifest. Dependency notices are preserved in the bundled pinned source
and locally built application. GitHub's Latest label identifies
the recommended download; this remains experimental software.

Existing DXT colour, GPU fallback/texture decode, narration timing and pause-menu
fixes are retained. Prior human first-level testing supports smooth60 gameplay,
complete narration, correct colours and working Esc/save/load on the ISO-backed
route. The new installed-assets route has local compilation, extraction, relocated
ISO-free startup and data-preserving uninstall evidence. The user tested installer
0.1.2: first-level narration finishes and matches text, combat is smooth at the
reported 60 FPS, colours and Esc pause/resume work, and save/load has no reported
issue. This is a focused observation, not a new multi-cycle save qualification.
Native120, enhanced camera/
zombie aiming, texture upscaling, internal-resolution controls and Steam are not
included. Gameplay, PCM sample rates and authored movie timestamps are unchanged.

Security/trust limitation: unsigned software. Five antivirus engine classifications
against the preceding simplified installer remain unresolved; a negative local
Defender scan of that earlier exact file does not establish vendor clearance or
clear this rebuilt candidate. The user reports no Windows Defender alert while
running installer 0.1.2; this does not resolve other vendor classifications.
No Windows protection is disabled or excluded.
Full campaign, clean interactive Windows/high-DPI, trust-profile and broad hardware
qualification remain open. Previous releases and their public bytes are preserved.

Automated validation: 77 project tests, native setup16/launcher15 self-tests,
audited source/history/payload and a fresh local compilation, reinstall,
ISO-free startup and owned-file removal preserving saves/settings/original ISO.
Final notes-only repackaging retains the tested installer/runtime source; its
exact source commit and final asset hashes are in the release manifest/checksums.
