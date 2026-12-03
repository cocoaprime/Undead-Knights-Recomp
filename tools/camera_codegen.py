# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in normal-camera hooks; original signatures stay in private title evidence.

Runs inside the maintained generator before chunk partitioning, never edits its
outputs. Only the reviewed scalar hooks below can be emitted, never contract C.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct


def cache_options(environment) -> dict:
    contract = environment.get("UK_CAMERA_CONTRACT")
    if not contract:
        return {}
    return {"uk_camera_epoch": "normal-camera-v1",
            "uk_camera_contract_sha256": hashlib.sha256(Path(contract).read_bytes()).hexdigest(),
            "uk_camera_generator_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}


def singleton_address(image: bytes, base: int, pc: int) -> int:
    if type(pc) is not int or pc % 4 or not base <= pc <= base+len(image)-12:
        raise ValueError("Controller singleton getter span invalid")
    lui, jump, load = struct.unpack_from("<III", image, pc-base)
    reg = (lui >> 16) & 31
    if (lui >> 26 != 15 or not reg or jump != (31 << 21 | 8)
            or load >> 26 != 35 or (load >> 21) & 31 != reg or (load >> 16) & 31 != 2):
        raise ValueError("Controller singleton getter is not the verified LUI/return/load form")
    address = ((lui & 65535) << 16) + struct.unpack("<h", struct.pack("<H", load & 65535))[0]
    if address % 4 or not base <= address <= base+len(image)-4:
        raise ValueError("Controller singleton cell outside original image")
    return address


def validate_contract(contract: dict, executable: bytes, image: bytes, base: int) -> dict:
    if (not isinstance(contract, dict)
            or contract.get("format") != "undead-knights-normal-camera-v1"
            or contract.get("elf_sha256") != hashlib.sha256(executable).hexdigest()
            or contract.get("image_sha256") != hashlib.sha256(image).hexdigest()
            or type(contract.get("image_base")) is not int or contract["image_base"] != base):
        raise ValueError("Camera contract executable/image identity mismatch")
    entry, end = contract.get("entry"), contract.get("end")
    if (type(entry) is not int or type(end) is not int or entry % 4 or end % 4
            or not base <= entry < end <= base + len(image)
            or contract.get("span_sha256") != hashlib.sha256(image[entry-base:end-base]).hexdigest()):
        raise ValueError("Camera contract original function span mismatch")
    sites = contract.get("sites")
    if not isinstance(sites, list) or len(sites) != 13:
        raise ValueError("Camera contract requires begin, eight queries and four native deltas")
    roles, seen = [], set()
    for site in sites:
        if not isinstance(site, dict):
            raise ValueError("Invalid camera site")
        pc, word, role = site.get("pc"), site.get("word"), site.get("role")
        if (type(pc) is not int or type(word) is not int or pc % 4 or not entry <= pc < end
                or pc in seen or not 0 <= word <= 0xFFFFFFFF
                or struct.unpack_from("<I", image, pc-base)[0] != word):
            raise ValueError("Camera site instruction mismatch or duplicate")
        if role == "begin":
            if pc != entry: raise ValueError("Camera scope must begin at its original entry")
        elif role == "query":
            if type(site.get("mask")) is not int or site["mask"] not in (0x10,0x20,0x40,0x80):
                raise ValueError("Camera query requires one original direction")
        elif role == "scale":
            if type(site.get("horizontal")) is not bool:
                raise ValueError("Camera delta requires its verified axis")
        else:
            raise ValueError("Unknown camera hook role")
        seen.add(pc); roles.append(role)
    if roles.count("begin") != 1 or roles.count("query") != 8 or roles.count("scale") != 4:
        raise ValueError("Incomplete camera ownership contract")
    if sorted(s["mask"] for s in sites if s["role"] == "query") != sorted([0x10,0x20,0x40,0x80]*2):
        raise ValueError("Incomplete camera inversion queries")
    if sum(s["horizontal"] for s in sites if s["role"] == "scale") != 2:
        raise ValueError("Incomplete camera delta axes")
    # Fields are data offsets, not pointers or code. All reads must fit one small
    # original controller object; alignment/overlap are checked independently.
    buttons, blocked, span = (contract.get(k) for k in ("buttons_offset", "blocked_offset", "pad_span"))
    if (any(type(v) is not int for v in (buttons,blocked,span)) or buttons % 4
            or not 0 < span <= 4096 or not 0 <= buttons <= span-4 or not 0 <= blocked < span
            or buttons <= blocked < buttons+4):
        raise ValueError("Camera controller field spans invalid")
    if singleton_address(image, base, contract.get("singleton_getter")) != contract.get("pad_global"):
        raise ValueError("Camera singleton address differs from original getter")
    return contract


def transform(texts: list[str], contract: dict, emitted: set[int], resume_owners: dict) -> list[str]:
    entry = contract["entry"]
    if entry not in emitted or entry in resume_owners:
        raise ValueError("Camera owner must be one ordinary emitted callable")
    head = f"void f_{entry:08x}(CpuState *s) {{"
    owners = [i for i,text in enumerate(texts) if isinstance(text,str) and head in text]
    if len(owners) != 1:
        raise ValueError("Camera owner body missing, ambiguous or unsupported backend")
    index = owners[0]
    text = texts[index]
    # Refuse promotion/resume variants rather than applying stale-register hooks.
    if "_gpr" in text or "sr_state_resume" in text:
        raise ValueError("Camera hooks require ordinary unpromoted C emission")
    for site in contract["sites"]:
        marker = f"sr_begin(s, 0x{site['pc']:08x}u, 0x{site['word']:08x}u);"
        if text.count(marker) != 1:
            raise ValueError("Camera original instruction not emitted exactly once")
        if site["role"] == "begin":
            hook = "uk_camera_title_begin(s); "
        elif site["role"] == "query":
            hook = f"s->r[2] = uk_camera_title_query(s, 0x{site['mask']:x}u); "
        else:
            axis = "true" if site["horizontal"] else "false"
            hook = (f"{{ float _uk_weight = uk_camera_title_weight(s, {axis}); "
                    "if (_uk_weight != 1.0f) s->f[12] *= _uk_weight; } ")
        text = text.replace(marker, hook + marker)
    result = list(texts)
    result[index] = '#include "camera_adapter.h"\n' + text
    return result


def apply_camera_hooks(texts, elf, elf_path, emitted, resume_owners, contract_path):
    if elf.reloc is None:
        raise ValueError("Camera hooks require the original relocated image")
    contract = json.loads(Path(contract_path).read_text(encoding="utf-8"))
    validate_contract(contract, Path(elf_path).read_bytes(), bytes(elf.reloc.mem), elf.reloc.lo)
    return transform(texts, contract, emitted, resume_owners)


def header(contract: dict) -> str:
    digest = hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return ("/* Private original-input-bound build metadata; never publish. */\n"
            f'#define UK_CAMERA_CONTRACT_SHA256 "{digest}"\n'
            f"#define UK_CAMERA_BUTTONS_OFFSET {contract['buttons_offset']}u\n"
            f"#define UK_CAMERA_PAD_GLOBAL {contract['pad_global']}u\n"
            f"#define UK_CAMERA_BLOCK_OFFSET {contract['blocked_offset']}u\n"
            f"#define UK_CAMERA_PAD_SPAN {contract['pad_span']}u\n")
