# Contributing

Discuss substantial gameplay/timing/networking work in an issue before implementing
it. Include the supported disc revision, trigger, expected result and a small
reproduction. Keep reports free of personal paths and game data. Do not upload
ISOs, decrypted modules, generated retail code, audio/video captures or saves.

Maintain project source and focused patches against the pinned Nakagawa revision;
regenerate build outputs instead of editing generated game C. Preserve upstream
notices and patch hashes. Use synthetic fixtures and document the observable result
and a test that would disprove it. Distinguish automated checks from actual play.

```powershell
python tools/recomp.py setup
python -m unittest discover -s tests -v
python tools/audit_release.py --worktree
python tools/build_installer.py
```

The texture checks require the locally fetched compiler/framework. No retail input
is required for unit tests or setup packaging. Full integration uses your own ISO
and stores private artifacts under ignored local/build directories. Never attach
those directories to issues. Clean-PC and human gameplay tests must be reported
honestly with their limits; an FPS counter does not prove correct game speed.

Only files listed in `release/source-files.json` may enter Git or the source asset.
Before committing run `python tools/audit_release.py --index`; use the provided
pre-commit hook with `git -c core.hooksPath=.githooks commit`. CI audits committed
source and runs source-owned checks. Adding an allowlisted file requires review.

Contributions are accepted under the repository's existing licence; preserve any
applicable third-party licence. Follow the [Code of Conduct](CODE_OF_CONDUCT.md).
