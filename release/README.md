# Release procedure

1. Update `installer/channel.json`, CHANGELOG.md and NOTES.md in place. Use unused
   numeric `vX.Y.Z` tags. Experimental product scope is independent of GitHub's
   prerelease flag: explicit Latest requires prerelease=false. Default preparation
   remains a prerelease; use `--latest` only for an explicitly authorized Latest.
2. Run `python tools/audit_release.py --worktree`, unit tests and setup build.
   Setup packaging needs only public allowlisted source and pinned public archives.
3. Stage exactly `release/source-files.json`; audit the index, review its diff and
   use the pre-commit hook. Audit the final commit/history before pushing.
4. Run `python tools/prepare_release.py --latest` for an authorized Latest candidate
   (omit the flag for a prerelease) to create `build/release/` assets from the
   committed source and verified setup. Binary installers stay out of Git.
5. Upload only the declared assets to a draft release, verify remote size/digest,
   then publish with `python tools/publish_release.py --publish --latest` for that
   authorized Latest candidate. Omit `--latest` for a prepared prerelease.
   `tools/publish_release.py`
   uses existing Git credentials in memory and never stores them in artifacts.
6. The publisher checks the resolved tag commit, exact notes/asset set, explicit
   Latest via `/releases/latest`, and anonymously streams/hashes all five assets.
   Rerun read-only with `python tools/publish_release.py --verify --latest --report
   local/evidence/<run-id>/publication.json`. Record
   actual results privately. Do not describe a real update as verified solely
   because parser fixtures pass. Publishing always requires explicit authorization.

Before publication, REL-01 requires the final packaged bounded gameplay/setup
smoke; REL-02/03 require truthful payload, scope and unresolved-failure review.
Do not mark unperformed human checks as passed or assume antivirus reports are
false positives. If a gate fails, keep the exact committed candidate/manifest and
asset hashes in `build/release`, record the blocker privately, and continue
independent development in later commits. Publication reads the frozen manifest's
commit and notes; it never silently substitutes the later HEAD or moves a tag.
Do not run preparation again while that candidate is frozen. Re-running publication
for an already published matching candidate verifies it without changing its bytes.

Do not publish the build tree, raw payload ZIP, SDK, generated native game,
private input pins/captures, handover/agent instructions or machine-specific files.
The public compatibility contract contains hashes/metadata only, no retail bytes.
Corresponding source is the exact commit plus pinned upstream source and patches.
The source/bundle audits and SHA256SUMS must match the uploaded bytes.
