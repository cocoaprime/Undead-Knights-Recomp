# SPDX-License-Identifier: GPL-3.0-or-later
"""Explicit local installer/reinstall/uninstall exercise using the user's ISO.

Not collected by unittest. Outputs stay inside this workspace. Source media is
read-only; only verified prerequisite DOWNLOAD archives are reused, never SDK
binaries or the developer native package. This is not clean-machine qualification.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from input_identity import fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--reuse-build", action="store_true", help="Retest packaging only against this test's existing verified compilation")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", args.run_id):
        parser.error("Use a lowercase alphanumeric/hyphen evidence ID")
    evidence = ROOT / "local/evidence" / args.run_id
    evidence.mkdir(parents=True, exist_ok=False)
    output = ROOT / "build/installer"
    work = output / "integration-work"
    destination = output / "Installed Game"
    state = output / "integration-state"
    iso = Path(json.loads((ROOT / "local/input-identity.json").read_text())["original_path"])
    before = fingerprint(iso)
    record = {"scope": "developer-PC connected installer; cached verified download archives; no shell registration/UI automation",
              "reuse_previously_verified_compilation": args.reuse_build,
              "iso_before": before, "commands": [], "checks": {}}
    # Previous development-run logs are evidence, not source copies.
    for name in ("integration-build.log", "installed-startup.log"):
        original = output / name
        if original.is_file():
            shutil.move(str(original), evidence / ("initial-" + name))
    if work.exists() and not args.reuse_build:
        assert work.resolve() == ROOT / "build/installer/integration-work"
        assert work.resolve().is_relative_to((ROOT / "build").resolve())
        from setup_backend import no_links
        no_links(work)
        assert json.loads((work / "installer-contract.json").read_text())["format"] == "undead-knights-connected-setup-v1"
        shutil.rmtree(work)  # checked absolute, exclusively owned test-build workspace
    work.mkdir(exist_ok=args.reuse_build)
    with zipfile.ZipFile(output / "payload.zip") as source:
        source.extractall(work)  # locally generated, audited builder output
    state.mkdir(exist_ok=True)
    canary = state / "savedata/installer-test-canary.txt"
    canary.parent.mkdir(exist_ok=True)
    expected_save = b"preserve this synthetic save on reinstall and uninstall"
    if canary.exists() and canary.read_bytes() != expected_save:
        raise ValueError("Refusing to overwrite an existing test save canary")
    if not canary.exists():
        canary.write_bytes(expected_save)
    preferences = state / "settings.json"
    settings = json.loads(preferences.read_text()) if preferences.exists() else {}
    settings["integration_test_setting"] = "retain"
    preferences.write_text(json.dumps(settings))
    save_before = fingerprint(canary)

    def run(command, name, timeout=1200):
        record["commands"].append(command)
        with (evidence / name).open("w", encoding="utf-8") as stream:
            result = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                    timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        record["checks"][name] = {"exit_code": result.returncode}
        if result.returncode != 0:
            raise ValueError("Integration check failed: " + name)

    python = str(work / "bootstrap/python/python.exe")
    worker = str(work / "tools/setup_backend.py")
    try:
        if args.reuse_build:
            code = '''import setup_backend as s,recomp as r,subprocess,uuid
from pathlib import Path
iso,destination,state=map(Path,__import__('sys').argv[1:])
r.require_framework();r.pinned_input(iso)
destination=s.validate_destination(destination,r.ROOT,state,iso)
contract=s.read_json(r.ROOT/'installer-contract.json')
with s.exclusive(state/'install.lock'),s.exclusive(state/'game.lock'):
 s.recover(destination,state)
 token=uuid.uuid4().hex
 stage=s.stage_application(destination,state,iso,contract,token,False)
 subprocess.run([str(stage/'bootstrap/python/python.exe'),'-B',str(stage/'tools/setup_backend.py'),'verify','--root',str(stage)],check=True)
 s.promote(stage,destination,state,token)
'''
            run([python,"-B","-c",code,str(iso),str(destination),str(state)], "restage.log")
        else:
            run([python, "-B", worker, "install", "--iso", str(iso), "--destination", str(destination),
                 "--state-root", str(state), "--download-cache", str(ROOT / "build/data/prerequisites/downloads")], "reinstall.log")
        shutil.copyfile(work / "build/bringup-report.json", evidence / "bringup-report.json")
        installed_python = str(destination / "bootstrap/python/python.exe")
        run([installed_python, "-B", str(destination / "tools/setup_backend.py"), "verify", "--root", str(destination)], "relocated-verify.log", 60)
        assert fingerprint(canary) == save_before
        assert json.loads(preferences.read_text())["integration_test_setting"] == "retain"
        assert not (destination / "build/data/prerequisites").exists()
        package = json.loads((destination / "build/data/packages/ULUS10453/package.json").read_text())
        narration = json.loads((destination / "build/data/title-patches/ULUS10453/narration-sync.json").read_text())
        record["package_executable"] = package["executable"]
        record["narration_sha256"] = narration["sha256"]
        code = '''import os,subprocess,json
from pathlib import Path
import recomp as r
marker=r.read_json(r.ROOT/'installation.json')
command,env,package=r.launch_plan(Path('Z:/unavailable-original.iso'),state_root=Path(marker['state_root']),inspect_input=False,installed_assets=True)
assert 'PSP_ISO' not in env
assert env['SR_MEMSTICK']==str(Path(marker['state_root'])/'savedata')
assert env['SR_USER_DATA_ROOT']==marker['state_root']
env.update(SR_VIDEO='offscreen',SR_WINDOW_HIDDEN='1',SR_PRESENT_TRACE='1',SDL_VIDEO_DRIVER='dummy',SDL_VIDEODRIVER='dummy',SDL_AUDIO_DRIVER='dummy',SDL_AUDIODRIVER='dummy',SR_EXIT_AT_VBLANK='240')
env['PATH']=str(Path(os.environ['WINDIR'])/'System32')
raise SystemExit(subprocess.run(command,cwd=package,env=env,timeout=40,creationflags=subprocess.CREATE_NO_WINDOW).returncode)
'''
        run([installed_python, "-B", "-c", code], "installed-startup.log", 60)
        unknown = destination / "uninstall-user-file.txt"
        unknown.write_text("preserve unknown user files")
        run([python, "-B", worker, "uninstall", "--root", str(destination), "--state-root", str(state)], "uninstall.log", 60)
        assert not (destination / "UndeadKnights.exe").exists()
        assert unknown.read_text() == "preserve unknown user files"
        assert fingerprint(canary) == save_before
        assert json.loads(preferences.read_text())["integration_test_setting"] == "retain"
        assert fingerprint(iso) == before
        record["checks"].update(save_preserved=True, settings_preserved=True, unknown_file_preserved=True,
                                iso_unchanged=True, installed_sdk_absent=True)
        unknown.unlink()
        destination.rmdir()  # succeeds only when no unowned file remains
        record["result"] = "PASS"
    except BaseException as exc:
        record["result"] = "FAIL"
        record["error"] = str(exc)
        raise
    finally:
        (evidence / "result.json").write_text(json.dumps(record, indent=2) + "\n")
        index = {"artifacts": [{"path": item.name, **fingerprint(item)} for item in sorted(evidence.iterdir()) if item.is_file()]}
        (evidence / "artifacts.json").write_text(json.dumps(index, indent=2) + "\n")
    print(json.dumps({"result": record["result"], "evidence": str(evidence)}))


if __name__ == "__main__":
    main()
