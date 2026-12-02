# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the connected setup from maintained sources and verified public archives.

Never enumerate build/data or .cache/source into a distributable: they contain
locally generated game material and patched development binaries. The framework
input is the untouched public source ZIP, bound to nakagawa.lock.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "build/installer"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download(path, url, expected, size=None):
    if path.exists() and sha(path) == expected and (size is None or path.stat().st_size == size):
        return
    temporary = path.with_suffix(path.suffix + ".partial")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urlopen(url, timeout=60) as source, temporary.open("wb") as target:
            shutil.copyfileobj(source, target)
        if sha(temporary) != expected or (size is not None and temporary.stat().st_size != size):
            raise ValueError("Public dependency archive fingerprint mismatch: " + path.name)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def contract():
    # Public reviewed fingerprints only: building setup never needs private pins,
    # an ISO, game data or access to the maintainer's machine-specific paths.
    value = read(ROOT / "installer/compatibility.json")
    value["channel"] = read(ROOT / "installer/channel.json")
    return value


def build():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    lock = read(ROOT / "nakagawa.lock.json")
    framework = OUTPUT / "cache/nakagawa-source.zip"
    download(framework, lock["archive_url"], lock["archive_sha256"])
    with zipfile.ZipFile(framework) as archive:
        manifest = json.loads(archive.read("Nakagawa-Recomp-" + lock["revision"] + "/assets/prereq_manifest.json"))
    python = next(item for item in manifest["artifacts"] if item["id"] == "cpython-embed-amd64")
    bootstrap = OUTPUT / "cache" / python["filename"]
    cache = ROOT / "build/data/prerequisites/downloads/cpython-embed-amd64" / python["filename"]
    if not bootstrap.exists() and cache.is_file() and sha(cache) == python["sha256"]:
        bootstrap.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cache, bootstrap)  # required distributable dependency archive, not a source backup
    download(bootstrap, python["url"], python["sha256"], python["size_bytes"])
    data = contract()
    contract_path = OUTPUT / "installer-contract.json"
    contract_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    csc = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not csc.is_file():
        raise ValueError("Building setup requires the Windows .NET Framework C# compiler")
    common = [str(csc), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/utf8output", "/codepage:65001",
              "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
              "/reference:System.Web.Extensions.dll", "/reference:System.IO.Compression.dll",
              "/reference:System.IO.Compression.FileSystem.dll", "/win32manifest:" + str(ROOT / "installer/app.manifest"),
              "/resource:" + str(ROOT / "installer/channel.json") + ",channel.json"]
    launcher = OUTPUT / "UndeadKnights.exe"
    subprocess.run([*common, "/define:LAUNCHER", "/out:" + str(launcher), str(ROOT / "installer/Setup.cs")], check=True)
    payload = OUTPUT / "payload.zip"
    entries = []
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        def add(path, name):
            if path.is_symlink() or path.is_junction():
                raise ValueError("Linked source is not eligible for setup")
            bundle.write(path, name)
            entries.append({"path": name, "size_bytes": path.stat().st_size, "sha256": sha(path)})
        # Explicit maintained-source roots and suffixes. No generated game C/data,
        # private docs/settings, dependency tree or developer build can enter.
        for name in read(ROOT / "release/source-files.json")["files"]:
            if name.startswith(("tests/", ".github/")):
                continue
            add(ROOT / name, name)
        add(contract_path, "installer-contract.json")
        add(launcher, "UndeadKnights.exe")
        add(framework, "bundles/nakagawa-source.zip")
        with zipfile.ZipFile(bootstrap) as archive:
            for item in archive.infolist():
                if item.filename.endswith("._pth"):
                    continue
                # Embed archive is pinned; still forbid unsafe member paths.
                path = Path(item.filename)
                if path.is_absolute() or ".." in path.parts or ":" in item.filename or "\\" in item.filename:
                    raise ValueError("Invalid embedded Python archive path")
                content = archive.read(item)
                name = "bootstrap/python/" + item.filename
                bundle.writestr(name, content)
                entries.append({"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
            pth = next(item.filename for item in archive.infolist() if item.filename.endswith("._pth"))
            content = ("python315.zip\n.\n../..\n../../tools\n../../.cache/source\n../../.cache/source/tools\n").encode()
            name = "bootstrap/python/" + pth
            bundle.writestr(name, content)
            entries.append({"path": name, "size_bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    setup = OUTPUT / "UndeadKnightsSetup.exe"
    subprocess.run([*common, "/out:" + str(setup), "/resource:" + str(payload) + ",payload.zip",
                    "/resource:" + str(contract_path) + ",installer-contract.json", str(ROOT / "installer/Setup.cs")], check=True)
    # Manifest is a local audit record. Neither private input paths nor retail
    # code/resources are required to recreate/review the setup packaging boundary.
    audit = {"format": "undead-knights-setup-audit-v1", "channel": data["channel"],
             "framework_revision": lock["revision"], "entries": entries,
             "setup": {"name": setup.name, "size_bytes": setup.stat().st_size, "sha256": sha(setup)}}
    (OUTPUT / "bundle-audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    (OUTPUT / "SHA256SUMS").write_text(sha(setup) + "  " + setup.name + "\n", encoding="ascii")
    print(json.dumps(audit["setup"], indent=2))
    return 0


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    raise SystemExit(build())
