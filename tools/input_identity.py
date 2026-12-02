# SPDX-License-Identifier: GPL-3.0-or-later
"""Exact local input/cache guards. Contains no known game hashes or retail bytes."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def fingerprint(path: Path) -> dict:
    before = path.stat()
    digest = hashlib.sha256()
    length = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            length += len(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or length != after.st_size:
        raise ValueError(f"Input changed while hashing: {path.name}")
    return {"size_bytes": length, "sha256": digest.hexdigest()}


def verify_file(path: Path, expected: dict, label: str) -> None:
    if fingerprint(path) != expected:
        raise ValueError(f"INPUT_IDENTITY_MISMATCH: {label}; original/cache is not the pinned input")


def read_pin(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("Exact input identity missing. Run: python tools/recomp.py pin-input")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict) or record.get("format") != "undead-knights-private-input-v1":
        raise ValueError("Unsupported local input identity format")
    if (not isinstance(record.get("iso"), dict) or not isinstance(record.get("plain_files"), dict) or
            "EBOOT.elf" not in record["plain_files"] or
            any(not isinstance(value, dict) for value in record["plain_files"].values())):
        raise ValueError("Malformed local input identity")
    for item in (record["iso"], *record["plain_files"].values()):
        if (not isinstance(item.get("size_bytes"), int) or item["size_bytes"] <= 0 or
                not isinstance(item.get("sha256"), str) or len(item["sha256"]) != 64 or
                any(char not in "0123456789abcdef" for char in item["sha256"])):
            raise ValueError("Malformed local input fingerprint")
    return record


def verify_input(iso: Path, pin_path: Path, decrypted: Path) -> dict:
    pin = read_pin(pin_path)
    verify_file(iso, pin["iso"], "game image")
    for name, expected in pin["plain_files"].items():
        path = (decrypted / name).resolve()
        if not path.is_relative_to(decrypted.resolve()):
            raise ValueError("Unsafe cached module name")
        if path.exists():
            verify_file(path, expected, f"decrypted {name}")
    return pin


def verify_package_inputs(metadata: dict, pin: dict) -> None:
    expected = {name: value["sha256"] for name, value in pin["plain_files"].items()}
    inputs = metadata["inputs"]
    actual = {"EBOOT.elf": inputs["executable"]["sha256"]}
    actual.update({item["name"]: item["sha256"] for item in inputs["modules"]})
    if actual != expected:
        raise ValueError("INPUT_IDENTITY_MISMATCH: package was built from another executable/module set")


def verify_package_assets(package: Path, metadata: dict) -> None:
    completion = json.loads((package / "completion-manifest.json").read_text(encoding="utf-8"))
    if completion.get("status") != "complete":
        raise ValueError("Package is not marked complete")
    indexed = {item["path"]: item["sha256"] for item in completion["artifacts"]}
    executable = metadata["executable"]["path"]
    required = ["package.json", executable, Path(executable).stem + "_image.bin"]
    required.extend("modules/" + item["name"] for item in metadata["inputs"]["modules"])
    for name in required:
        path = (package / name).resolve()
        if not path.is_relative_to(package.resolve()):
            raise ValueError("Package asset escaped its folder")
        expected = indexed.get(name)
        if expected is None or fingerprint(path)["sha256"] != expected:
            raise ValueError(f"PACKAGE_ASSET_MISMATCH: {name}; rebuild the generated package")
    if indexed[executable] != metadata["executable"]["sha256"]:
        raise ValueError("Package executable records disagree")
