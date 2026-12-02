# Security policy

This is experimental software. No long-term support/security response time is
promised. Use the newest published setup and keep Windows/graphics drivers current.

Report vulnerabilities privately using [GitHub private reporting](https://github.com/cocoaprime/Undead-Knights-Recomp/security/advisories/new)
when available. If the private form is unavailable, contact the repository owner
through their GitHub profile to arrange a private channel; do not post exploit
secrets, tokens or game data in an issue. Include affected release, impact and a
minimal synthetic reproduction where possible.

Setup validates the supported input and verifies pinned dependency downloads.
Updates require a matching repository/asset URL, declared size and GitHub SHA-256
digest; unverified downloads are not executed. These checks do not constitute a
Windows code signature. Initial binaries are unsigned; Windows trust-profile
qualification remains pending. The installer does not disable Windows protections.

Never commit credentials, signing keys, personal paths, local logs, device keys,
retail code/assets or user saves. The exact source allowlist and release auditor
also cover staged Git blobs and the source archive. No scanner proves absence of
all secrets; review candidate files and dependency provenance before publication.
