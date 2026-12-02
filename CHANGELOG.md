# Changelog

## 0.1.1 - 2026-12-02 (experimental)

- Setup extracts and verifies local game assets. Installed Play no longer needs
  the ISO; setup/recompilation updates still require it. Existing installations
  need to rerun the updated setup.

## 0.1.0 - 2026-12-02 (experimental)

- Windows x64 connected setup with exact ISO validation, destination selection,
  verified build-tool downloads and local recompilation.
- DXT red/blue correction, constant-LOD GPU fallback repair and bounded linear
  palette texture-decoding optimization.
- Narrated-text wait correction with original gameplay/audio/movie clocks retained.
- Pause-menu UI/font path repair and guarded package/input checks.
- Staged replacement/recovery, external saves/settings, launcher and owned-file uninstall.
- Setup and launcher release checks, explicit approval and SHA-256 verified updates;
  experimental releases are visible to the experimental update channel.
- Public-source and release-payload allowlist, privacy/security/contribution policies.

First-level user testing supports smooth60 gameplay, correct blood colours,
complete narration, Esc and save/load. Full campaign, clean-Windows/security-profile
and broad hardware qualification remain open. Native120 and Steam are not included.
