# Undead Knights 0.1.1 - experimental Windows setup

This update installs game assets locally, so the original ISO is **no longer
required to play after installation**. Download **UndeadKnightsSetup.exe** and
rerun setup over your existing installation, selecting your original supported
Undead Knights (USA), ULUS10453 revision1.04 ISO. Your saves/settings are preserved.

Setup extracts 1,183 game-data files (about353 MiB), records their sizes/SHA-256,
and verifies them before installation and launch. Installed Play uses these local
assets. Missing or damaged files require repair through setup. The ISO is read
in place and is still needed for reinstalling or future recompilation updates;
keep it somewhere safe. No ISO, extracted assets or generated game code is included
in the downloads or Git repository.

Includes all previous colour, GPU-performance, narrated-text timing and pause-menu
fixes, plus explicit credits to Nakagawa's creator Jstar269 and upstream projects.
Gameplay/audio clocks are unchanged. Setup/launcher offer newer verified releases;
automatic launcher checks remain opt-in and update installation requires approval.

Requires Windows x64, Vulkan-capable graphics and .NET Framework4.8+. Setup downloads
about102 MB of verified build tools; allow8 GiB free. Assets: setup, corresponding
project-source ZIP, SHA256SUMS, bundle audit and release manifest.

Validation:69 project tests, native setup/launcher self-tests, fresh local build,
asset extraction, relocated ISO-free startup and data-preserving uninstall pass.
ISO-free traces read game data/opening movie and serve the narration correction.
First-level gameplay/listening/save acceptance of this new asset route remains
pending. Prior first-level observations apply to the earlier ISO-backed route.
This is unsigned experimental software; full campaign, clean-interactive Windows,
trust-profile and hardware qualification remain open. Native120 and Steam are
not implemented. v0.1.0 remains available with its original bytes.
