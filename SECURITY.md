# Security policy

This is experimental software. No long-term support/security response time is
promised. Use the newest published setup and keep Windows/graphics drivers current.

Report vulnerabilities privately using [GitHub private reporting](https://github.com/cocoaprime/Undead-Knights-Recomp/security/advisories/new)
when available. If the private form is unavailable, contact the repository owner
through their GitHub profile to arrange a private channel; do not post exploit
secrets, tokens or game data in an issue. Include affected release, impact and a
minimal synthetic reproduction where possible.

Setup validates the supported input and verifies pinned dependency downloads.
Release metadata requires a matching repository/asset URL, declared size and
GitHub SHA-256 digest. Update checks only offer a browser link; they do not
download or run executable updates. These checks do not constitute a
Windows code signature. Initial binaries are unsigned; Windows trust-profile
qualification remains pending. The installer does not disable Windows protections.

Never commit credentials, signing keys, personal paths, local logs, device keys,
retail code/assets or user saves. The exact source allowlist and release auditor
also cover staged Git blobs and the source archive. No scanner proves absence of
all secrets; review candidate files and dependency provenance before publication.

The current unreleased setup removes direct P/Invoke process management, COM
shortcut scripting, uninstall registry writes and executable self-copying.
Cancellation is cooperative; the active build stage completes before cleanup.
Uninstall runs through setup's existing worker after the game/launcher are closed.
No drivers, services, scheduled tasks, elevation, security exclusions or protection
changes are part of setup. The embedded interpreter and downloaded compiler are
still required for local recompilation. This reduced scope does not prove that
reported antivirus detections are false positives or guarantee future clearance.

v0.1.1 was reported detected by multiple VirusTotal engines. New candidate scans,
Windows trust-profile testing and vendor review remain pending. Do not disable
protection to install. Developers can request review through
[Microsoft's file submission portal](https://www.microsoft.com/en-us/wdsi/filesubmission).
A submission is a separate explicit action; no samples are uploaded by setup.
