# SPDX-License-Identifier: GPL-3.0-or-later
"""Apply reviewed, hash-bound dependency patches without Git or source backups."""

import hashlib
import json
from pathlib import Path, PurePosixPath
import re


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def apply_diff(original: bytes, patch: bytes, relative: str) -> bytes:
    lines = patch.decode("utf-8").splitlines(keepends=True)
    if lines[:2] != [f"--- a/{relative}\n", f"+++ b/{relative}\n"]:
        raise ValueError("Unexpected runtime patch headers")
    source = original.decode("utf-8").splitlines(keepends=True)
    result, cursor, index = [], 0, 2
    while index < len(lines):
        match = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n", lines[index])
        if not match:
            raise ValueError("Malformed runtime patch hunk")
        old_start, old_count, new_start, new_count = match.groups()
        start = int(old_start) - 1
        if start < cursor or start > len(source):
            raise ValueError("Runtime patch hunk is outside source")
        result.extend(source[cursor:start])
        if len(result) != int(new_start) - 1:
            raise ValueError("Runtime patch output position differs")
        cursor, consumed, produced = start, 0, 0
        index += 1
        while index < len(lines) and not lines[index].startswith("@@ "):
            line = lines[index]
            if not line or line[0] not in " +-":
                raise ValueError("Unsupported runtime patch line")
            if line[0] in " -":
                if cursor >= len(source) or source[cursor] != line[1:]:
                    raise ValueError("Runtime patch context differs")
                cursor += 1
                consumed += 1
            if line[0] in " +":
                result.append(line[1:])
                produced += 1
            index += 1
        if (consumed, produced) != (int(old_count or 1), int(new_count or 1)):
            raise ValueError("Runtime patch line counts differ")
    return "".join(result + source[cursor:]).encode("utf-8")


def apply_runtime_patches(framework: Path, patch_root: Path) -> None:
    manifest = json.loads((patch_root / "manifest.json").read_text(encoding="utf-8"))
    pending = []
    for entry in manifest["patches"]:
        relative = PurePosixPath(entry["source"])
        target = (framework / relative).resolve()
        patch = (patch_root / entry["patch"]).resolve()
        if relative.is_absolute() or not target.is_relative_to(framework.resolve()):
            raise ValueError("Runtime patch source escapes dependency")
        if not patch.is_relative_to(patch_root.resolve()):
            raise ValueError("Runtime patch escapes patch directory")
        delta = patch.read_bytes()
        if sha256(delta) != entry["patch_sha256"]:
            raise ValueError("Runtime patch content differs from manifest")
        original = target.read_bytes()
        if sha256(original) == entry["result_sha256"]:
            continue
        if sha256(original) != entry["base_sha256"]:
            raise ValueError(f"Runtime source has unreviewed changes: {relative}")
        updated = apply_diff(original, delta, relative.as_posix())
        if sha256(updated) != entry["result_sha256"]:
            raise ValueError("Runtime patch result differs from manifest")
        pending.append((target, updated))
    # Validate every input before changing any dependency file.
    for target, updated in pending:
        target.write_bytes(updated)
