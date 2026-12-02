# Release procedure

1. Update `installer/channel.json`, CHANGELOG.md and NOTES.md in place. Initial
   channel is experimental: numeric `vX.Y.Z` tags with GitHub prerelease=true.
2. Run `python tools/audit_release.py --worktree`, unit tests and setup build.
   Setup packaging needs only public allowlisted source and pinned public archives.
3. Stage exactly `release/source-files.json`; audit the index, review its diff and
   use the pre-commit hook. Audit the final commit/history before pushing.
4. Run `python tools/prepare_release.py` to create `build/release/` assets from the
   committed source and verified setup. Binary installers stay out of Git.
5. Upload only the declared assets to a draft release, verify remote size/digest,
   then publish the authorized experimental release. `tools/publish_release.py`
   uses existing Git credentials in memory and never stores them in artifacts.
6. Verify the public release feed and download/hash the published setup. Record
   actual results privately. Do not describe a real update as verified solely
   because parser fixtures pass. Publishing always requires explicit authorization.

Do not publish the build tree, raw payload ZIP, SDK, generated native game,
private input pins/captures, handover/agent instructions or machine-specific files.
The public compatibility contract contains hashes/metadata only, no retail bytes.
Corresponding source is the exact commit plus pinned upstream source and patches.
The source/bundle audits and SHA256SUMS must match the uploaded bytes.
