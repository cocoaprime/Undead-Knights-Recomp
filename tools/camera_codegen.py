# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in camera/guidance hooks; original signatures stay in private title evidence.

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
    return {"uk_camera_epoch": "camera-guidance-v2",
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
            or contract.get("format") not in ("undead-knights-normal-camera-v1", "undead-knights-camera-guidance-v2")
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
    if contract["format"] == "undead-knights-camera-guidance-v2":
        validate_guidance(contract.get("guidance"), image, base)
    return contract


def _word(image, base, pc):
    if type(pc) is not int or pc % 4 or not base <= pc <= base+len(image)-4:
        raise ValueError("Guidance instruction span invalid")
    return struct.unpack_from("<I",image,pc-base)[0]


def _function_span(item, image, base):
    if not isinstance(item,dict): raise ValueError("Guidance function contract missing")
    start,end=item.get("entry"),item.get("end")
    if (type(start) is not int or type(end) is not int or start % 4 or end % 4
            or not base <= start < end <= base+len(image)
            or item.get("span_sha256") != hashlib.sha256(image[start-base:end-base]).hexdigest()):
        raise ValueError("Guidance function identity mismatch")
    return start,end


def _field(image, base, pc, opcode, source, target, limit=4096):
    word=_word(image,base,pc)
    offset=word & 65535
    if (word>>26 != opcode or (word>>21)&31 != source or (word>>16)&31 != target
            or offset >= limit):
        raise ValueError("Guidance original field instruction mismatch")
    return offset


def _returned_field(image,base,pc,opcode,target):
    if _word(image,base,pc) != (31<<21 | 8):
        raise ValueError("Guidance field getter return mismatch")
    return _field(image,base,pc+4,opcode,4,target)


def _call(image,base,pc,target):
    word=_word(image,base,pc)
    if word>>26 != 3 or (((pc+4)&0xF0000000)|((word&0x3FFFFFF)<<2)) != target:
        raise ValueError("Guidance original direct call mismatch")


def validate_guidance(guidance, image, base):
    if not isinstance(guidance,dict): raise ValueError("Guidance ownership contract missing")
    g=guidance
    start,end=_function_span(g.get("callback"),image,base)
    target_start,target_end=_function_span(g.get("target"),image,base)
    if start < target_end and target_start < end:
        raise ValueError("Guidance callable spans overlap")
    call=g.get("target_call")
    if type(call) is not int or not start <= call < end-4:
        raise ValueError("Guidance target call outside owned callback")
    _call(image,base,call,target_start)
    lookup=g.get("provider_lookup")
    if type(lookup) is not int or not start <= lookup <= end-8:
        raise ValueError("Guidance provider lookup outside owned callback")
    vtable=_field(image,base,lookup,35,16,4)  # lw a0,field(s0)
    slot=_field(image,base,lookup+4,9,4,5)    # addiu a1,a0,slot
    right_lookup=g.get("right_lookup")
    if type(right_lookup) is not int or not start <= right_lookup <= end-8:
        raise ValueError("Guidance R lookup outside owned callback")
    if _field(image,base,right_lookup,35,2,4) != vtable:
        raise ValueError("Guidance provider vtable field differs")
    right_slot=_field(image,base,right_lookup+4,9,4,5)
    if vtable % 4 or slot % 8 or right_slot % 8:
        raise ValueError("Guidance vtable alignment invalid")
    getter=g.get("provider_getter")
    provider_offset=_returned_field(image,base,getter,35,2)
    state_offset=_returned_field(image,base,g.get("state_getter"),32,2)
    if provider_offset % 4: raise ValueError("Guidance provider field alignment invalid")
    constructor=g.get("human_constructor")
    lui=_word(image,base,constructor)
    if lui>>26 != 15 or (lui>>16)&31 != 5:
        raise ValueError("Human provider constructor mismatch")
    low=_field(image,base,constructor+4,9,5,5,65536)
    if low & 32768: low-=65536
    table=((lui&65535)<<16)+low
    if _field(image,base,constructor+8,43,17,5) != vtable:
        raise ValueError("Human provider constructor vtable store mismatch")
    right=g.get("right_held")
    right_start,right_end=_function_span(right,image,base)
    if (_word(image,base,table+right_slot)&65535 or
            _word(image,base,table+right_slot+4) != right_start):
        raise ValueError("Human R vtable binding mismatch")
    right_call=right.get("held_call")
    if type(right_call) is not int or not right_start <= right_call < right_end-4:
        raise ValueError("Human R call outside owned method")
    _call(image,base,right_call,g.get("held_getter"))
    immediate_opcode=_word(image,base,right_call+4)>>26
    if immediate_opcode not in (9,13) or _field(image,base,right_call+4,immediate_opcode,0,5) != 0x200:
        raise ValueError("Human guidance method is not logical R")
    sites=g.get("axis_sites")
    if not isinstance(sites,list) or len(sites)!=2:
        raise ValueError("Guidance requires both original horizontal selector reads")
    seen=set()
    for site in sites:
        if not isinstance(site,dict): raise ValueError("Guidance axis site missing")
        pc,word=site.get("pc"),site.get("word")
        if (type(pc) is not int or pc in seen or not target_start <= pc < target_end
                or type(word) is not int or _word(image,base,pc)!=word
                or word>>26 != 17 or (word>>21)&31 !=16 or word&63 !=6
                or (word>>11)&31 !=0 or site.get("axis")!="x"):
            raise ValueError("Guidance analog return consumer mismatch")
        _returned_field(image,base,site.get("getter"),49,0)
        _call(image,base,pc-12,site["getter"])
        seen.add(pc)
    g["derived"]={"vtable_offset":vtable,"provider_slot":slot,"provider_offset":provider_offset,
                  "human_vtable":table,"right_slot":right_slot,"right_held":right_start,
                  "state_offset":state_offset,"actor_span":max(vtable+4,provider_offset+4,state_offset+1)}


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
    if contract.get("guidance"):
        g=contract["guidance"]
        callback=g["callback"]["entry"]
        target=g["target"]["entry"]
        def owner_index(entry):
            head=f"void f_{entry:08x}(CpuState *s) {{"
            matches=[i for i,t in enumerate(result) if isinstance(t,str) and t.count(head)==1]
            if entry not in emitted or entry in resume_owners or len(matches)!=1:
                raise ValueError("Guidance owner missing, ambiguous, resumable or unsupported backend")
            i=matches[0]
            if "_gpr" in result[i] or "sr_state_resume" in result[i]:
                raise ValueError("Guidance hooks require ordinary unpromoted C emission")
            return i,head
        i,head=owner_index(callback)
        body=f"uk_guidance_body_{callback:08x}"
        # Same tail-drain/SP contract as upstream's canonical callable wrapper.
        result[i]='#include "camera_adapter.h"\n'+result[i].replace(head,f"static void {body}(CpuState *s) {{",1)+(
            f"\nvoid f_{callback:08x}(CpuState *s) {{\n"
            "    uint32_t _uk_entry_sp = s->r[29];\n"
            "    UkTitleGuidanceToken _uk_token = uk_camera_title_guidance_enter(s);\n"
            f"    {body}(s);\n"
            "    SR_TAIL_DRAIN(s);\n"
            "    uk_camera_title_guidance_leave(s, _uk_token);\n"
            "    if (s->flow_kind == 0u) s->r[29] = _uk_entry_sp;\n}\n")
        i,_=owner_index(target)
        text=result[i]
        for site in g["axis_sites"]:
            marker=f"sr_begin(s, 0x{site['pc']:08x}u, 0x{site['word']:08x}u);"
            if text.count(marker)!=1: raise ValueError("Guidance analog instruction not emitted exactly once")
            text=text.replace(marker,"{ float _uk_axis; if (uk_camera_title_guidance_axis(s, true, &_uk_axis)) s->f[0] = _uk_axis; } "+marker)
        result[i]='#include "camera_adapter.h"\n'+text
    return result


def apply_camera_hooks(texts, elf, elf_path, emitted, resume_owners, contract_path, *, state_resume=False):
    if state_resume: raise ValueError("Camera/guidance candidate does not support state resume")
    if elf.reloc is None:
        raise ValueError("Camera hooks require the original relocated image")
    contract = json.loads(Path(contract_path).read_text(encoding="utf-8"))
    validate_contract(contract, Path(elf_path).read_bytes(), bytes(elf.reloc.mem), elf.reloc.lo)
    return transform(texts, contract, emitted, resume_owners)


def header(contract: dict) -> str:
    digest = hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    result=("/* Private original-input-bound build metadata; never publish. */\n"
            f'#define UK_CAMERA_CONTRACT_SHA256 "{digest}"\n'
            f"#define UK_CAMERA_BUTTONS_OFFSET {contract['buttons_offset']}u\n"
            f"#define UK_CAMERA_PAD_GLOBAL {contract['pad_global']}u\n"
            f"#define UK_CAMERA_BLOCK_OFFSET {contract['blocked_offset']}u\n"
            f"#define UK_CAMERA_PAD_SPAN {contract['pad_span']}u\n")
    if contract.get("guidance"):
        g=contract["guidance"];d=g["derived"]
        for name,key in (("VTABLE_OFFSET","vtable_offset"),("PROVIDER_SLOT","provider_slot"),
                         ("PROVIDER_OFFSET","provider_offset"),("HUMAN_VTABLE","human_vtable"),
                         ("R_SLOT","right_slot"),("R_HELD","right_held"),
                         ("STATE_OFFSET","state_offset"),("ACTOR_SPAN","actor_span")):
            result+=f"#define UK_GUIDANCE_{name} {d[key]}u\n"
        result+=f"#define UK_GUIDANCE_PROVIDER_GETTER {g['provider_getter']}u\n"
    return result
