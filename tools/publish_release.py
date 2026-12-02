# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit publication command; credentials stay in memory, assets are allowlisted.

Run only following user authorization. Default creates/uploads a draft; --publish
publishes that prepared draft as an experimental release after digest checks.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
import audit_release as audit

ROOT = Path(__file__).resolve().parents[1]
REPO = "cocoaprime/Undead-Knights-Recomp"


def credential():
    value = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if value:
        return value
    result = subprocess.run([audit.GIT, "credential", "fill"],
                            input="protocol=https\nhost=github.com\n\n", text=True, capture_output=True,
                            env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never"), timeout=30)
    values = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if not values.get("password"):
        raise ValueError("GitHub authentication unavailable; sign in using Git Credential Manager")
    return values["password"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Authenticated API redirects are refused")


def api(token, path, method="GET", body=None, binary=None):
    url = "https://api.github.com/repos/" + REPO + path if path.startswith("/") else path
    if not url.startswith(("https://api.github.com/repos/" + REPO + "/", "https://uploads.github.com/repos/" + REPO + "/")):
        raise ValueError("Refusing authenticated request outside the selected repository")
    headers = {"Authorization": "Bearer " + token, "User-Agent": "UndeadKnightsRecomp-release",
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"}
    data = json.dumps(body).encode() if body is not None else binary
    if data is not None:
        headers["Content-Type"] = "application/json" if binary is None else "application/octet-stream"
    with build_opener(NoRedirect()).open(Request(url, data=data, headers=headers, method=method), timeout=600 if binary is not None else 60) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--identity", action="store_true")
    args = parser.parse_args()
    token = credential()
    if args.identity:
        # Only public repository-owner metadata is needed for a noreply commit.
        request = Request("https://api.github.com/repos/" + REPO,
                          headers={"Authorization": "Bearer " + token, "User-Agent": "UndeadKnightsRecomp-release"})
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            owner = json.load(response)["owner"]
        print(json.dumps({"name": owner["login"], "email": str(owner["id"]) + "+" + owner["login"] + "@users.noreply.github.com"}))
        return
    audit.audit("tree", "HEAD")
    audit.audit_history()
    folder = ROOT / "build/release"
    manifest = json.loads((folder / "release-manifest.json").read_text())
    commit = audit.git("rev-parse", "HEAD").decode().strip()
    if manifest["source_commit"] != commit:
        raise ValueError("Release source is not HEAD")
    expected = {}
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if name not in {"UndeadKnightsSetup.exe", "UndeadKnightsRecomp-source.zip", "bundle-audit.json", "release-manifest.json"}:
            raise ValueError("Unexpected release asset name")
        path = folder / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Release checksum mismatch: " + name)
        expected[name] = digest
    expected["SHA256SUMS"] = hashlib.sha256((folder / "SHA256SUMS").read_bytes()).hexdigest()
    if len(expected) != 5:
        raise ValueError("Incomplete release asset set")
    tag = "v" + manifest["version"]
    releases = api(token, "/releases?per_page=100")
    release = next((x for x in releases if x["tag_name"] == tag), None)
    if release is None:
        release = api(token, "/releases", "POST", {"tag_name": tag, "target_commitish": commit,
                      "name": "Undead Knights " + manifest["version"] + " - experimental Windows setup",
                      "body": (ROOT / "release/NOTES.md").read_text(), "draft": True,
                      "prerelease": True, "make_latest": "false"})
    if not release["draft"]:
        raise ValueError("Release is already public; refusing to replace published bytes")
    for name, digest in expected.items():
        path = folder / name
        existing = next((x for x in release["assets"] if x["name"] == name), None)
        if existing is None:
            existing = api(token, release["upload_url"].split("{")[0] + "?" + urlencode({"name": name}),
                           "POST", binary=path.read_bytes())
        if existing.get("digest") != "sha256:" + digest or existing["size"] != path.stat().st_size:
            raise ValueError("Remote digest/size mismatch: " + name)
    if args.publish:
        release = api(token, "/releases/" + str(release["id"]), "PATCH",
                      {"draft": False, "prerelease": True, "make_latest": "false"})
    print(json.dumps({"url": release["html_url"], "draft": release["draft"], "prerelease": release["prerelease"], "asset_names": sorted(expected)}))


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        print("GitHub API returned HTTP " + str(exc.code) + "; credentials were not logged")
        raise SystemExit(1)
