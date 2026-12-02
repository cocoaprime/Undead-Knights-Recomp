# SPDX-License-Identifier: GPL-3.0-or-later
"""Installer worker: verified local compilation and recoverable promotion.

The graphical setup owns the worker's Windows job (cancellation kills only its
process tree). This module never downloads game data or changes the input ISO.
Application payload and external per-user saves/settings have separate roots.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
sys.dont_write_bytecode = True  # embedded ._pth mode ignores PYTHONDONTWRITEBYTECODE
import time
import uuid
import zipfile

APP_ID = "UndeadKnightsRecomp"
ROOT = Path(__file__).resolve().parents[1]
MARKER = "installation.json"


def event(phase: str, message: str, percent: int) -> None:
    print("UK_SETUP_EVENT " + json.dumps({"phase": phase, "message": message,
                                         "percent": percent}), flush=True)


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Expected an object in " + path.name)
    return value


def atomic_json(path: Path, data: dict) -> None:
    no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    no_links(temporary)
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def digest(path: Path) -> str:
    from input_identity import fingerprint
    return fingerprint(path)["sha256"]


def no_links(path: Path) -> None:
    for part in (path, *path.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("Installation paths must not traverse links or junctions")


def relative_file(root: Path, name: str) -> Path:
    if not isinstance(name, str) or "\\" in name or ":" in name:
        raise ValueError("Invalid owned file path")
    parts = PurePosixPath(name)
    if not name or parts.is_absolute() or ".." in parts.parts or "." == name:
        raise ValueError("Owned path escaped application folder")
    path = root.joinpath(*parts.parts)
    no_links(path)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("Owned path escaped application folder")
    return path


@contextmanager
def exclusive(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    no_links(path)
    stream = path.open("a+b")
    try:
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        import msvcrt
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ValueError("Close the game or other setup window, then retry") from exc
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        stream.close()


def validate_destination(destination: Path, workspace: Path, state: Path, iso: Path) -> Path:
    no_links(destination)
    destination, workspace, state, iso = (p.resolve() for p in (destination, workspace, state, iso))
    if (destination == Path(destination.anchor) or destination == Path.home().resolve() or
            destination == workspace or workspace.is_relative_to(destination) or
            destination.is_relative_to(workspace) or iso.is_relative_to(destination) or
            state.is_relative_to(destination) or destination.is_relative_to(state)):
        raise ValueError("Choose a dedicated application folder separate from the ISO, setup workspace and saves")
    if destination.exists() and not destination.is_dir():
        raise ValueError("The installation destination is not a directory")
    if destination.is_dir() and any(destination.iterdir()):
        marker = destination / MARKER
        if not marker.is_file() or read_json(marker).get("app_id") != APP_ID:
            raise ValueError("Choose an empty folder or an existing Undead Knights installation")
        for name in read_json(marker).get("owned_files", []):
            relative_file(destination, name)
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination


def extract_framework(archive: Path, target: Path, revision: str, expected_sha: str) -> None:
    if digest(archive) != expected_sha:
        raise ValueError("Framework source archive hash mismatch")
    if target.exists():
        raise ValueError("Framework extraction requires a fresh setup workspace")
    target.mkdir(parents=True)
    with zipfile.ZipFile(archive) as source:
        roots = {PurePosixPath(info.filename).parts[0] for info in source.infolist() if info.filename}
        if len(roots) != 1 or next(iter(roots)).lower() != ("Nakagawa-Recomp-" + revision).lower():
            raise ValueError("Unexpected framework source archive root")
        if sum(info.file_size for info in source.infolist()) > 2 * 1024**3:
            raise ValueError("Framework archive exceeds its extraction limit")
        seen = set()
        for info in source.infolist():
            parts = PurePosixPath(info.filename)
            if ".." in parts.parts or parts.is_absolute() or "\\" in info.filename or ":" in info.filename:
                raise ValueError("Framework archive path escape")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError("Framework archive contains a symbolic link")
            relative = PurePosixPath(*parts.parts[1:]).as_posix()
            if relative == ".":
                continue
            folded = relative.casefold()
            if folded in seen:
                raise ValueError("Duplicate framework archive path")
            seen.add(folded)
            output = relative_file(target, relative)
            if info.is_dir():
                output.mkdir(parents=True, exist_ok=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                with source.open(info) as reader, output.open("xb") as writer:
                    shutil.copyfileobj(reader, writer)


def copy_tree(source: Path, target: Path, *, exclude=()) -> None:
    no_links(source)
    for parent, directories, files in os.walk(source, followlinks=False):
        directories[:] = [x for x in directories if x not in exclude and x != "__pycache__"]
        relative = Path(parent).relative_to(source)
        for directory in directories:
            no_links(Path(parent) / directory)
        for name in files:
            if name in exclude or name.endswith((".pyc", ".pyo")):
                continue
            item = Path(parent) / name
            no_links(item)
            output = target / relative / name
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, output)


def journal_path(state: Path, destination: Path) -> Path:
    key = hashlib.sha256(str(destination.resolve()).casefold().encode()).hexdigest()[:20]
    return state / "transactions" / (key + ".json")


def transaction_paths(destination: Path, token: str) -> tuple[Path, Path]:
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise ValueError("Invalid installation transaction identifier")
    return (destination.parent / (".uk-setup-" + token + ".stage"),
            destination.parent / (".uk-setup-" + token + ".previous"))


def remove_temporary(path: Path, destination: Path, token: str) -> None:
    allowed = transaction_paths(destination, token)
    if path not in allowed or path.parent.resolve() != destination.parent.resolve():
        raise ValueError("Refusing cleanup outside this installation transaction")
    no_links(path)
    owner = path / ".setup-owner.json"
    if not owner.is_file() or read_json(owner).get("token") != token:
        raise ValueError("Refusing cleanup of an unowned staging folder")
    # No source/input path is accepted here; the exact absolute transaction
    # sibling and its ownership token have both been checked before recursion.
    shutil.rmtree(path)


def remove_owned_install(path: Path) -> list[str]:
    no_links(path)
    marker = read_json(path / MARKER)
    if marker.get("app_id") != APP_ID:
        raise ValueError("Refusing to remove an unrecognized installation")
    names = marker.get("owned_files")
    if not isinstance(names, list):
        raise ValueError("Installation owned-file manifest is invalid")
    files = [relative_file(path, name) for name in names]  # validate the entire plan first
    for item in files:
        if item.is_file():
            item.unlink()
    (path / MARKER).unlink()
    directories = []
    for parent, children, _ in os.walk(path, followlinks=False):
        children[:] = [child for child in children if not (Path(parent) / child).is_symlink()
                       and not (Path(parent) / child).is_junction()]
        for child in children:
            directory = Path(parent) / child
            if directory.is_symlink() or directory.is_junction():
                continue  # preserve unknown user links without traversing them
            directories.append(directory)
    directories.sort(key=lambda x: len(x.parts), reverse=True)
    for directory in directories:
        no_links(directory)
        try:
            directory.rmdir()
        except OSError:
            pass  # only a non-empty user folder is retained; files are never guessed
    remaining = [x.relative_to(path).as_posix() for x in path.iterdir()]
    if not remaining:
        path.rmdir()
    return remaining


def recover(destination: Path, state: Path) -> None:
    journal = journal_path(state, destination)
    if not journal.exists():
        return
    record = read_json(journal)
    if record.get("destination") != str(destination.resolve()):
        raise ValueError("Installation journal destination mismatch")
    token = record["token"]
    stage, previous = transaction_paths(destination, token)
    if not destination.exists() and previous.exists():
        if read_json(previous / MARKER).get("app_id") != APP_ID:
            raise ValueError("Recovery copy is not an owned installation")
        no_links(previous)
        os.replace(previous, destination)
    elif previous.exists():
        if not (destination / MARKER).is_file() or read_json(destination / MARKER).get("app_id") != APP_ID:
            raise ValueError("An interrupted update needs manual recovery; previous installation retained")
        remaining = remove_owned_install(previous)
        if remaining:
            event("recovery", "Unrecognized files were preserved in " + str(previous), 0)
    if stage.exists():
        remove_temporary(stage, destination, token)
    journal.unlink()


def promote(stage: Path, destination: Path, state: Path, token: str) -> None:
    expected_stage, previous = transaction_paths(destination, token)
    if stage != expected_stage or read_json(stage / MARKER).get("app_id") != APP_ID:
        raise ValueError("Staged installation failed ownership validation")
    no_links(destination)
    if previous.exists():
        raise ValueError("A recovery folder already exists for this transaction")
    record = {"destination": str(destination.resolve()), "token": token, "phase": "ready"}
    journal = journal_path(state, destination)
    atomic_json(journal, record)
    if destination.exists():
        if any(destination.iterdir()):
            if read_json(destination / MARKER).get("app_id") != APP_ID:
                raise ValueError("Existing destination is not this application's installation")
            os.replace(destination, previous)
        else:
            destination.rmdir()
    try:
        os.replace(stage, destination)
    except BaseException:
        if previous.exists() and not destination.exists():
            os.replace(previous, destination)
        raise
    record["phase"] = "committed"
    atomic_json(journal, record)
    if previous.exists():
        remaining = remove_owned_install(previous)
        if remaining:
            event("recovery", "Unrecognized files were kept in " + str(previous), 99)
    journal.unlink()


def compile_game(iso: Path, contract: dict, cache: Path, cancel: Path | None) -> None:
    import recomp as r
    from input_identity import verify_file

    def check_cancel():
        if cancel is not None and cancel.exists():
            raise ValueError("Installation canceled; existing game and saves are unchanged")

    check_cancel()
    event("source", "Preparing the verified recompilation framework", 8)
    lock = read_json(ROOT / "nakagawa.lock.json")
    extract_framework(ROOT / "bundles/nakagawa-source.zip", r.FRAMEWORK, lock["revision"], lock["archive_sha256"])
    importlib.invalidate_caches()  # embedded Python saw these paths before extraction
    r.require_framework()
    atomic_json(r.FRAMEWORK.parent / ".nakagawa-install.json", {"source_commit": lock["revision"]})
    sys.path.insert(0, str(r.FRAMEWORK / "tools"))
    from nk_core.prereq_fetcher import _install_artifacts
    manifest = read_json(r.FRAMEWORK / "assets/prereq_manifest.json")
    last = [-1]

    def progress(item, received, expected):
        check_cancel()
        percent = int(10 + received * 25 / max(expected, 1))
        if percent != last[0]:
            event("dependencies", "Preparing verified build tools: " + item, min(percent, 35))
            last[0] = percent

    event("dependencies", "Downloading and verifying required build tools", 10)
    _install_artifacts(manifest, r.DATA / "prerequisites", cache, progress=progress,
                       retries=3, allow_http=False,
                       cancelled=lambda: bool(cancel is not None and cancel.exists()), record_each=True)
    check_cancel()
    pin = dict(contract["input_pin"], original_path=str(iso), created_utc=datetime.now(timezone.utc).isoformat())
    atomic_json(r.INPUT_PIN, pin)
    atomic_json(ROOT / "local/narration-sync-sites.json", contract["narration_sites"])
    verify_file(iso, pin["iso"], "selected game image")
    event("compile", "Recompiling Undead Knights with the graphics and runtime patches", 40)
    result = r.bringup(iso, 4, 1)
    report = read_json(r.BUILD / "bringup-report.json")
    if result != 0 and report.get("failure_class") != "LAUNCH_TIMEOUT_PRESENTING":
        raise ValueError("Local compilation/startup failed; existing installation remains usable. See setup log")
    r.pinned_input(iso)
    check_cancel()
    event("narration", "Applying the narration timing correction", 80)
    from narration_sync import prepare
    prepare(ROOT, r.FRAMEWORK, iso, pin)


def stage_application(destination: Path, state: Path, iso: Path, contract: dict,
                      token: str, automatic_updates: bool) -> Path:
    stage, _ = transaction_paths(destination, token)
    stage.mkdir()
    atomic_json(stage / ".setup-owner.json", {"app_id": APP_ID, "token": token})
    # Record ownership before copying large trees. A killed worker can be cleaned
    # on retry without touching the current installation.
    atomic_json(journal_path(state, destination),
                {"destination": str(destination.resolve()), "token": token, "phase": "staging"})
    # Explicit payload roots. No SDK, raw ISO, captures, user saves, downloads,
    # native object cache or generated retail C enters the installed application.
    for name in ("tools", "patches", "titles", "bootstrap", "installer", "release"):
        copy_tree(ROOT / name, stage / name)
    for name in ("LICENSE", "NOTICE.md", "README.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md",
                 "PRIVACY.md", "SECURITY.md", "CHANGELOG.md", "nakagawa.lock.json",
                 "installer-contract.json", "UndeadKnights.exe"):
        shutil.copyfile(ROOT / name, stage / name)
    copy_tree(ROOT / ".cache/source", stage / ".cache/source", exclude=("build", ".git"))
    shutil.copyfile(ROOT / ".cache/.nakagawa-install.json", stage / ".cache/.nakagawa-install.json")
    for name in ("packages/ULUS10453", "titles/ULUS10453/decrypted", "experimental/ULUS10453", "title-patches/ULUS10453"):
        copy_tree(ROOT / "build/data" / name, stage / "build/data" / name)
    for name in ("input-identity.json", "narration-sync-sites.json"):
        output = stage / "local" / name
        output.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "local" / name, output)
    event("assets", "Extracting and verifying game assets from your ISO", 90)
    extract_assets(iso, stage / "build/data/disc-assets", contract["input_pin"])
    owned = sorted(p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file())
    atomic_json(stage / MARKER, {"app_id": APP_ID, "version": contract["channel"]["version"],
                               "install_root": str(destination), "state_root": str(state),
                               "source_iso": str(iso), "automatic_updates": automatic_updates,
                               "owned_files": owned})
    return stage


def extract_assets(iso: Path, target: Path, pin: dict) -> None:
    """Extract original USRDIR files only; never copy the ISO or firmware."""
    from input_identity import verify_file
    from nk_core.iso_inspect import list_iso_directory, _read_iso_extent
    verify_file(iso, pin["iso"], "asset source")
    no_links(target)
    target.mkdir(parents=True, exist_ok=False)
    entries = {}
    seen = set()
    total = 0
    with iso.open("rb") as source:
        def walk(parts, relative):
            nonlocal total
            directory = list_iso_directory(iso, parts, require_final_directory=True)
            if directory is None:
                raise ValueError("Game asset directory missing")
            for entry in directory:
                name = entry.name
                if (name in (".", "..") or any(c in name for c in '/\\:') or
                        name.rstrip(" .") != name or entry.multi_extent):
                    raise ValueError("Unsupported asset path/extent")
                key = "/".join((*relative, name))
                if key.casefold() in seen:
                    raise ValueError("Duplicate asset path")
                seen.add(key.casefold())
                output = relative_file(target, key)
                if entry.is_directory:
                    walk((*parts, name), (*relative, name))
                    continue
                total += entry.size
                if total > pin["iso"]["size_bytes"] or len(entries) > 100000:
                    raise ValueError("Asset extraction exceeds disc bounds")
                output.parent.mkdir(parents=True, exist_ok=True)
                checksum = hashlib.sha256()
                with output.open("xb") as writer:
                    for offset in range(0, entry.size, 1024 * 1024):
                        size = min(1024 * 1024, entry.size - offset)
                        block = _read_iso_extent(source, pin["iso"]["size_bytes"], entry.lba,
                                                 entry.size, offset, size)
                        if len(block) != size:
                            raise ValueError("Truncated asset read")
                        writer.write(block)
                        checksum.update(block)
                entries[key] = {"size_bytes": entry.size, "sha256": checksum.hexdigest()}
        walk(("PSP_GAME", "USRDIR"), ())
    if not entries:
        raise ValueError("No game assets extracted")
    verify_file(iso, pin["iso"], "asset source after extraction")
    atomic_json(target.parent / "disc-assets.json", {"format": "undead-knights-assets-v1",
                                                    "iso": pin["iso"], "files": entries})


def verify_application(root: Path) -> dict:
    if root.resolve() != ROOT:
        raise ValueError("Verify must run using the installation's own worker")
    marker = read_json(root / MARKER)
    if marker.get("app_id") != APP_ID:
        raise ValueError("Installed application identity is invalid")
    for name in ("savedata", "tmp", "settings.json", "logs"):
        no_links(Path(marker["state_root"]) / name)
    # This entry is executed by the staged/installed copy's own embedded Python.
    import recomp as r
    command, env, package = r.launch_plan(Path(marker["source_iso"]),
                                         state_root=Path(marker["state_root"]), inspect_input=False,
                                         installed_assets=True)
    return {"executable": command[0], "package": str(package),
            "narration_corrected": "SR_DATA_REWRITE_GUEST" in env}


def install(iso: Path, destination: Path, state: Path, cache: Path,
            automatic_updates: bool, cancel: Path | None = None) -> None:
    contract = read_json(ROOT / "installer-contract.json")
    from input_identity import verify_file
    verify_file(iso, contract["input_pin"]["iso"], "selected USA game image")
    destination = validate_destination(destination, ROOT, state, iso)
    no_links(state)
    state.mkdir(parents=True, exist_ok=True)
    with exclusive(state / "install.lock"), exclusive(state / "game.lock"):
        recover(destination, state)
        settings_path = state / "settings.json"
        settings = read_json(settings_path) if settings_path.exists() else {}
        minimum = contract["channel"]["minimum_free_bytes"]
        if any(shutil.disk_usage(path).free < minimum for path in (destination.parent, ROOT)):
            raise ValueError("Not enough free space: setup requires 8 GiB for compilation and staging")
        token = uuid.uuid4().hex
        stage, _ = transaction_paths(destination, token)
        event("validate", "Supported USA game image verified", 5)
        try:
            compile_game(iso, contract, cache, cancel)
            event("stage", "Preparing the installed game and launcher", 88)
            stage_application(destination, state, iso, contract, token, automatic_updates)
            event("verify", "Checking the complete patched installation", 93)
            worker = stage / "bootstrap/python/python.exe"
            command = [str(worker), "-B", str(stage / "tools/setup_backend.py"), "verify", "--root", str(stage)]
            subprocess.run(command, cwd=stage, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
            if cancel is not None and cancel.exists():
                raise ValueError("Installation canceled before replacement; previous installation preserved")
            event("commit", "Installing the verified game", 97)
            promote(stage, destination, state, token)
            settings.update(iso=str(iso), automatic_updates=automatic_updates)
            atomic_json(settings_path, settings)
            event("complete", "Undead Knights installed successfully", 100)
        finally:
            if stage.exists() and not journal_path(state, destination).exists():
                remove_temporary(stage, destination, token)


def play() -> int:
    import recomp as r
    marker = read_json(ROOT / MARKER)
    state = Path(marker["state_root"])
    for name in ("savedata", "tmp", "settings.json", "logs"):
        no_links(state / name)
    settings_path = state / "settings.json"
    settings = read_json(settings_path) if settings_path.exists() else {}
    with exclusive(state / "game.lock"):
        command, env, package = r.launch_plan(Path(settings.get("iso", marker["source_iso"])),
                                             state_root=state, inspect_input=False, installed_assets=True)
        logs = state / "logs"
        no_links(logs / "game.log")
        logs.mkdir(exist_ok=True)
        with (logs / "game.log").open("w", encoding="utf-8") as output:
            return subprocess.run(command, cwd=package, env=env, stdout=output, stderr=subprocess.STDOUT,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode


def uninstall(root: Path, state: Path) -> None:
    no_links(root)
    root = root.resolve()
    no_links(root)
    marker = read_json(root / MARKER)
    if (marker.get("app_id") != APP_ID or Path(marker["install_root"]).resolve() != root or
            Path(marker["state_root"]).resolve() != state.resolve() or state.resolve().is_relative_to(root)):
        raise ValueError("Uninstall ownership/path validation failed")
    with exclusive(state / "install.lock"), exclusive(state / "game.lock"):
        remaining = remove_owned_install(root)
        event("complete", "Game removed. Saves, settings and the original ISO were preserved." +
              (" Unrecognized files remain in " + str(root) if remaining else ""), 100)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("install", "verify", "play", "uninstall", "recover"))
    parser.add_argument("--iso", type=Path)
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--state-root", type=Path)
    parser.add_argument("--download-cache", type=Path)
    parser.add_argument("--cancel-file", type=Path)
    parser.add_argument("--automatic-updates", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--start-gate", type=Path)
    args = parser.parse_args()
    try:
        if args.start_gate is not None:
            deadline = time.monotonic() + 15
            while not args.start_gate.is_file():
                if time.monotonic() > deadline:
                    raise ValueError("Setup process isolation did not become ready")
                time.sleep(0.05)
            args.start_gate.unlink()
        if args.action == "verify":
            print(json.dumps(verify_application(args.root)), flush=True)
            return 0
        if args.action == "play":
            return play()
        if args.action == "recover":
            if args.destination is None or args.state_root is None:
                parser.error("recover needs --destination and --state-root")
            no_links(args.destination)
            no_links(args.state_root)
            with exclusive(args.state_root / "install.lock"), exclusive(args.state_root / "game.lock"):
                recover(args.destination.resolve(), args.state_root.resolve())
            event("recovery", "Installation recovery completed; saves retained", 0)
            return 0
        if args.action == "uninstall":
            if args.state_root is None:
                parser.error("uninstall needs --state-root")
            uninstall(args.root, args.state_root)
            return 0
        if not all((args.iso, args.destination, args.state_root)):
            parser.error("install needs --iso, --destination and --state-root")
        no_links(args.state_root)
        install(args.iso.resolve(), args.destination.absolute(), args.state_root.resolve(),
                args.download_cache or args.state_root / "download-cache", args.automatic_updates, args.cancel_file)
        return 0
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        event("failed", str(exc), 0)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
