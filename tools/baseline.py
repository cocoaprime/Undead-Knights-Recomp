# SPDX-License-Identifier: GPL-3.0-or-later
"""Private, identified Original-mode captures; these do not certify gameplay."""

from __future__ import annotations

from datetime import datetime, timezone
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

import recomp as r
from input_identity import fingerprint
from save_profiles import backup_before_launch, save_inventory, use_profile, validate_name


def short_windows_path(path: str) -> str:
    import ctypes
    get_short = ctypes.windll.kernel32.GetShortPathNameW
    get_short.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32)
    get_short.restype = ctypes.c_uint32
    output = ctypes.create_unicode_buffer(32768)
    length = get_short(path, output, len(output))
    if not length or length >= len(output) or " " in output.value:
        raise ValueError("Fixture Make recipe requires a short SDK path; this filesystem supplied none")
    return output.value.replace("\\", "/")


def fixture(run_id: str) -> int:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", run_id):
        raise ValueError("Invalid evidence run ID")
    r.require_framework()
    build_root = "build/fixture-" + run_id
    if (r.FRAMEWORK / build_root).exists():
        raise ValueError("Fixture output already exists; use a new evidence ID for a fresh build")
    folder = r.ROOT / "local" / "evidence" / run_id
    folder.mkdir(parents=True, exist_ok=False)
    env = r.environment()
    # The upstream recursive Make recipe loses quotes around SDK -L paths.
    # Its package planner already uses short paths; use the same operational workaround.
    for name in ("SDL3_DIR", "VULKAN_SDK"):
        env[name] = short_windows_path(env[name])
    # Compiler discovery and recursive $(MAKE) also retain their executable paths.
    env["PATH"] = short_windows_path(str(r.DATA / "prerequisites/msys64/ucrt64/bin")) + ";" + env["PATH"].split(";", 1)[1]
    command = [short_windows_path(str(r.DATA / "prerequisites/msys64/ucrt64/bin/mingw32-make.exe")),
               "-j4", "BUILD_ROOT=" + build_root, "PYTHON=" + Path(__import__("sys").executable).as_posix(),
               # Discovery canonicalizes SDL back to a long path; pin the same library
               # directory explicitly so recursive LDFLAGS has no nested quoted path.
               "LDFLAGS=-L" + env["SDL3_DIR"] + "/lib",
               "production-smoke"]
    record = {"run_id": run_id, "test_id": "BASE-01", "scope": "source-owned synthetic production fixture",
              "command": command, "cwd": str(r.FRAMEWORK), "started_utc": utc(),
              "sdk_environment": {name: env[name] for name in ("SDL3_DIR", "VULKAN_SDK")}}
    write_json(folder / "source.json", source_identity())
    write_json(folder / "command.json", record)
    with (folder / "fixture.log").open("w", encoding="utf-8") as output:
        result = subprocess.run(command, cwd=r.FRAMEWORK, env=env, stdout=output,
                                stderr=subprocess.STDOUT, check=False)
    record.update(ended_utc=utc(), process_returncode=result.returncode,
                  fixture_status="PASS" if result.returncode == 0 else "FAIL",
                  log_finality="MAKE_COMPLETED" if result.returncode == 0 else "INCONCLUSIVE: failed Make descendants may still hold the log",
                  full_BASE_01_status="INCONCLUSIVE", milestone_closed=False)
    write_json(folder / "command.json", record)
    write_json(folder / "artifacts.json", {path.name: fingerprint(path)
               for path in folder.iterdir() if path.is_file()})
    print(f"Synthetic production fixture: {record['fixture_status']}; evidence: {folder}")
    return result.returncode


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def source_identity() -> dict:
    def git(*args: str) -> bytes:
        return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=r.ROOT)
    paths = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    sources = {}
    for name in sorted(set(paths.decode("utf-8").split("\0")) - {""}):
        path = r.ROOT / name
        if path.is_file():
            sources[name] = fingerprint(path)
    diff = git("diff", "HEAD", "--binary")
    digest = hashlib.sha256(diff + json.dumps(sources, sort_keys=True).encode()).hexdigest()
    return {
        "head": git("rev-parse", "HEAD").decode().strip(),
        "branch": git("branch", "--show-current").decode().strip(),
        "status": git("status", "--short", "--untracked-files=all").decode(),
        "dirty_diff_and_source_inventory_sha256": digest, "source_files": sources,
        "upstream": r.read_json(r.ROOT / "nakagawa.lock.json"),
    }


def hardware() -> dict:
    command = (
        "[pscustomobject]@{os=(Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber);"
        "cpu=(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors);"
        "gpu=(Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion,CurrentHorizontalResolution,"
        "CurrentVerticalResolution,CurrentRefreshRate);power=(powercfg /getactivescheme)} | ConvertTo-Json -Depth 5"
    )
    result = subprocess.run(["powershell.exe", "-NoProfile", "-Command", command],
                            capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return {"status": "INCONCLUSIVE", "error": result.stderr}
    return {"status": "OBSERVED", "wmi": json.loads(result.stdout),
            "qualification_hardware_approved": False, "active_game_adapter": "NOT_MEASURED",
            "vsync_vrr": "NOT_MEASURED", "display_route": "NOT_CONFIRMED"}


def capture(iso: Path, run_id: str, headless: bool, seconds: int, save_profile: str | None = None,
            *, profile_graphics: bool = False, profile_timing: bool = False,
            profile_dialogue: bool = False, profile_controls: bool = False,
            narration_timing: str = "corrected") -> int:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", run_id):
        raise ValueError("Use a 1..64 character run ID containing letters, digits, dot, underscore or hyphen")
    if save_profile is not None:
        validate_name(save_profile)
    command, env, package = r.launch_plan(iso, narration_timing)
    folder = r.ROOT / "local" / "evidence" / run_id
    if folder.exists():
        raise FileExistsError("Evidence run already exists; choose a new --run-id")
    context = (use_profile(r.ROOT, save_profile, r.read_json(r.INPUT_PIN)) if save_profile is not None
               else nullcontext(folder / "savedata"))
    with context as memstick:
        folder.mkdir(parents=True, exist_ok=False)
        return _capture_run(command, env, package, folder, memstick, run_id, headless, seconds,
                            save_profile, profile_graphics, profile_timing, profile_dialogue, profile_controls)


def _capture_run(command, env, package, folder, memstick, run_id, headless, seconds, save_profile,
                 profile_graphics=False, profile_timing=False, profile_dialogue=False, profile_controls=False):
    # Capture a declared Original-mode environment, without inherited timing/cheat/debug overrides.
    owned = {"SR_SOURCE_COMMIT", "SR_MEMSTICK", "SR_USER_DATA_ROOT", "SR_UI_ROOT", "SR_DISC_ID",
             "SR_GAME_TITLE", "SR_BOOT_PATH", "SR_MODULE_DIR", "SR_FONTDIR", "SR_FPS_CAP", "SR_GPU_GE",
             "SR_DATA_REWRITE_GUEST", "SR_DATA_REWRITE_STOCK_SHA256", "SR_DATA_REWRITE_FILE", "SR_DATA_REWRITE_SHA256"}
    for name in tuple(env):
        if name.startswith("SR_") and name not in owned:
            del env[name]
    memstick.mkdir(parents=True, exist_ok=True)
    before_saves = save_inventory(memstick)
    if save_profile is not None and before_saves:
        backup_before_launch(memstick, folder / "save-before", before_saves)
    env.update({"SR_MEMSTICK": str(memstick), "SR_CHEATS": "0", "SR_ADHOC_ENABLED": "0",
                "SR_PERF": "1", "SR_PERF_CSV": str(folder / "perf.csv"),
                "SR_PERF_FRAMES": str(folder / "perf-frames.csv"),
                "SR_PERF_JSON": str(folder / "perf.json"), "SR_PERF_RUN_ID": run_id})
    if "SR_DATA_REWRITE_GUEST" in env:
        # Retain application audio for the narration repair without the much
        # heavier per-store clock watch/whole-program profiler diagnostics.
        env.update({"SR_AUDIOSTAT": "1", "SR_AUDIODUMP": str(folder / "audio.wav")})
    if profile_timing or profile_dialogue:
        from native_timing import prepare_probe
        probe_env, probe = prepare_probe(
            r.ROOT, r.DATA / "titles" / r.DISC_ID / "decrypted/EBOOT.elf", folder,
            r.read_json(r.TITLE)["executable"]["base"])
        env.update(probe_env)
        if profile_dialogue:
            # Keep dialogue diagnostics light enough to reproduce real pacing:
            # no per-second whole-program profiler dumps or HLE call census.
            for name in ("SR_PROFILE", "SR_PROFILE_DUMP_VBLANKS", "SR_CALLCOUNT", "SR_CALLCOUNT_ALL"):
                env.pop(name, None)
            env.update({"SR_SASLOG": "1", "SR_ATRACLOG": "1"})
        write_json(folder / "timing-probe.json", probe)
    if profile_controls:
        from controller_input import prepare_probe
        probe_env, probe = prepare_probe(
            r.ROOT, r.FRAMEWORK, r.DATA / "titles" / r.DISC_ID / "decrypted/EBOOT.elf",
            r.read_json(r.TITLE)["executable"]["base"])
        env.update(probe_env)
        write_json(folder / "controller-probe.json", probe)
    if profile_graphics:
        # Keep profiling separate from cadence qualification. The fixture is game-derived
        # and remains under ignored local/evidence, for offline production GE replay.
        env.update({"SR_GPU_TIMESTAMPS": "1", "SR_PRESENT_TRACE": "1",
                    "SR_GE_CAPTURE_FRAME": "1800-14400", "SR_GE_CAPTURE_MIN_PRIMS": "1000",
                    "SR_GE_CAPTURE_PATH": str(folder / "busy-frame.ngef"),
                    "SR_GE_CAPTURE_EXIT": "0"})
    if headless:
        env.update({"SR_VIDEO": "offscreen", "SR_WINDOW_HIDDEN": "1", "SR_PRESENT_TRACE": "1",
                    "SDL_VIDEO_DRIVER": "dummy", "SDL_VIDEODRIVER": "dummy",
                    "SDL_AUDIO_DRIVER": "dummy", "SDL_AUDIODRIVER": "dummy",
                    # An explicit display-VBLANK test budget, never a simulation-rate measurement.
                    "SR_EXIT_AT_VBLANK": str(seconds * 60)})
    source = source_identity()
    write_json(folder / "source.json", source)
    write_json(folder / "hardware.json", hardware())
    write_json(folder / "input-identity.json", r.read_json(r.INPUT_PIN))
    package_metadata = r.read_json(package / "package.json")
    write_json(folder / "package.json", package_metadata)
    write_json(folder / "build-report.json", r.read_json(package / "build-report.json"))
    settings = {key: value for key, value in env.items()
                if key.startswith(("SR_", "SDL_")) or key in ("PSP_ISO", "NK_INPUT_PROFILE", "PYTHON", "CC")}
    record = {
        "format": "undead-knights-baseline-evidence-v1", "protocol": "UK-USA-1.0.0",
        "run_id": run_id, "tester": "Codex automated runtime" if headless else "human observation pending",
        "evidence_kind": "real-game runtime integration" if headless else "real-game capture awaiting human route notes",
        "test_ids": (["DISC-01", "DISC-02", "DISC-03", "BASE-04", "CAM-06", "CAM-07"] if profile_controls else
                     ["DISC-01", "DISC-02", "DISC-03", "BASE-01", "BASE-02", "BASE-04"] + (["BASE-03"] if save_profile else [])),
        "route": ("CAM-06 original input/state ownership discovery; no enhancement" if profile_controls else
                  "R0 input-free startup subset" if headless else
                  "R1 graphics diagnostic candidate; enter first level and exercise combat" if profile_graphics else
                  "R5 save/reload candidate; tester must record actual route" if save_profile else
                  "R1 proposed first level; tester must record actual route"),
        "repetition": 1,
        "start_state": ("reusable disposable test profile; see savedata_before" if save_profile else
                        "new empty disposable memory stick; no user's save copied"),
        "save_profile": save_profile, "savedata_before": before_saves,
        "save_backup": "save-before" if save_profile and before_saves else None,
        "input_script": "none" if headless else "manual; actual actions and timestamps must be supplied",
        "timing": "Original", "camera": "Original", "session": "Offline",
        "controller_diagnostics": {"enabled": profile_controls,
                                   "scope": "bounded original state/input observation; no runtime behavior change"},
        "narration_timing": {"mode": "corrected" if "SR_DATA_REWRITE_GUEST" in env else "original",
                             "stock_sha256": env.get("SR_DATA_REWRITE_STOCK_SHA256"),
                             "payload_sha256": env.get("SR_DATA_REWRITE_SHA256"),
                             "scope": "script cadence only; gameplay/audio/movie clocks unchanged"},
        "timing_diagnostics": {"enabled": profile_timing or profile_dialogue,
                               "dialogue_trace": profile_dialogue,
                               "qualification": "clock/audio diagnostics; overhead applies" if profile_timing or profile_dialogue else "none"},
        "resolution": "offscreen PSP framebuffer" if headless else "runtime default; must observe actual window size",
        "internal_scale": "runtime default; no override", "timing_package": "none",
        "graphics_diagnostics": {"enabled": profile_graphics,
                                 "qualification": "diagnostic overhead; not a TIME acceptance run" if profile_graphics else "none",
                                 "fixture_rule": "first submitted frame with at least 1000 primitives during VBLANKs 1800-14400" if profile_graphics else None},
        "command": command, "cwd": str(package), "settings": settings,
        "binary": fingerprint(Path(command[0])), "image": fingerprint(Path(command[2])),
        "input_pin_sha256": fingerprint(r.INPUT_PIN)["sha256"],
        "started_utc": utc(), "started_monotonic_ns": time.perf_counter_ns(),
        "excluded_intervals": [], "human_observations": None,
        "expected": "identified Original startup with telemetry; no gameplay qualification claimed",
        "test_budget_vblanks": seconds * 60 if headless else None,
        "host_timeout_seconds": seconds + 30 if headless else None,
    }
    write_json(folder / "run.json", record)
    print(f"Capture {run_id}: private log and telemetry in {folder}", flush=True)
    timed_out = False
    with (folder / "runtime.log").open("w", encoding="utf-8") as output:
        process = subprocess.Popen(command, cwd=package, env=env, stdout=output,
                                   stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            returncode = process.wait(timeout=seconds + 30 if headless else None)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            returncode = process.wait()
    record.update(ended_utc=utc(), ended_monotonic_ns=time.perf_counter_ns(),
                  process_returncode=returncode, host_timeout=timed_out,
                  protocol_status="INCONCLUSIVE", milestone_closed=False)
    after_saves = save_inventory(memstick)
    record["savedata_after"] = after_saves
    record["save_changes"] = {
        "created": sorted(after_saves.keys() - before_saves.keys()),
        "removed": sorted(before_saves.keys() - after_saves.keys()),
        "modified": sorted(name for name in after_saves.keys() & before_saves.keys()
                           if after_saves[name] != before_saves[name]),
    }
    log = (folder / "runtime.log").read_text(encoding="utf-8", errors="replace")
    record["observed"] = {
        "offscreen_frame_submissions": len(re.findall(r"BOOT_EVENT phase=frame_present backend=offscreen", log)),
        "simulation_ticks": None, "unique_scene_states": None, "os_presented_frames": None,
        "counter_limit": "perf new_frames tracks framebuffer address changes/render-dirty blocks, not game updates or unique motion",
        "qualification_limit": "no unchanged reference, independent OS capture, approved hardware or required repeatable gameplay route",
    }
    if profile_graphics:
        record["observed"]["busy_frame_fixture_written"] = (folder / "busy-frame.ngef").is_file()
    if profile_timing or profile_dialogue:
        from native_timing import summarize_probe
        record["observed"]["timing_probe"] = summarize_probe(folder)
        write_json(folder / "timing-summary.json", record["observed"]["timing_probe"])
    elif "SR_DATA_REWRITE_GUEST" in env:
        from native_timing import summarize_probe
        record["observed"]["narration_audio"] = summarize_probe(folder)["audio"]
    if (folder / "perf-frames.csv").is_file():
        import csv
        with (folder / "perf-frames.csv").open(newline="", encoding="utf-8") as stream:
            record["observed"]["frame_telemetry_rows"] = sum(1 for _ in csv.DictReader(stream))
    write_json(folder / "run.json", record)
    artifacts = {path.relative_to(folder).as_posix(): fingerprint(path)
                 for path in sorted(folder.rglob("*")) if path.is_file()}
    write_json(folder / "artifacts.json", artifacts)
    print("Capture retained. Gameplay and native cadence remain INCONCLUSIVE until route/reference evidence exists.")
    return 1 if timed_out else returncode
