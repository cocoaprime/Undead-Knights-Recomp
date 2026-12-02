# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only, input-bound clock probes for native rendering investigation.

All title addresses and instruction signatures remain in ignored local data.
This configures existing runtime diagnostics; it never patches guest code,
changes a clock, or enables a higher frame rate.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import wave
from fractions import Fraction
import re


class _Bits:
    """Bounded reader for the baseline/main AVC SPS timing prefix only."""

    def __init__(self, data: bytes):
        self.data, self.position = data, 0

    def uint(self, count: int) -> int:
        if self.position + count > len(self.data) * 8:
            raise ValueError("Truncated AVC timing metadata")
        value = 0
        for _ in range(count):
            value = (value << 1) | (self.data[self.position // 8] >>
                                    (7 - self.position % 8) & 1)
            self.position += 1
        return value

    def ue(self) -> int:
        zeros = 0
        while self.uint(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError("Oversized AVC metadata integer")
        return (1 << zeros) - 1 + self.uint(zeros)


def _avc_sps_timing(nal: bytes) -> dict:
    # Deliberately partial, observational parser. Unsupported profiles/field
    # layouts remain unsupported; never infer a movie rate from PES packet rate.
    bits = _Bits(nal[1:].replace(b"\x00\x00\x03", b"\x00\x00"))
    profile = bits.uint(8)
    if profile not in (66, 77, 88):
        return {"status": "UNSUPPORTED", "profile": profile}
    bits.uint(16)  # constraints, level
    if bits.ue() > 31:
        raise ValueError("Invalid AVC sequence parameter set ID")
    bits.ue()  # log2_max_frame_num_minus4
    poc = bits.ue()
    if poc == 0:
        bits.ue()
    elif poc == 1:
        bits.uint(1)
        bits.ue()  # signed offsets have the same encoded length
        bits.ue()
        cycle = bits.ue()
        if cycle > 255:
            raise ValueError("Oversized AVC picture-order cycle")
        for _ in range(cycle):
            bits.ue()
    elif poc != 2:
        raise ValueError("Invalid AVC picture-order type")
    bits.ue()  # reference frames
    bits.uint(1)  # gaps allowed
    bits.ue()  # width in macroblocks
    bits.ue()  # height in map units
    progressive = bits.uint(1)
    if not progressive:
        bits.uint(1)
    bits.uint(1)  # direct_8x8_inference_flag
    if bits.uint(1):  # cropping
        for _ in range(4):
            bits.ue()
    result = {"status": "NOT_OBSERVED", "profile": profile,
              "progressive": bool(progressive)}
    if not bits.uint(1):  # no VUI
        return result
    if bits.uint(1) and bits.uint(8) == 255:  # aspect ratio
        bits.uint(32)
    if bits.uint(1):  # overscan
        bits.uint(1)
    if bits.uint(1):  # video signal type
        bits.uint(4)
        if bits.uint(1):
            bits.uint(24)
    if bits.uint(1):  # chroma location
        bits.ue()
        bits.ue()
    if not bits.uint(1):  # no timing_info
        return result
    tick, scale, fixed = bits.uint(32), bits.uint(32), bits.uint(1)
    if not tick or not scale:
        raise ValueError("Zero AVC clock numerator or denominator")
    rate = Fraction(scale, 2 * tick)
    result.update(status="OBSERVED" if progressive else "UNSUPPORTED",
                  num_units_in_tick=tick, time_scale=scale,
                  fixed_frame_rate=bool(fixed))
    if progressive:
        result["nominal_frame_rate"] = {"numerator": rate.numerator,
                                        "denominator": rate.denominator}
    return result


def inspect_psmf_timing(data: bytes) -> dict:
    """Inspect a bounded PSMF prefix without decoding or altering game/media clocks.

    Reports stream declarations, not actual delivered frames or A/V acceptance.
    A truncated last PES in a prefix is ignored; truncated SPS metadata is INVALID.
    Retail bytes are never included in the result.
    """
    if not 4 <= len(data) <= 16 * 1024 * 1024 or data[:4] != b"PSMF":
        raise ValueError("Expected a PSMF prefix of 4 bytes to 16 MiB")
    payload, cursor, incomplete = bytearray(), 4, False
    while True:
        start = data.find(b"\x00\x00\x01\xe0", cursor)
        if start < 0:
            break
        if start + 9 > len(data):
            incomplete = True
            break
        size = int.from_bytes(data[start + 4:start + 6], "big")
        end = start + 6 + size
        header_end = start + 9 + data[start + 8]
        if not size or header_end > end or data[start + 6] & 0xC0 != 0x80:
            raise ValueError("Unsupported or invalid video PES packet")
        if end > len(data):
            incomplete = True
            break
        payload.extend(data[header_end:end])
        cursor = end
    observations, sps_count = [], 0
    for nal in re.split(b"\x00\x00\x00?\x01", bytes(payload))[1:]:
        if not nal or nal[0] & 31 != 7:
            continue
        sps_count += 1
        try:
            timing = _avc_sps_timing(nal)
        except ValueError as exc:
            timing = {"status": "INVALID", "reason": str(exc)}
        if timing not in observations:
            observations.append(timing)
    statuses = {item["status"] for item in observations}
    status = ("INVALID" if "INVALID" in statuses else
              "MIXED" if len(observations) > 1 else
              next(iter(statuses)) if statuses else "NOT_OBSERVED")
    return {"status": status, "sps_count": sps_count,
            "incomplete_final_pes": incomplete, "timing": observations,
            "scope": "stream metadata only; no live frame-rate, gameplay or A/V-sync acceptance"}


def validate_probe(config: dict, elf_bytes: bytes, image: bytes, image_base: int) -> dict:
    if config.get("format") != "undead-knights-clock-probe-v1":
        raise ValueError("Unknown timing probe format")
    for name, data in (("elf", elf_bytes), ("image", image)):
        if config.get(name + "_sha256") != hashlib.sha256(data).hexdigest():
            raise ValueError(f"Timing probe {name} identity mismatch")
    if config.get("image_base") != image_base:
        raise ValueError("Timing probe image base mismatch")
    signatures = config.get("signatures")
    if not isinstance(signatures, list) or not 1 <= len(signatures) <= 128:
        raise ValueError("Timing probe needs 1..128 verified instruction signatures")
    for signature in signatures:
        pc, word = signature.get("pc"), signature.get("word")
        if (type(pc) is not int or type(word) is not int or pc % 4 or
                not image_base <= pc <= image_base + len(image) - 4 or
                not 0 <= word <= 0xFFFFFFFF):
            raise ValueError("Invalid timing probe instruction signature")
        if struct.unpack_from("<I", image, pc - image_base)[0] != word:
            raise ValueError("Timing probe instruction mismatch")
    address, size = config.get("watch_address"), config.get("watch_bytes")
    if (type(address) is not int or type(size) is not int or address % 4 or size % 4 or
            not 4 <= size <= 128 or not image_base <= address or
            address + size > image_base + len(image)):
        raise ValueError("Timing probe watch must be 4..128 aligned image bytes")
    context = config.get("store_context")
    if context is not None:
        if (not isinstance(context, dict) or
                context.get("pc") not in [s["pc"] for s in signatures] or
                type(context.get("pc")) is not int or
                type(context.get("register")) is not int or not 0 <= context["register"] < 32 or
                type(context.get("words")) is not int or not 1 <= context["words"] <= 32):
            raise ValueError("Timing probe store context needs a verified PC and bounded register/word count")
    return config


def prepare_probe(root: Path, elf: Path, folder: Path, base: int) -> tuple[dict, dict]:
    # Use the same pinned loader as codegen, including its PRX relocations. Hash
    # checks precede diagnostic setup; generated retail C is never a probe input.
    from prxload import Prx

    config = json.loads((root / "local/native-timing-sites.json").read_text(encoding="utf-8"))
    elf_bytes = elf.read_bytes()
    loaded = Prx(elf_bytes, base)
    loaded.relocate()
    validate_probe(config, elf_bytes, bytes(loaded.mem), base)
    env = {
        "SR_PROFILE": "1", "SR_PROFILE_DUMP_VBLANKS": "60",
        "SR_CALLCOUNT": "1", "SR_CALLCOUNT_ALL": "1",
        "SR_WATCH": f"{config['watch_address']:#x}:{config['watch_bytes']}",
        "SR_AUDIOSTAT": "1", "SR_AUDIODUMP": str(folder / "audio.wav"),
        "SR_PRESENT_TRACE": "1",
    }
    if config.get("store_context"):
        context = config["store_context"]
        env.update({"SR_STORE_CONTEXT_PC": hex(context["pc"]), "SR_STORE_CONTEXT_LIMIT": "1024",
                    "SR_STORE_CONTEXT_MEM": f"{context['register']},0,{context['words']}"})
    return env, config


def summarize_probe(folder: Path) -> dict:
    """Report observed evidence, keeping missing audio/clock data visible."""
    log = (folder / "runtime.log").read_text(encoding="utf-8", errors="replace")
    result = {
        "status": "OBSERVED" if "SR_WATCH: pc=" in log else "NOT_OBSERVED",
        "clock_store_records": log.count("SR_WATCH: pc="),
        "profile_snapshots": log.count("--- PERF_PROFILE ---"),
        "audio_stats_records": log.count("AUDIOSTAT"),
        "store_context_records": log.count("STORE_CONTEXT pc="),
        "audio": {"status": "NOT_OBSERVED"},
        "acceptance": "diagnostic only; no simulation, native-120 or audio-sync pass implied",
    }
    path = folder / "audio.wav"
    if path.is_file():
        try:
            with wave.open(str(path), "rb") as stream:
                rate, frames = stream.getframerate(), stream.getnframes()
                result["audio"] = {
                    "status": "OBSERVED", "sample_rate": rate, "pcm_frames": frames,
                    "channels": stream.getnchannels(), "sample_bytes": stream.getsampwidth(),
                    "duration_seconds": frames / rate,
                    "scope": "application device mix; cue alignment and pitch need comparison",
                }
        except (wave.Error, EOFError, OSError) as exc:
            result["audio"] = {"status": "INVALID", "error": str(exc)}
    return result
