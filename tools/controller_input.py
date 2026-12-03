# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only controller import/call census from the verified original executable.

Addresses and instruction observations are private evidence, never runtime gates.
This locates direct callers; it does not infer camera ownership or zombie-aim state.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
import sys


def direct_controller_calls(image: bytes, base: int, ranges: list[tuple[int, int]],
                            imports: dict[int, tuple[str, int]], names: dict[int, str]) -> dict:
    if type(base) is not int or base < 0 or base % 4 or base + len(image) > 0x100000000:
        raise ValueError("Invalid controller-census image span")
    controller = {address: {"library": library, "nid": nid, "name": names.get(nid, "unknown")}
                  for address, (library, nid) in imports.items() if library == "sceCtrl"}
    checked = []
    for start, end in sorted(ranges):
        if (type(start) is not int or type(end) is not int or start % 4 or end % 4
                or not base <= start < end <= base + len(image)
                or (checked and start < checked[-1][1])):
            raise ValueError("Invalid or overlapping executable census range")
        checked.append((start, end))
    calls = []
    for start, end in checked:
        for pc in range(start, end, 4):
            word = struct.unpack_from("<I", image, pc - base)[0]
            if word >> 26 not in (2, 3):
                continue
            target = ((pc + 4) & 0xF0000000) | ((word & 0x03FFFFFF) << 2)
            if target not in controller:
                continue
            if len(calls) >= 4096:
                raise ValueError("Controller-census observation bound exceeded")
            calls.append({"pc": pc, "word": word, "target": target,
                          "transfer": "call" if word >> 26 == 3 else "tail-jump",
                          "import": controller[target],
                          "context": [{"pc": addr, "word": struct.unpack_from("<I", image, addr - base)[0]}
                                      for addr in range(max(start, pc - 48), min(end, pc + 64), 4)]})
    return {"imports": [{"stub": address, **item} for address, item in sorted(controller.items())],
            "executable_ranges": checked, "calls": calls}


def inspect(root: Path, framework: Path, elf_path: Path, base: int, input_pin: Path) -> dict:
    sys.path.insert(0, str(framework / "tools"))
    from analyze import Elf
    from imports import parse_imports

    elf_bytes = elf_path.read_bytes()
    elf = Elf(elf_bytes, base=base)
    if elf.reloc is None:
        raise ValueError("Controller inspection requires the original relocated title image")
    image = bytes(elf.reloc.mem)
    imports = parse_imports(elf)
    names = {int(nid, 16): name for nid, name in re.findall(
        r'\{0x([0-9a-f]+)u, "([^"]+)"\}',
        (framework / "src/rt/nid_names.h").read_text(encoding="utf-8"))}
    ranges = [(segment["vaddr"], segment["vaddr"] + segment["filesz"])
              for segment in elf.segments if segment["type"] == 1 and segment["flags"] & 1 and segment["filesz"]]
    report = direct_controller_calls(image, elf.reloc.lo, ranges, imports, names)
    report.update(format="undead-knights-controller-census-v1",
                  scope="Read-only original input direct-call discovery; no camera/aim context or runtime gate established",
                  limits="Indirect calls and dataflow/consumer ownership require separate investigation; no gameplay observation",
                  elf_sha256=hashlib.sha256(elf_bytes).hexdigest(),
                  image_sha256=hashlib.sha256(image).hexdigest(), image_base=elf.reloc.lo,
                  input_pin_sha256=hashlib.sha256(input_pin.read_bytes()).hexdigest(),
                  framework_revision=json.loads((root / "nakagawa.lock.json").read_text())["revision"])
    output = root / "local/controller-input-census.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def validate_probe(config: dict, elf_bytes: bytes, image: bytes, base: int) -> dict:
    """Validate a private observation contract; never install a guest hook."""
    if not isinstance(config, dict) or config.get("format") != "undead-knights-controller-probe-v1":
        raise ValueError("Unknown controller probe format")
    if config.get("elf_sha256") != hashlib.sha256(elf_bytes).hexdigest():
        raise ValueError("Controller probe executable identity mismatch")
    if config.get("image_sha256") != hashlib.sha256(image).hexdigest() or config.get("image_base") != base:
        raise ValueError("Controller probe relocated image identity mismatch")
    signatures = config.get("signatures")
    if not isinstance(signatures, list) or not 1 <= len(signatures) <= 32:
        raise ValueError("Controller probe requires bounded original instruction signatures")
    for signature in signatures:
        if not isinstance(signature, dict):
            raise ValueError("Invalid controller probe instruction signature")
        pc, word = signature.get("pc"), signature.get("word")
        if (type(pc) is not int or type(word) is not int or pc % 4
                or not base <= pc <= base + len(image) - 4 or not 0 <= word <= 0xFFFFFFFF
                or struct.unpack_from("<I", image, pc-base)[0] != word):
            raise ValueError("Controller probe instruction signature mismatch")
    context = config.get("store_context", {})
    if (not isinstance(context, dict) or type(context.get("pc")) is not int or context["pc"] not in [s["pc"] for s in signatures]
            or type(context.get("register")) is not int or not 0 <= context["register"] < 32
            or type(context.get("offset")) is not int or not -65536 <= context["offset"] <= 65536
            or context["offset"] % 4 or type(context.get("words")) is not int
            or not 1 <= context["words"] <= 32):
        raise ValueError("Controller probe context must be bounded and instruction-bound")
    return config


def prepare_probe(root: Path, framework: Path, elf_path: Path, base: int) -> tuple[dict, dict]:
    sys.path.insert(0, str(framework / "tools"))
    from prxload import Prx
    config = json.loads((root / "local/camera-probe-sites.json").read_text())
    elf_bytes = elf_path.read_bytes()
    loaded = Prx(elf_bytes, base)
    loaded.relocate()
    validate_probe(config, elf_bytes, bytes(loaded.mem), base)
    context = config["store_context"]
    return {"SR_INLOG": "1", "SR_STORE_CONTEXT_PC": hex(context["pc"]),
            "SR_STORE_CONTEXT_LIMIT": "1024",
            "SR_STORE_CONTEXT_MEM": f"{context['register']},{context['offset']},{context['words']}"}, config
