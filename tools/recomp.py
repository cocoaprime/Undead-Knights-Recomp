#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local Undead Knights / Nakagawa workflow. No Git or system installation writes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from urllib.request import urlopen
import zipfile

from input_identity import fingerprint, read_pin, verify_file, verify_input
from input_identity import verify_package_assets, verify_package_inputs
from runtime_patches import apply_runtime_patches

ROOT = Path(__file__).resolve().parents[1]
FRAMEWORK = ROOT / ".cache" / "source"
BUILD = ROOT / "build"
DATA = BUILD / "data"
WORK = BUILD / "bringup"
TITLE = ROOT / "titles" / "ulus10453.json"
DISC_ID = "ULUS10453"
DEFAULT_ISO = ROOT.parent / "Undead-Knights-Recomp-Rom" / "Undead Knights (USA).iso"
INPUT_PIN = ROOT / "local" / "input-identity.json"


def pinned_input(iso: Path) -> dict:
    return verify_input(iso, INPUT_PIN, DATA / "titles" / DISC_ID / "decrypted")


def pin_input(iso: Path) -> int:
    metadata = iso_metadata(iso)
    if INPUT_PIN.exists():
        pinned_input(iso)
        print("Exact input identity already matches; kept local/input-identity.json")
        return 0
    os.environ.update(environment())
    sys.path.insert(0, str(FRAMEWORK / "tools"))
    from nk_core.decrypt_tool import find_or_build_tool
    from nk_core.iso_inspect import _iso_member_sha256
    before = fingerprint(iso)
    tool = find_or_build_tool(FRAMEWORK)
    members = {"EBOOT.elf": "PSP_GAME/SYSDIR/EBOOT.BIN"}
    members.update({item["name"]: item["guest_path"].removeprefix("disc0:/")
                    for item in read_json(TITLE)["modules"]})
    plain_files, source_media = {}, {}
    with tempfile.TemporaryDirectory(prefix="input-check-", dir=BUILD / "tmp") as temporary:
        for name, member in members.items():
            output = Path(temporary) / name
            proc = subprocess.run([str(tool), "disc-member", "--iso", str(iso),
                                   "--member", member, "--out", str(output)],
                                  capture_output=True, text=True, check=False)
            if proc.returncode != 0:
                raise ValueError("Input verification decryption failed: " + proc.stdout + proc.stderr)
            with output.open("rb") as stream:
                if stream.read(4) != b"\x7fELF":
                    raise ValueError("Disc member did not decrypt to ELF: " + name)
            plain_files[name] = fingerprint(output)
            cached = DATA / "titles" / DISC_ID / "decrypted" / name
            if cached.exists():
                verify_file(cached, plain_files[name], "existing decrypted " + name)
            raw_hash = _iso_member_sha256(iso, tuple(member.split("/")))
            if raw_hash is None:
                raise ValueError("Cannot hash original disc member: " + member)
            source_media[member] = raw_hash
    verify_file(iso, before, "image during identity enrollment")
    record = {
        "format": "undead-knights-private-input-v1",
        "created_utc": datetime.now(timezone.utc).isoformat(), "original_path": str(iso),
        "metadata": {key: metadata[key] for key in ("disc_id", "title", "version", "region")},
        "iso": before, "source_media": source_media, "plain_files": plain_files,
        "method": "streamed ISO SHA-256; disc-member decryption independently checked against cache",
    }
    INPUT_PIN.parent.mkdir(parents=True, exist_ok=True)
    with INPUT_PIN.open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2)
        output.write("\n")
    read_pin(INPUT_PIN)
    print("Pinned the supplied image and independently verified its cached executable/modules.")
    print("Private identity: local/input-identity.json (not a gameplay or ownership qualification)")
    return 0


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def environment(state_root: Path | None = None) -> dict[str, str]:
    env = os.environ.copy()
    prefix = DATA / "prerequisites" / "msys64" / "ucrt64"
    env["PATH"] = str(prefix / "bin") + os.pathsep + env.get("PATH", "")
    env["SDL3_DIR"] = str(prefix)
    env["VULKAN_SDK"] = str(prefix)
    env["CC"] = "gcc"
    env["PYTHON"] = Path(sys.executable).as_posix()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["SR_SOURCE_COMMIT"] = read_json(ROOT / "nakagawa.lock.json")["revision"]
    # A source archive must never pick up this project's enclosing Git identity.
    env["GIT_CEILING_DIRECTORIES"] = str(ROOT)
    # Nakagawa's own memory budget can reduce this further.
    env.setdefault("NK_PACKAGE_JOBS", "4")
    temp = state_root / "tmp" if state_root is not None else BUILD / "tmp"
    temp.mkdir(parents=True, exist_ok=True)
    env["TEMP"] = env["TMP"] = str(temp)
    memstick = state_root / "savedata" if state_root is not None else DATA / "savedata"
    memstick.mkdir(parents=True, exist_ok=True)
    env["SR_MEMSTICK"] = str(memstick)
    return env


def run(*args: str | Path, cwd: Path = FRAMEWORK) -> int:
    return subprocess.run(
        [sys.executable, *map(str, args)], cwd=cwd,
        env=environment(), check=False,
    ).returncode


def require_framework() -> None:
    lock = read_json(ROOT / "nakagawa.lock.json")
    if not (FRAMEWORK / "tools" / "nk_cli.py").is_file():
        raise ValueError("Framework missing. Run: python tools/recomp.py setup")
    for relative, expected in lock.get("source_checks", {}).items():
        source = FRAMEWORK / relative
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Pinned framework file differs: {relative}")
    apply_runtime_patches(FRAMEWORK, ROOT / "patches")


def setup() -> int:
    lock = read_json(ROOT / "nakagawa.lock.json")
    if not FRAMEWORK.exists():
        cache = FRAMEWORK.parent
        cache.mkdir(parents=True, exist_ok=True)
        archive = cache / "nakagawa.zip"
        print(f"Downloading Nakagawa {lock['revision']}...", flush=True)
        try:
            with urlopen(lock["archive_url"], timeout=60) as response, archive.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            if hashlib.sha256(archive.read_bytes()).hexdigest() != lock["archive_sha256"]:
                raise ValueError("Pinned framework archive hash mismatch")
            prefix = "Nakagawa-Recomp-" + lock["revision"]
            with zipfile.ZipFile(archive) as package:
                for member in package.infolist():
                    path = PurePosixPath(member.filename)
                    if not path.parts or path.parts[0] != prefix or ".." in path.parts:
                        raise ValueError("Unexpected path in framework archive")
                    target = FRAMEWORK.joinpath(*path.parts[1:]).resolve()
                    if not target.is_relative_to(FRAMEWORK.resolve()):
                        raise ValueError("Framework archive path escaped the cache")
                    if member.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with package.open(member) as source, target.open("wb") as output:
                            while chunk := source.read(1024 * 1024):
                                output.write(chunk)
        finally:
            archive.unlink(missing_ok=True)
    require_framework()
    # Nakagawa's supported source-drop layout records its real dependency origin.
    (FRAMEWORK.parent / ".nakagawa-install.json").write_text(
        json.dumps({"source_commit": lock["revision"]}) + "\n", encoding="utf-8",
    )
    # Run as a module: direct execution shadows stdlib 'types' with nk_core/types.py.
    return run(
        "-m", "tools.nk_core.prereq_fetcher",
        "--manifest", FRAMEWORK / "assets" / "prereq_manifest.json",
        "--data-root", DATA, "--progress-file", BUILD / "prerequisites.log",
    )


def iso_metadata(iso: Path) -> dict:
    require_framework()
    if not iso.is_file():
        raise ValueError(f"ISO missing: {iso}. Supply its location with --iso.")
    proc = subprocess.run(
        [sys.executable, str(FRAMEWORK / "tools" / "nk_cli.py"), "inspect",
         str(iso), "--json", "--user-data-root", str(DATA)],
        cwd=FRAMEWORK, env=environment(), capture_output=True,
        text=True, encoding="utf-8", errors="replace", check=False,
    )
    # 'inspect' returns 2 for an uncatalogued title even when the ISO is readable.
    if proc.returncode not in (0, 2):
        raise ValueError(proc.stderr.strip() or proc.stdout.strip() or "ISO inspection failed")
    metadata = json.loads(proc.stdout)
    if metadata.get("disc_id") != DISC_ID or metadata.get("version") != "1.04":
        raise ValueError("This project expects Undead Knights USA, ULUS10453, revision 1.04")
    (BUILD / "inspection.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    return metadata


def decrypt(iso: Path) -> None:
    compiler = DATA / "prerequisites" / "msys64" / "ucrt64" / "bin" / "gcc.exe"
    if not compiler.is_file():
        raise ValueError("Build tools missing. Run: python tools/recomp.py setup")
    # Use the framework's disc-member boundary, without staging encrypted copies.
    os.environ.update(environment())
    sys.path.insert(0, str(FRAMEWORK / "tools"))
    from nk_core.decrypt_tool import decrypt_disc, find_or_build_tool
    rows = decrypt_disc(iso, DATA, DISC_ID, tool=find_or_build_tool(FRAMEWORK))
    (BUILD / "decryption.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(f"{row['name']}: {row['message']}", flush=True)
    if any(row["status"] != 0 for row in rows):
        raise ValueError("Disc decryption stopped; see build/decryption.json")


def check_title() -> None:
    profile_path = DATA / "experimental" / DISC_ID / "profile.json"
    if not profile_path.is_file():
        raise ValueError("Title profile missing. Run: python tools/recomp.py bringup")
    sys.path.insert(0, str(FRAMEWORK / "tools"))
    from title_manifest import validate_manifest
    expected = validate_manifest(read_json(TITLE))
    actual = validate_manifest(read_json(profile_path)["manifest"])
    if expected != actual:
        raise ValueError("Disc-derived title profile differs from titles/ulus10453.json; review before building")


def bringup(iso: Path, seconds: int, rounds: int) -> int:
    pin = pinned_input(iso)
    iso_metadata(iso)
    if (DATA / "experimental" / DISC_ID / "profile.json").is_file():
        check_title()
    decrypt(iso)
    result = run(
        FRAMEWORK / "tools" / "nk_cli.py", "bringup", iso,
        "--work-dir", WORK, "--user-data-root", DATA,
        "--report", BUILD / "bringup-report.json",
        "--launch-timeout", str(seconds), "--capture-rounds", str(rounds),
    )
    # The CLI derives its own manifest. Compare it with the reviewed baseline;
    # 'plan' uses the checked-in manifest directly for subsequent porting work.
    if (DATA / "experimental" / DISC_ID / "profile.json").is_file():
        check_title()
    package_path = DATA / "packages" / DISC_ID / "package.json"
    if package_path.is_file():
        package_metadata = read_json(package_path)
        check_package_source(package_metadata)
        verify_package_inputs(package_metadata, pin)
        verify_package_assets(package_path.parent, package_metadata)
    return result


def plan() -> int:
    require_framework()
    check_title()
    return run(
        FRAMEWORK / "tools" / "title_codegen_plan.py", TITLE,
        "--game-name", read_json(TITLE)["game_name"],
        "--game-elf", DATA / "titles" / DISC_ID / "decrypted" / "EBOOT.elf",
        "--module-dir", DATA / "titles" / DISC_ID / "decrypted",
        "--build-dir", BUILD / "plan", "--manager-plan",
    )


def status() -> int:
    report_path = BUILD / "bringup-report.json"
    if not report_path.is_file():
        print("No bring-up report yet. Run: python tools/recomp.py bringup")
        return 1
    report = read_json(report_path)
    for name, stage in report["stages"].items():
        print(f"{name}: {stage['status']}")
    print("Run result:", report.get("failure_class") or "none reported")
    print("Presentation:", json.dumps(report.get("presentation", {}), sort_keys=True))
    print("Counts:", json.dumps(report.get("counts", {}), sort_keys=True))
    print("Full report:", report_path)
    return 0


def check_package_source(metadata: dict) -> None:
    actual = metadata.get("runtime", {}).get("source_commit", {}).get("commit")
    if actual != read_json(ROOT / "nakagawa.lock.json")["revision"]:
        raise ValueError("The generated package records another framework revision; rebuild its generated cache")
    sys.path.insert(0, str(FRAMEWORK / "tools"))
    from nk_core.package_cache import source_tree_digest
    expected = metadata["cache"]["key"]["native"]["components"]["runtime_source_digest"]
    if source_tree_digest(FRAMEWORK) != expected:
        raise ValueError("RUNTIME_SOURCE_MISMATCH: rebuild the package from the current runtime before playing")


def launch_plan(iso: Path, narration_timing: str = "corrected", *,
                state_root: Path | None = None, inspect_input: bool = True,
                installed_assets: bool = False) -> tuple[list[str], dict[str, str], Path]:
    require_framework()
    if installed_assets:
        pin = read_pin(INPUT_PIN)
        verify_installed_assets(pin)
    else:
        pin = pinned_input(iso)
    if inspect_input and not installed_assets:
        iso_metadata(iso)
    check_title()
    package = DATA / "packages" / DISC_ID
    if not (package / "package.json").is_file():
        raise ValueError("Windows package missing. Run: python tools/recomp.py bringup")
    metadata = read_json(package / "package.json")
    check_package_source(metadata)
    verify_package_inputs(metadata, pin)
    verify_package_assets(package, metadata)
    executable = (package / metadata["executable"]["path"]).resolve()
    if not executable.is_relative_to(package.resolve()) or not executable.is_file():
        raise ValueError("The package executable is missing or outside the package")
    if hashlib.sha256(executable.read_bytes()).hexdigest() != metadata["executable"]["sha256"]:
        raise ValueError("The package executable differs from its build record")
    image = executable.with_name(executable.stem + "_image.bin")
    if not image.is_file():
        raise ValueError("The package's translated game image is missing")
    env = environment(state_root)
    for name in tuple(env):
        if name.startswith("SR_DATA_REWRITE_"):
            del env[name]
    for name in ("SR_VIDEO", "SR_DATAROOT", "SR_LOOSE_CONTENT_ROOTS", "SR_ACE",
                 "SDL_VIDEO_DRIVER", "SDL_VIDEODRIVER", "SDL_AUDIO_DRIVER", "SDL_AUDIODRIVER"):
        env.pop(name, None)
    memstick = state_root / "savedata" if state_root is not None else DATA / "savedata"
    memstick.mkdir(parents=True, exist_ok=True)
    env.update({
        "PSP_ISO": str(iso), "SR_USER_DATA_ROOT": str(state_root if state_root is not None else DATA),
        "SR_UI_ROOT": str(FRAMEWORK), "SR_DISC_ID": DISC_ID,
        "SR_GAME_TITLE": read_json(TITLE)["display_name"],
        "SR_BOOT_PATH": "disc0:/PSP_GAME/SYSDIR/EBOOT.BIN",
        "SR_MODULE_DIR": str(package / "modules"), "SR_FONTDIR": str(package / "font"),
        "SR_MEMSTICK": str(memstick), "SR_FPS_CAP": "native", "SR_GPU_GE": "1",
    })
    if installed_assets:
        env.pop("PSP_ISO", None)
        env["SR_DATAROOT"] = str(DATA / "disc-assets")
    from narration_sync import launch_environment
    env.update(launch_environment(ROOT, pin, narration_timing))
    base = read_json(TITLE)["executable"]["base"]
    command = [str(executable), "--image", str(image), hex(base),
               metadata["runtime"]["run_entry"], "none", "none", "--sched", "--gui"]
    return command, env, package


def verify_installed_assets(pin: dict) -> None:
    from setup_backend import relative_file
    folder = DATA / "disc-assets"
    record = read_json(DATA / "disc-assets.json")
    if record.get("format") != "undead-knights-assets-v1" or record.get("iso") != pin["iso"]:
        raise ValueError("Installed asset identity mismatch; rerun setup with the original ISO")
    entries = record.get("files")
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Installed asset manifest is empty")
    for name, expected in entries.items():
        try:
            verify_file(relative_file(folder, name), expected, "installed asset " + name)
        except OSError as exc:
            raise ValueError("Installed asset missing/unreadable; rerun setup: " + name) from exc
    for name, expected in pin["plain_files"].items():
        verify_file(relative_file(DATA / "titles" / DISC_ID / "decrypted", name), expected, "decrypted module")


def play(iso: Path, narration_timing: str = "corrected") -> int:
    command, env, package = launch_plan(iso, narration_timing)
    print("Starting Undead Knights. Close its window to exit. Log: build/play.log", flush=True)
    with (BUILD / "play.log").open("w", encoding="utf-8") as log:
        return subprocess.run(command, cwd=package, env=env, stdout=log,
                              stderr=subprocess.STDOUT, check=False,
                              creationflags=subprocess.CREATE_NO_WINDOW).returncode


def inspect_media(iso: Path) -> int:
    """Read original movie clock declarations; never launch or transform media."""
    require_framework()
    pin = pinned_input(iso)
    sys.path.insert(0, str(FRAMEWORK / "tools"))
    from nk_core.iso_inspect import list_iso_directory, _read_iso_extent
    from native_timing import inspect_psmf_timing

    directory = ("PSP_GAME", "USRDIR", "Movie")
    entries = list_iso_directory(iso, directory, require_final_directory=True)
    if entries is None:
        raise ValueError("Original movie directory is unavailable")
    report = {"format": "undead-knights-media-clock-inspection-v1",
              "iso": pin["iso"], "movies": [],
              "scope": "original stream metadata; not live playback or A/V qualification"}
    with iso.open("rb") as stream:
        for entry in entries:
            if entry.is_directory or not entry.name.lower().endswith(".pmf"):
                continue
            if entry.multi_extent or not 4 <= entry.size <= 16 * 1024 * 1024:
                raise ValueError("Movie exceeds the bounded single-extent inspection contract")
            data = _read_iso_extent(stream, pin["iso"]["size_bytes"], entry.lba,
                                    entry.size, 0, entry.size)
            result = inspect_psmf_timing(data)
            report["movies"].append({"member": "/".join((*directory, entry.name)),
                                     "size_bytes": entry.size,
                                     "sha256": hashlib.sha256(data).hexdigest(), **result})
            rates = [item["nominal_frame_rate"] for item in result["timing"]
                     if "nominal_frame_rate" in item]
            print(f"{entry.name}: {result['status']}; declared rates={rates}")
    if not report["movies"]:
        raise ValueError("No original PSMF movies found")
    output = ROOT / "local" / "native-movie-timing.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Metadata retained in local/native-movie-timing.json; game clocks unchanged.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "inspect", "inspect-media", "inspect-input", "prepare-narration", "pin-input", "bringup", "plan", "status", "play", "capture", "fixture"))
    parser.add_argument("--iso", type=Path, default=DEFAULT_ISO)
    parser.add_argument("--seconds", type=int, default=20, choices=range(1, 121), metavar="1..120")
    parser.add_argument("--rounds", type=int, default=1, choices=range(1, 17), metavar="1..16")
    parser.add_argument("--run-id", help="New private evidence identifier for capture; existing runs are never overwritten")
    parser.add_argument("--headless", action="store_true", help="Capture only: bounded input-free offscreen startup sample")
    parser.add_argument("--save-profile", help="Capture only: reuse an isolated disposable profile across launches")
    parser.add_argument("--profile-graphics", action="store_true",
                        help="Capture only: GPU timestamps, present trace and a private busy-frame GE fixture; diagnostic overhead applies")
    parser.add_argument("--profile-timing", action="store_true",
                        help="Capture only: input-bound game clock watches, profiles and private audio WAV; no rate change")
    parser.add_argument("--profile-dialogue", action="store_true",
                        help="Capture only: clock/audio WAV and SAS/ATRAC dialogue trace, without whole-program profiling")
    parser.add_argument("--profile-controls", action="store_true",
                        help="Capture only: input-bound original state/input diagnostics; no camera activation")
    parser.add_argument("--narration-timing", choices=("original", "corrected"), default=None,
                        help="Play/capture only: corrected narration cadence (default), or original for a clean-launch comparison")
    args = parser.parse_args()
    if args.save_profile and args.action != "capture":
        parser.error("--save-profile is available for capture only")
    if args.profile_graphics and args.action != "capture":
        parser.error("--profile-graphics is available for capture only")
    if args.profile_timing and args.action != "capture":
        parser.error("--profile-timing is available for capture only")
    if args.profile_dialogue and args.action != "capture":
        parser.error("--profile-dialogue is available for capture only")
    if args.profile_controls and (args.action != "capture" or args.headless or args.profile_graphics or args.profile_timing or args.profile_dialogue):
        parser.error("--profile-controls requires a separate interactive capture")
    if args.profile_dialogue and args.profile_timing:
        parser.error("Choose --profile-dialogue or --profile-timing for this capture")
    if args.narration_timing and args.action not in ("play", "capture"):
        parser.error("--narration-timing is available for play/capture only")
    if os.name != "nt" or not (3, 14) <= sys.version_info[:2] < (3, 16):
        parser.error("Use Windows x64 with Python 3.14 or 3.15")
    BUILD.mkdir(parents=True, exist_ok=True)
    try:
        if args.action == "setup":
            return setup()
        if args.action == "inspect":
            meta = iso_metadata(args.iso.resolve())
            print(f"{meta['title']} / {meta['disc_id']} / {meta['version']}")
            print("Details: build/inspection.json")
            return 0
        if args.action == "pin-input":
            return pin_input(args.iso.resolve())
        if args.action == "inspect-media":
            return inspect_media(args.iso.resolve())
        if args.action == "inspect-input":
            require_framework()
            pinned_input(args.iso.resolve())
            from controller_input import inspect
            report = inspect(ROOT, FRAMEWORK, DATA / "titles" / DISC_ID / "decrypted/EBOOT.elf",
                             read_json(TITLE)["executable"]["base"], INPUT_PIN)
            print(f"Controller imports: {len(report['imports'])}; direct callers: {len(report['calls'])}.")
            print("Private census: local/controller-input-census.json; camera/aim ownership not yet established.")
            return 0
        if args.action == "prepare-narration":
            require_framework()
            pin = pinned_input(args.iso.resolve())
            sys.path.insert(0, str(FRAMEWORK / "tools"))
            from narration_sync import prepare
            manifest = prepare(ROOT, FRAMEWORK, args.iso.resolve(), pin)
            print(f"Prepared narration correction: {manifest['review']['wait_calls']} waits; original archive size retained.")
            return 0
        if args.action == "bringup":
            return bringup(args.iso.resolve(), args.seconds, args.rounds)
        if args.action == "plan":
            return plan()
        if args.action == "play":
            return play(args.iso.resolve(), args.narration_timing or "corrected")
        if args.action == "capture":
            if not args.run_id:
                parser.error("capture requires --run-id")
            from baseline import capture
            return capture(args.iso.resolve(), args.run_id, args.headless, args.seconds,
                           args.save_profile, profile_graphics=args.profile_graphics,
                           profile_timing=args.profile_timing, profile_dialogue=args.profile_dialogue,
                           profile_controls=args.profile_controls,
                           narration_timing=args.narration_timing or "corrected")
        if args.action == "fixture":
            if not args.run_id:
                parser.error("fixture requires --run-id")
            from baseline import fixture
            return fixture(args.run_id)
        return status()
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as exc:
        print(f"Recompilation stopped: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
