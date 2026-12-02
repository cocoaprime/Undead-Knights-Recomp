# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare only audited release assets; never publish or copy a generated game."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import zipfile
import audit_release as audit

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def prepare(latest=False):
    report = audit.audit("tree", "HEAD")
    audit.audit_history()
    # Do not label uncommitted or differently built sources with the HEAD hash.
    for item in report["files"]:
        data = (ROOT / item["path"]).read_bytes()
        if not item["path"].endswith(".patch"):
            data = data.replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError("Commit current source before release: " + item["path"])
    commit = audit.git("rev-parse", "HEAD").decode().strip()
    channel = json.loads((ROOT / "installer/channel.json").read_text())
    setup_root = ROOT / "build/installer"
    bundle = json.loads((setup_root / "bundle-audit.json").read_text())
    if bundle["channel"] != channel or sha(setup_root / channel["asset_name"]) != bundle["setup"]["sha256"]:
        raise ValueError("Build the current setup before preparing release assets")
    with zipfile.ZipFile(setup_root / "payload.zip") as payload:
        for entry in bundle["entries"]:
            data = payload.read(entry["path"])
            if hashlib.sha256(data).hexdigest() != entry["sha256"] or len(data) != entry["size_bytes"]:
                raise ValueError("Setup payload entry mismatch: " + entry["path"])
            if entry["path"] in {x["path"] for x in report["files"]}:
                expected = (ROOT / entry["path"]).read_bytes()
                if data != expected:
                    raise ValueError("Rebuild setup from current source: " + entry["path"])
    output = ROOT / "build/release"
    output.mkdir(parents=True, exist_ok=True)
    allowed_assets = {channel["asset_name"], "UndeadKnightsRecomp-source.zip", "bundle-audit.json", "release-manifest.json", "SHA256SUMS"}
    if any(p.name not in allowed_assets for p in output.iterdir()):
        raise ValueError("Unexpected file in release output; review before preparing assets")
    shutil.copyfile(setup_root / channel["asset_name"], output / channel["asset_name"])
    shutil.copyfile(setup_root / "bundle-audit.json", output / "bundle-audit.json")
    with zipfile.ZipFile(output / "UndeadKnightsRecomp-source.zip", "w", zipfile.ZIP_DEFLATED) as source:
        for item in report["files"]:
            source.writestr("UndeadKnightsRecomp-source/" + item["path"], audit.git("show", "HEAD:" + item["path"]))
    manifest = {"format": "undead-knights-release-v1", "version": channel["version"],
                "source_commit": commit, "repository": channel["repository"], "experimental": True,
                "prerelease": not latest, "make_latest": latest,
                "assets": [{"name": p.name, "size_bytes": p.stat().st_size, "sha256": sha(p)}
                           for p in sorted(output.iterdir()) if p.name not in ("SHA256SUMS", "release-manifest.json")]}
    (output / "release-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (output / "SHA256SUMS").write_text("".join(sha(p) + "  " + p.name + "\n" for p in sorted(output.iterdir()) if p.name != "SHA256SUMS"))
    print(json.dumps({"source_commit": commit, "assets": sorted(allowed_assets)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latest", action="store_true",
                        help="Prepare a non-prerelease explicitly designated Latest; experimental scope is unchanged")
    prepare(parser.parse_args().latest)
