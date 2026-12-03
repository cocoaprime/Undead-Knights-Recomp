# SPDX-License-Identifier: GPL-3.0-or-later
"""Build/check a separate opt-in camera/guidance candidate; no release promotion.

The private contract must come from the verified original executable and source
analysis. Neutral right stick preserves original R+left-stick zombie guidance.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import recomp as r
from camera_codegen import header, validate_contract
from input_identity import fingerprint, verify_file, verify_package_assets, verify_package_inputs
from runtime_patches import apply_runtime_patches
from setup_backend import extract_framework

BASE = r.BUILD / "camera-candidate"
FRAMEWORK = BASE / "framework"
CONTRACT = r.ROOT / "local/camera-adapter-sites.json"
OVERLAYS = ("camera_controls.h", "camera_controls.c", "camera_bridge.h", "camera_bridge.c",
            "camera_guidance.h", "camera_guidance.c", "camera_adapter.h", "camera_adapter.c")


def contract_for_input():
    r.require_framework()
    pin = r.pinned_input(r.DEFAULT_ISO)
    sys.path.insert(0, str(r.FRAMEWORK / "tools"))
    from prxload import Prx
    elf = (r.DATA / "titles" / r.DISC_ID / "decrypted/EBOOT.elf").read_bytes()
    base = r.read_json(r.TITLE)["executable"]["base"]
    loaded = Prx(elf, base); loaded.relocate()
    contract = r.read_json(CONTRACT)
    validate_contract(contract, elf, bytes(loaded.mem), base)
    if contract["format"] != "undead-knights-camera-guidance-v2":
        raise ValueError("Prepare the verified original guidance contract before building this candidate")
    return pin, contract


def build():
    pin, contract = contract_for_input()
    lock = r.read_json(r.ROOT / "nakagawa.lock.json")
    if not FRAMEWORK.exists():
        extract_framework(r.BUILD / "installer/cache/nakagawa-source.zip", FRAMEWORK,
                          lock["revision"], lock["archive_sha256"])
    apply_runtime_patches(FRAMEWORK, r.ROOT / "patches")
    # These four files are owned build intermediates. Restage their hash-bound
    # baseline before overlay refresh, so updating a patch does not stack diffs.
    entries = r.read_json(r.ROOT / "patches/camera/manifest.json")["patches"]
    originals = []
    for entry in entries:
        data = (r.FRAMEWORK / entry["source"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["base_sha256"]:
            raise ValueError("Candidate patch baseline changed: " + entry["source"])
        originals.append((FRAMEWORK / entry["source"],data))
    for target,data in originals:
        target.write_bytes(data)
    apply_runtime_patches(FRAMEWORK, r.ROOT / "patches/camera")
    for name in OVERLAYS:
        (FRAMEWORK / "src/rt" / name).write_bytes((r.ROOT / "runtime" / name).read_bytes())
    (FRAMEWORK / "tools/camera_codegen.py").write_bytes((r.ROOT / "tools/camera_codegen.py").read_bytes())
    (FRAMEWORK / "src/rt/uk_camera_sites.h").write_text(header(contract), encoding="utf-8")
    maintained = {name: fingerprint(r.ROOT / "runtime" / name) for name in OVERLAYS}
    generator = fingerprint(r.ROOT / "tools/camera_codegen.py")
    contract_identity = fingerprint(CONTRACT)
    # Separate reproducible build inputs, not a copy of the original disc or saves.
    decrypted = BASE / "data/titles" / r.DISC_ID / "decrypted"
    decrypted.mkdir(parents=True, exist_ok=True)
    for name, identity in pin["plain_files"].items():
        source = r.DATA / "titles" / r.DISC_ID / "decrypted" / name
        verify_file(source, identity, "candidate original module")
        target = decrypted / name
        if not target.exists() or fingerprint(target) != fingerprint(source):
            shutil.copyfile(source, target)
    env = r.environment(BASE / "state")
    env["UK_CAMERA_CONTRACT"] = str(CONTRACT)
    env.pop("UK_CAMERA_TEST", None)
    env["SR_CHEATS"] = "0"
    BASE.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, str(FRAMEWORK / "tools/nk_cli.py"), "bringup", str(r.DEFAULT_ISO),
               "--work-dir", str(BASE / "work"), "--user-data-root", str(BASE / "data"),
               "--report", str(BASE / "build-report.json"), "--launch-timeout", "4", "--capture-rounds", "1"]
    print("Building isolated camera/guidance candidate; original game/release unchanged", flush=True)
    with (BASE / "build.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(command, cwd=FRAMEWORK, env=env, stdout=log, stderr=subprocess.STDOUT)
    report = r.read_json(BASE / "build-report.json")
    if result.returncode and report.get("failure_class") != "LAUNCH_TIMEOUT_PRESENTING":
        raise ValueError("Camera candidate build/startup failed; see build/camera-candidate/build.log")
    package, metadata = check_package(pin)
    if (maintained != {name: fingerprint(r.ROOT / "runtime" / name) for name in OVERLAYS}
            or generator != fingerprint(r.ROOT / "tools/camera_codegen.py")
            or contract_identity != fingerprint(CONTRACT)):
        raise ValueError("Maintained camera inputs changed during compilation; rebuild before recording candidate")
    record = {"format": "undead-knights-camera-guidance-candidate-v2", "scope": "normal camera and scoped original horizontal zombie-guidance selector",
              "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=r.ROOT, text=True).strip(),
              "source_status": subprocess.check_output(["git", "status", "--porcelain"], cwd=r.ROOT, text=True),
              "maintained_sources": maintained, "generator": generator,
              "contract": contract_identity, "framework_revision": lock["revision"],
              "package": fingerprint(package / "package.json"),
              "executable": fingerprint(package / (r.read_json(r.TITLE)["game_name"] + ".exe")),
              "build_returncode": result.returncode, "gameplay": "NOT_RUN"}
    (BASE / "candidate.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    print("Candidate linked and identified. Gameplay remains NOT_RUN. See build/camera-candidate/candidate.json")
    return 0


def check_package(pin):
    package = BASE / "data/packages" / r.DISC_ID
    metadata = r.read_json(package / "package.json")
    sys.path.insert(0, str(FRAMEWORK / "tools"))
    from nk_core.package_cache import source_tree_digest
    expected = metadata["cache"]["key"]["native"]["components"]["runtime_source_digest"]
    if source_tree_digest(FRAMEWORK) != expected:
        raise ValueError("Candidate source changed; rebuild before launching")
    for name in OVERLAYS:
        if (FRAMEWORK / "src/rt" / name).read_bytes() != (r.ROOT / "runtime" / name).read_bytes():
            raise ValueError("Maintained camera source changed; rebuild before launching")
    if (FRAMEWORK / "tools/camera_codegen.py").read_bytes() != (r.ROOT / "tools/camera_codegen.py").read_bytes():
        raise ValueError("Maintained camera generator changed; rebuild before launching")
    for entry in r.read_json(r.ROOT / "patches/camera/manifest.json")["patches"]:
        if fingerprint(FRAMEWORK / entry["source"])["sha256"] != entry["result_sha256"]:
            raise ValueError("Candidate overlay changed; rebuild before launching")
    verify_package_inputs(metadata, pin)
    verify_package_assets(package, metadata)
    return package, metadata


def launch(smoke=False, *, original_controls=False, profile_controls=False):
    pin, contract = contract_for_input()
    package, metadata = check_package(pin)
    if (FRAMEWORK / "src/rt/uk_camera_sites.h").read_text(encoding="utf-8") != header(contract):
        raise ValueError("Candidate contract changed; rebuild before launching")
    command, env, _ = r.launch_plan(r.DEFAULT_ISO)
    command[0] = str(package / Path(command[0]).name)
    command[2] = str(package / Path(command[2]).name)
    # Leave release/baseline saves and settings untouched. No installer promotion.
    state = r.ROOT / "local/test-profiles" / ("camera-normal-smoke" if smoke else "camera-normal")
    state.mkdir(parents=True, exist_ok=True)
    input_profile = state / "input_profile.json"
    inherited_profile = env.get("NK_INPUT_PROFILE") or env.get("SR_INPUT_PROFILE")
    if inherited_profile and not input_profile.exists():
        inherited = Path(inherited_profile).resolve()
        if inherited.is_file() and inherited.stat().st_size <= 1024*1024:
            shutil.copyfile(inherited,input_profile)
    # SR_USER_DATA_ROOT covers assets/caches, not the input-profile resolver.
    # Explicitly isolate controller remapping too; never edit the default profile.
    env["NK_INPUT_PROFILE"] = str(input_profile)
    for name in tuple(env):
        if (name.startswith("SR_") and name not in {
                "SR_SOURCE_COMMIT","SR_DISC_ID","SR_GAME_TITLE","SR_BOOT_PATH","SR_FPS_CAP","SR_GPU_GE",
                "SR_DATA_REWRITE_GUEST","SR_DATA_REWRITE_STOCK_SHA256","SR_DATA_REWRITE_FILE","SR_DATA_REWRITE_SHA256"}):
            del env[name]
    env.update(UK_CAMERA_TEST="0" if original_controls else "1", UK_CAMERA_TRACE="1", SR_UI_ROOT=str(FRAMEWORK), SR_USER_DATA_ROOT=str(BASE/"data"),
               SR_MODULE_DIR=str(package/"modules"), SR_FONTDIR=str(package/"font"),
               SR_MEMSTICK=str(state/"savedata"), SR_CHEATS="0", SR_ADHOC_ENABLED="0", SR_PERF="1")
    if smoke:
        env.update(SR_VIDEO="offscreen",SR_WINDOW_HIDDEN="1",SR_EXIT_AT_VBLANK="300",
                   SDL_VIDEO_DRIVER="dummy",SDL_VIDEODRIVER="dummy",SDL_AUDIO_DRIVER="dummy",SDL_AUDIODRIVER="dummy")
    from save_profiles import backup_before_launch, save_inventory
    folder = r.ROOT / "local/evidence" / ("camera-controls-" + ("smoke-" if smoke else "play-") +
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    folder.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(CONTRACT,folder/"adapter-contract.json")
    before = save_inventory(state/"savedata")
    if before: backup_before_launch(state/"savedata",folder/"save-before",before)
    probe = None
    if profile_controls and not smoke:
        from controller_input import prepare_probe
        probe_env,probe = prepare_probe(r.ROOT,r.FRAMEWORK,r.DATA/"titles"/r.DISC_ID/"decrypted/EBOOT.elf",
                                       r.read_json(r.TITLE)["executable"]["base"])
        env.update(probe_env)
        (folder/"controller-probe.json").write_text(json.dumps(probe,indent=2)+"\n",encoding="utf-8")
    env.update(SR_PERF_CSV=str(folder/"perf.csv"),SR_PERF_FRAMES=str(folder/"perf-frames.csv"),
               SR_PERF_JSON=str(folder/"perf.json"))
    log_path = folder / "runtime.log"
    record = {"format":"undead-knights-camera-candidate-run-v2", "scope":"original controls comparison" if original_controls else "normal camera and scoped original zombie-guidance selector",
              "test_ids":["CAM-04","CAM-05","CAM-06","CAM-07"],"headless_startup_only":smoke,
              "candidate":r.read_json(BASE/"candidate.json"),"binary":fingerprint(Path(command[0])),
              "image":fingerprint(Path(command[2])),"command":command,
              "settings":{k:v for k,v in env.items() if k.startswith(("SR_","UK_CAMERA_","SDL_")) or k=="NK_INPUT_PROFILE"},
              "started_utc":datetime.now(timezone.utc).isoformat(),"savedata_before":before,
              "original_state_probe":bool(probe),"protocol_status":"NOT_RUN","human_observations":None}
    run_path=folder/"run.json"
    run_path.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    (BASE/"latest-run.json").write_text(json.dumps({"evidence":str(folder)},indent=2)+"\n",encoding="utf-8")
    print(("Original-controls comparison" if original_controls else "Camera + R-guidance TEST candidate; neutral right preserves original left input") + ". Log: " + str(log_path), flush=True)
    returncode = 1
    try:
        with log_path.open("w", encoding="utf-8") as log:
            result = subprocess.run(command, cwd=package, env=env, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=40 if smoke else None, creationflags=subprocess.CREATE_NO_WINDOW)
        returncode = result.returncode
    except (OSError,subprocess.TimeoutExpired) as exc:
        record["failure"] = str(exc)
    record.update(ended_utc=datetime.now(timezone.utc).isoformat(),process_returncode=returncode,
                  savedata_after=save_inventory(state/"savedata"),protocol_status="INCONCLUSIVE")
    run_path.write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    artifacts={p.relative_to(folder).as_posix():fingerprint(p) for p in folder.rglob("*") if p.is_file()}
    (folder/"artifacts.json").write_text(json.dumps(artifacts,indent=2)+"\n",encoding="utf-8")
    return returncode


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build","smoke","play"))
    parser.add_argument("--original-controls", action="store_true", help="Same-binary original-controls comparison")
    parser.add_argument("--profile-controls", action="store_true", help="Optional broad original state probe, separate from targeted guidance logs")
    args=parser.parse_args()
    if args.action!="play" and (args.original_controls or args.profile_controls):
        parser.error("Control comparison/profiling flags require play")
    try:
        return build() if args.action=="build" else launch(args.action=="smoke", original_controls=args.original_controls, profile_controls=args.profile_controls)
    except (ValueError,OSError,subprocess.TimeoutExpired) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
