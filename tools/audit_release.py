# SPDX-License-Identifier: GPL-3.0-or-later
"""Fail-closed source audit. Reports locations/categories, never matched secrets."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "private-key": rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----",
    "github-token": rb"(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})",
    "aws-access-key": rb"(?:AKIA|ASIA)[A-Z0-9]{16}",
    "personal-path": rb"(?i)(?:[A-Z]:[\\/](?:Users[\\/]|Python[0-9])|/Us" + rb"ers/|/home/[a-z0-9_-]+/)",
    "embedded-credential-url": rb"https?://[^\s/:]+:[^\s/@]+@",
}
GIT = shutil.which("git") or "C:/Program Files/Git/cmd/git.exe"


def git(*args):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    return subprocess.check_output([GIT, *args], cwd=ROOT, env=env)


def scan(name: str, data: bytes) -> list[str]:
    problems = []
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        problems.append("unsafe-path")
    if len(data) > 512 * 1024 or b"\0" in data:
        problems.append("binary-or-oversized-source")
    for category, pattern in PATTERNS.items():
        if re.search(pattern, data):
            problems.append(category)
    return problems


def audit(mode="worktree", tree=None):
    if mode == "tree":
        contract = json.loads(git("show", tree + ":release/source-files.json"))
    elif mode == "index":
        contract = json.loads(git("show", ":release/source-files.json"))
    else:
        contract = json.loads((ROOT / "release/source-files.json").read_text())
    names = contract["files"]
    if len(set(names)) != len(names) or not names:
        raise ValueError("Duplicate/empty source allowlist")
    allowed = set(names)
    blobs = {}
    if mode == "worktree":
        eligible = set(git("ls-files", "--cached", "--others", "--exclude-standard", "-z").decode().split("\0")) - {""}
        for name in names:
            path = ROOT / name
            if path.is_symlink() or path.is_junction() or not path.is_file():
                raise ValueError("Missing/linked public source: " + name)
            blobs[name] = path.read_bytes()
    else:
        raw = git("ls-tree", "-r", "-z", tree) if mode == "tree" else git("ls-files", "--stage", "-z")
        for item in raw.split(b"\0"):
            if not item:
                continue
            metadata, name = item.decode().split("\t", 1)
            parts = metadata.split()
            if parts[0] not in ("100644", "100755"):
                raise ValueError("Non-regular source entry: " + name)
            oid = parts[2] if mode == "tree" else parts[1]
            blobs[name] = git("cat-file", "blob", oid)
        eligible = set(blobs)
    if eligible != allowed:
        raise ValueError("Source allowlist mismatch: unexpected=" + repr(sorted(eligible-allowed)) +
                         "; missing=" + repr(sorted(allowed-eligible)))
    records = []
    findings = []
    for name, data in sorted(blobs.items()):
        findings.extend({"path": name, "category": category} for category in scan(name, data))
        records.append({"path": name, "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    if findings:
        raise ValueError("Sensitive/source audit findings: " + json.dumps(findings))
    return {"result": "PASS", "scope": mode, "files": records,
            "limits": "Pattern/path review and exact allowlist; not proof against every possible secret"}


def audit_history():
    allowed = set(json.loads((ROOT / "release/source-files.json").read_text())["files"])
    seen = set()
    for commit in git("rev-list", "--all").decode().splitlines():
        for item in git("ls-tree", "-r", "-z", commit).split(b"\0"):
            if not item:
                continue
            metadata, name = item.decode().split("\t", 1)
            mode, kind, oid = metadata.split()
            if name not in allowed or mode not in ("100644", "100755") or kind != "blob":
                raise ValueError("Disallowed historical entry: " + name)
            if oid not in seen:
                findings = scan(name, git("cat-file", "blob", oid))
                if findings:
                    raise ValueError("Historical source finding: " + name + ": " + repr(findings))
                seen.add(oid)
    return {"result": "PASS", "historical_blobs_reviewed": len(seen)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--worktree", action="store_true")
    group.add_argument("--index", action="store_true")
    group.add_argument("--tree")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        report = audit("tree" if args.tree else "index" if args.index else "worktree", args.tree)
        if args.history:
            report["history"] = audit_history()
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"result": report["result"], "source_files": len(report["files"]), "scope": report["scope"]}))
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(str(exc))
        raise SystemExit(1)
