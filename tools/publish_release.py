# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit publication command; credentials stay in memory, assets are allowlisted.

Run only following user authorization and candidate qualification. Default uploads
a draft. --publish publishes it; --latest explicitly designates a prepared Latest
candidate. --verify performs read-only remote checks and anonymous download hashes.
The frozen manifest selects the commit, independently of subsequent feature work.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import zipfile
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler, urlopen
import audit_release as audit

ROOT = Path(__file__).resolve().parents[1]
REPO = "cocoaprime/Undead-Knights-Recomp"
ASSETS = {"UndeadKnightsSetup.exe", "UndeadKnightsRecomp-source.zip",
          "bundle-audit.json", "release-manifest.json", "SHA256SUMS"}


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


def load_candidate(folder):
    manifest = json.loads((folder / "release-manifest.json").read_text())
    commit = manifest["source_commit"]
    if (manifest["repository"] != REPO or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or not re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])):
        raise ValueError("Invalid frozen candidate identity")
    if type(manifest.get("prerelease")) is not bool or type(manifest.get("make_latest")) is not bool:
        raise ValueError("Prepare the candidate with explicit GitHub release policy")
    if manifest["prerelease"] and manifest["make_latest"]:
        raise ValueError("GitHub prereleases cannot be Latest")
    report = audit.audit("tree", commit)
    audit.audit_history()
    channel = json.loads(audit.git("show", commit + ":installer/channel.json"))
    if channel["version"] != manifest["version"] or channel["repository"] != REPO:
        raise ValueError("Frozen source and release metadata differ")
    if {p.name for p in folder.iterdir()} != ASSETS:
        raise ValueError("Unexpected or incomplete local release asset set")
    expected = {}
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if name not in ASSETS - {"SHA256SUMS"} or name in expected or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Unexpected, duplicate or invalid release checksum")
        path = folder / name
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Release checksum mismatch: " + name)
        expected[name] = digest
    expected["SHA256SUMS"] = hashlib.sha256((folder / "SHA256SUMS").read_bytes()).hexdigest()
    if set(expected) != ASSETS:
        raise ValueError("Incomplete release asset set")
    declared = manifest["assets"]
    if len(declared) != 3 or {x["name"] for x in declared} != ASSETS - {"SHA256SUMS", "release-manifest.json"}:
        raise ValueError("Unexpected manifest asset set")
    for item in declared:
        if item["sha256"] != expected[item["name"]] or item["size_bytes"] != (folder / item["name"]).stat().st_size:
            raise ValueError("Manifest asset identity differs")
    with zipfile.ZipFile(folder / "UndeadKnightsRecomp-source.zip") as source:
        prefix = "UndeadKnightsRecomp-source/"
        names = [prefix + x["path"] for x in report["files"]]
        if len(source.namelist()) != len(names) or set(source.namelist()) != set(names):
            raise ValueError("Source archive allowlist differs")
        for item in report["files"]:
            if hashlib.sha256(source.read(prefix + item["path"])).hexdigest() != item["sha256"]:
                raise ValueError("Source archive differs from frozen commit")
    notes = audit.git("show", commit + ":release/NOTES.md").decode("utf-8")
    return manifest, expected, notes


def tag_commit(token, tag):
    try:
        obj = api(token, "/git/ref/tags/" + tag)["object"]
    except HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    for _ in range(8):
        if obj["type"] == "commit":
            return obj["sha"]
        if obj["type"] != "tag":
            break
        obj = api(token, "/git/tags/" + obj["sha"])["object"]
    raise ValueError("Release tag does not resolve to a commit")


def validate_release(release, manifest, notes, public=False):
    if (release["tag_name"] != "v" + manifest["version"]
            or release["target_commitish"] != manifest["source_commit"]
            or release["body"].replace("\r\n", "\n") != notes.replace("\r\n", "\n")
            or release["prerelease"] != manifest["prerelease"]):
        raise ValueError("Remote release metadata differs from frozen candidate")
    if public and release["draft"]:
        raise ValueError("Release is still a draft")


def verify_assets(release, folder, expected):
    assets = release["assets"]
    if len(assets) != len(expected) or {a["name"] for a in assets} != set(expected):
        raise ValueError("Unexpected or incomplete remote release asset set")
    for item in assets:
        if (item.get("state") != "uploaded" or item.get("digest") != "sha256:" + expected[item["name"]]
                or item["size"] != (folder / item["name"]).stat().st_size):
            raise ValueError("Remote digest/size/state mismatch: " + item["name"])


def verify_public(token, release, manifest, folder, expected, notes):
    validate_release(release, manifest, notes, public=True)
    verify_assets(release, folder, expected)
    if tag_commit(token, release["tag_name"]) != manifest["source_commit"]:
        raise ValueError("Published tag resolves to another source commit")
    latest_verified = False
    if manifest["make_latest"]:
        latest = api(token, "/releases/latest")
        if latest["id"] != release["id"] or latest["tag_name"] != release["tag_name"]:
            raise ValueError("GitHub Latest points to another release")
        latest_verified = True
    downloads = []
    for item in release["assets"]:
        url = "https://github.com/" + REPO + "/releases/download/" + release["tag_name"] + "/" + item["name"]
        if item["browser_download_url"] != url:
            raise ValueError("Unexpected public asset URL")
        digest, size = hashlib.sha256(), 0
        # Anonymous streaming downloads: no credential is forwarded to redirects,
        # no downloaded executable is launched, and no duplicate payload is kept.
        with urlopen(Request(url, headers={"User-Agent": "UndeadKnightsRecomp-release"}), timeout=60) as response:
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > item["size"]:
                    raise ValueError("Public download exceeds declared size")
                digest.update(chunk)
        if size != item["size"] or digest.hexdigest() != expected[item["name"]]:
            raise ValueError("Public download identity mismatch: " + item["name"])
        downloads.append({"name": item["name"], "size_bytes": size, "sha256": digest.hexdigest()})
    return {"url": release["html_url"], "tag": release["tag_name"], "source_commit": manifest["source_commit"],
            "draft": False, "prerelease": release["prerelease"], "latest_verified": latest_verified,
            "anonymous_downloads": downloads}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true", help="Read-only verification of an already published candidate")
    parser.add_argument("--latest", action="store_true", help="Explicitly request Latest for this prepared non-prerelease")
    parser.add_argument("--identity", action="store_true")
    parser.add_argument("--report", type=Path, help="Write sanitized verification evidence under local/evidence")
    args = parser.parse_args()
    if args.report and not args.report.resolve().is_relative_to((ROOT / "local/evidence").resolve()):
        parser.error("Reports belong under local/evidence")
    token = credential()
    if args.identity:
        request = Request("https://api.github.com/repos/" + REPO,
                          headers={"Authorization": "Bearer " + token, "User-Agent": "UndeadKnightsRecomp-release"})
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            owner = json.load(response)["owner"]
        print(json.dumps({"name": owner["login"], "email": str(owner["id"]) + "+" + owner["login"] + "@users.noreply.github.com"}))
        return
    folder = ROOT / "build/release"
    manifest, expected, notes = load_candidate(folder)
    if args.latest != manifest["make_latest"]:
        parser.error("--latest must match the frozen candidate policy")
    commit = manifest["source_commit"]
    tag = "v" + manifest["version"]
    existing_commit = tag_commit(token, tag)
    if existing_commit is not None and existing_commit != commit:
        raise ValueError("Existing tag points to another commit; refusing to move it")
    releases = api(token, "/releases?per_page=100")
    release = next((x for x in releases if x["tag_name"] == tag), None)
    if args.verify and release is None:
        raise ValueError("Release is not published")
    if release is None:
        release = api(token, "/releases", "POST", {"tag_name": tag, "target_commitish": commit,
                      "name": "Undead Knights " + manifest["version"] + " - experimental Windows setup",
                      "body": notes, "draft": True,
                      "prerelease": manifest["prerelease"], "make_latest": "false"})
    validate_release(release, manifest, notes)
    if release["draft"] and not args.verify:
        if {a["name"] for a in release["assets"]} - set(expected):
            raise ValueError("Unexpected draft assets; review before publication")
        for name, digest in expected.items():
            path = folder / name
            existing = next((x for x in release["assets"] if x["name"] == name), None)
            if existing is None:
                existing = api(token, release["upload_url"].split("{")[0] + "?" + urlencode({"name": name}),
                               "POST", binary=path.read_bytes())
            if existing.get("digest") != "sha256:" + digest or existing["size"] != path.stat().st_size:
                raise ValueError("Remote digest/size mismatch: " + name)
        release = api(token, "/releases/" + str(release["id"]))
        verify_assets(release, folder, expected)
        if args.publish:
            release = api(token, "/releases/" + str(release["id"]), "PATCH",
                          {"draft": False, "prerelease": manifest["prerelease"],
                           "make_latest": "true" if args.latest else "false"})
    # Already published candidates are verified without replacing any metadata or
    # assets, making reruns safe after a completed or interrupted publication.
    if not release["draft"] or args.verify:
        result = verify_public(token, release, manifest, folder, expected, notes)
    else:
        result = {"url": release["html_url"], "draft": True, "asset_names": sorted(expected)}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except HTTPError as exc:
        print("GitHub API returned HTTP " + str(exc.code) + "; credentials were not logged")
        raise SystemExit(1)
