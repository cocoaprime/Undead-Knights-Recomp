# SPDX-License-Identifier: GPL-3.0-or-later
"""Reusable disposable save profiles, isolated from normal saves and old evidence."""

from contextlib import contextmanager
import json
import msvcrt
import os
from pathlib import Path
import re
import shutil

from input_identity import fingerprint


def validate_name(name: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
        raise ValueError("Save profile must be 1..64 lowercase letters, digits, underscores or hyphens")
    if name in {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                *(f"lpt{i}" for i in range(1, 10))}:
        raise ValueError("Reserved Windows save-profile name")
    return name


def reject_link(path: Path) -> None:
    if path.is_symlink() or path.is_junction():
        raise ValueError("Save profile/evidence must not contain links or junctions")


def save_inventory(root: Path) -> dict:
    reject_link(root)
    inventory = {}
    for directory, folders, files in os.walk(root, followlinks=False):
        for name in folders + files:
            reject_link(Path(directory) / name)
        for name in files:
            path = Path(directory) / name
            inventory[path.relative_to(root).as_posix()] = fingerprint(path)
    return inventory


@contextmanager
def use_profile(project: Path, name: str, pin: dict):
    validate_name(name)
    base = project / "local" / "test-profiles"
    folder = base / name
    for path in (project / "local", base, folder):
        reject_link(path)
    if not folder.resolve().is_relative_to(project.resolve()):
        raise ValueError("Save profile escaped the project")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".lock").open("a+b") as lock:
        if lock.seek(0, 2) == 0:
            lock.write(b"\0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError("Save profile is already in use; close its other game session first") from error
        try:
            identity = {"format": "undead-knights-test-profile-v1", "profile": name,
                        "disc": pin["metadata"]["disc_id"], "iso_sha256": pin["iso"]["sha256"]}
            record = folder / "identity.json"
            saves = folder / "savedata"
            reject_link(record)
            if record.exists():
                if json.loads(record.read_text(encoding="utf-8")) != identity:
                    raise ValueError("Save profile belongs to another input; select a different test profile")
            else:
                if saves.exists() and save_inventory(saves):
                    raise ValueError("Refusing to adopt unidentified save files")
                with record.open("x", encoding="utf-8") as stream:
                    json.dump(identity, stream, indent=2)
            reject_link(saves)
            saves.mkdir(exist_ok=True)
            save_inventory(saves)
            yield saves
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def backup_before_launch(saves: Path, destination: Path, inventory: dict) -> None:
    """Retain a known prelaunch copy of disposable test saves only."""
    for name, expected in inventory.items():
        source = saves / name
        reject_link(source)
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as original, target.open("xb") as backup:
            shutil.copyfileobj(original, backup)
        if fingerprint(target) != expected:
            raise ValueError("Test save changed during backup; game was not launched")
