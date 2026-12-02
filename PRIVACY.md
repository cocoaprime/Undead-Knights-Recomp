# Privacy

Last updated: 2026-12-02.

The project adds no analytics service, advertising identifier, account requirement
or automatic crash-report upload. Your selected ISO, its path, saves and locally
generated game data are processed on your PC and are not uploaded by setup.

Connected setup downloads public pinned framework/build dependencies from the
hosts named in `nakagawa.lock.json` and the framework prerequisite manifest,
including GitHub, Python.org and MSYS2 mirrors. Setup checks GitHub's release feed
when requested; launcher automatic checks are optional and off by default. Checks send
ordinary HTTPS metadata (including IP address and an application/version User-Agent)
to GitHub. They do not send your ISO path, input bytes or save contents. A newer release can be opened in your browser with approval. Setup does not
download or execute update installers; browser downloads use GitHub infrastructure.
Dependency and hosting providers apply their own privacy policies.

Default local state lives in `%LOCALAPPDATA%\UndeadKnightsRecomp`: selected input
path, update preference, saves, logs, verified download cache and temporary build
work. Logs may contain paths and technical details. Default uninstall preserves
that state and the original ISO. You can remove the user-state folder yourself
when the game/setup is closed if you no longer want those records or saves.
Development captures and input pins stay in ignored `local/` and `build/` folders.

Review and redact logs before choosing to share a report. GitHub issues/PRs are
public and governed by GitHub's privacy policy. Security-sensitive information
belongs in the private reporting route described in SECURITY.md.
