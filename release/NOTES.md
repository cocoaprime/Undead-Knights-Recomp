# Undead Knights 0.1.0 - experimental Windows setup

Download **UndeadKnightsSetup.exe**. Supply your own exact supported Undead Knights
(USA) ULUS10453 revision1.04 ISO, choose a destination and click Install. Setup
recompiles locally with the DXT colour fix, GPU fallback/texture optimizations,
narration timing correction and working pause-menu paths. The original ISO is
read in place and remains required; no game code/assets are distributed.

Windows x64, a Vulkan-capable driver and .NET Framework4.8+ are required. About
102 MB of verified tools are downloaded; allow8 GiB free. Saves/settings live
outside the application and survive updates/default uninstall.

Setup prompts for newer verified setup downloads. Launcher update checks are
manual or opt-in automatic. This experimental channel includes numeric-tagged
GitHub prereleases. Updates require approval and recompile against the local ISO.

First-level testing reports smooth60 gameplay, correct red effects, complete
narrated sentences, working Esc and save/load. This is an unsigned experimental
release: full campaign, clean-Windows, trust-profile and hardware qualification
remain pending. Native120 and Steam integration are not implemented.

Assets: setup executable, SHA256SUMS, explicit corresponding project-source ZIP,
and setup-bundle audit manifest. GitHub's automatic source archives contain the
same audited commit; public Nakagawa sources and licence notices are also bundled
with setup. Do not upload generated games, originals, saves or private logs.
