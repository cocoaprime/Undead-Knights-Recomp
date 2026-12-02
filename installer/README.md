# Connected Windows setup

`Setup.cs` is compiled twice with the inbox .NET Framework C# compiler: setup
embeds the allowlisted source payload; `LAUNCHER` builds the installed launcher.
Both target Windows x64 and request `asInvoker`. No NuGet/toolchain installation
is needed to build the UI on this development PC. Supported clean Windows and
trust/security profiles still require INST-01/INST-06 qualification.

The dependency delivery choice is the user's smaller connected setup. Public
framework sources and the verified Python embed distribution are bundled;
Nakagawa's pinned prerequisite fetcher downloads and verifies the compiler/SDK
archives. Every upstream licence/notice remains in the framework/prerequisites.
Setup's bootstrap interpreter is separate from the SDK interpreter, avoiding
replacement of running Python DLLs. No retail bytes enter the setup payload.

`tools/build_installer.py` reads only maintained source roots with permitted
suffixes, explicit root notices/configuration, the clean pinned framework ZIP,
the pinned Python embed ZIP and public compatibility fingerprints from
`installer/compatibility.json`. Packaging needs no private local metadata or ISO. It never
packages the development framework tree, generated game, ISO, local captures or
saves. `build/installer/bundle-audit.json` lists every payload member and SHA-256.
The final setup SHA is recorded in that audit and `SHA256SUMS`. Installer metadata
`0.1.2` identifies the current unreleased candidate; published 0.1.0/0.1.1
assets remain unchanged.

Setup validates the ISO in the UI, then the Python worker repeats full identity
verification. The worker extracts the pinned framework, applies the reviewed
runtime patches, acquires verified tools, analyzes/translates/compiles locally,
prepares the narration correction and verifies a relocated stage using its own
interpreter. Cancellation uses an owned request file, checked during downloads and between
build stages. An active compilation finishes before cancellation returns; setup
waits for its worker before cleaning staging. No process-tree termination or
direct native interop is used. Forced closure can leave a worker finishing; the
existing install/game locks prevent conflicting writers. Retry after it exits.
Application and data roots must be separate, with no path links/junctions.

A transaction journal in the user-state folder records stage/previous ownership.
Replacement uses sibling directory renames; a failed promotion restores the
previous game. Retry restores/cleans interrupted transactions. Only manifest-owned
files are deleted, and unknown files are retained. Temporary `.previous` directories
are recovery intermediates rather than source snapshots/versioned copies. Failed
preparation does not rewrite an existing game. No save-schema migration is added.
Removal is initiated from setup after closing the installed game and launcher.
Setup uses its own extracted worker, so no copied launcher/remover executable,
registry registration or WScript shortcut automation is needed. User state and
original media are preserved. Portable mode and automatic user-data
deletion are not offered. Mutable data can be large: source-build work and verified
download caches are separate from the final application.

Update checks use the fixed repository's public feed only on explicit setup
request or opt-in launcher startup. The parser validates the release metadata
including its expected setup URL, size and digest. New releases offer to open the
GitHub release page in the default browser. No update executable is downloaded or
launched by this application. The user downloads/runs setup and rebuilds locally.
Offline play uses verified extracted assets without a network check.

The UI uses a dark sidebar, separate file-selection/action/status areas, keyboard
accessible native controls and expandable technical details. `--preview` renders
a local UI image without starting installation or network requests. It is a
layout check, not an interactive or high-DPI acceptance test.

Release preparation (publication needs explicit authorization): update
`channel.json` in place, build/test setup, review notices and payload, then publish
an authorized numeric experimental tag and the exact `UndeadKnightsSetup.exe` asset. The updater
requires the uploaded asset's GitHub `digest` field. No signing identity or private
key is embedded. A SHA-256 digest verifies delivery integrity; it is not a Windows
code-signing certificate or a claim of release/licensing qualification.

Useful checks:

```powershell
python -m unittest discover -s tests -v
python tools/build_installer.py
build/installer/UndeadKnightsSetup.exe --selftest
```

Self-test writes `selftest-results.txt` next to the tested executable. It exercises
the validator, Windows command quoting, archive traversal refusal and update
parser. Backend tests exercise failed builds, writer locks, interrupted staging,
rollback, input rejection, owned-path validation and default uninstall. They do
not replace interactive installation, a clean-machine run, user gameplay/save
acceptance, actual GitHub upgrade testing or Windows trust-profile checks.

Primary references: [GitHub releases API](https://docs.github.com/en/rest/releases/releases),
[GitHub release asset digests](https://docs.github.com/en/rest/releases/assets?apiVersion=2022-11-28),
[Windows .NET Framework availability](https://learn.microsoft.com/en-us/dotnet/framework/install/on-windows-and-server).

Asset installation: setup extracts PSP_GAME/USRDIR into app-owned build/data/disc-assets,
records a per-file size/SHA-256 manifest, and verifies it before promotion and Play.
Installed launch removes PSP_ISO and supplies SR_DATAROOT. ISO is still required
for setup/recompilation updates. These private assets never enter release bundles.
