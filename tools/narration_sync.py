# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a narrowly scoped narration cadence correction from local game data.

The packed archive format was established by inspecting the user's title and
replaying its original decoder offline. No retail script, instruction, media or
known game hash is embedded here. All original data stays private and read-only.
The game continues to decode its own resources; this is an offline transform.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
from collections import Counter, defaultdict, deque
import heapq

MAX_RESOURCE = 2 * 1024 * 1024


class _Reader:
    def __init__(self, data: bytes):
        self.data, self.bit = data, 0

    def read(self, count: int) -> int:
        if self.bit + count > len(self.data) * 8:
            raise ValueError("Truncated packed narration resource")
        value = 0
        for _ in range(count):
            value = value * 2 + (self.data[self.bit // 8] >> (7 - self.bit % 8) & 1)
            self.bit += 1
        return value


def unpack_hlh(data: bytes) -> bytes:
    if len(data) < 5:
        raise ValueError("Missing packed resource header")
    size = int.from_bytes(data[:4], "big")
    if not 1 <= size <= MAX_RESOURCE:
        raise ValueError("Packed narration resource exceeds its bounded size")
    stream, output, ring, position = _Reader(data[4:]), bytearray(), bytearray(4096), 4078
    tree, tokens = None, 4096
    while len(output) < size:
        if tokens == 4096:
            nodes = 0

            def read_tree(depth=0):
                nonlocal nodes
                if depth > 271:
                    raise ValueError("Packed resource tree is too deep")
                if stream.read(1) == 0:
                    symbol = stream.read(9)
                    if symbol >= 272:
                        raise ValueError("Invalid packed resource symbol")
                    return symbol
                nodes += 1
                if nodes > 271:
                    raise ValueError("Packed resource has too many tree nodes")
                return read_tree(depth + 1), read_tree(depth + 1)

            tree, tokens = read_tree(), 0
        symbol = tree
        while isinstance(symbol, tuple):
            symbol = symbol[stream.read(1)]
        tokens += 1
        if symbol < 256:
            values = [symbol]
        else:
            count, source = symbol - 253, stream.read(12)
            if len(output) + count > size:
                raise ValueError("Packed resource match exceeds its declared size")
            # Copy one byte at a time: a match may overlap its own ring writes.
            values = None
        for index in range(1 if values is not None else count):
            value = values[0] if values is not None else ring[(source + index) % 4096]
            output.append(value)
            ring[position] = value
            position = (position + 1) % 4096
    return bytes(output)


def pack_hlh_literals(data: bytes) -> bytes:
    """Use the original format's literal codes, avoiding a new LZ match encoder."""
    if not 1 <= len(data) <= MAX_RESOURCE:
        raise ValueError("Narration resource exceeds its bounded size")
    out, byte, occupied = bytearray(), 0, 0

    def put(value, count):
        nonlocal byte, occupied
        for shift in range(count - 1, -1, -1):
            byte = (byte << 1) | (value >> shift & 1)
            occupied += 1
            if occupied == 8:
                out.append(byte)
                byte, occupied = 0, 0

    def tree(first, last):
        put(first != last, 1)
        if first == last:
            put(first, 9)
        else:
            middle = (first + last) // 2
            tree(first, middle)
            tree(middle + 1, last)

    for start in range(0, len(data), 4096):
        tree(0, 255)
        for value in data[start:start + 4096]:
            put(value, 8)
    if occupied:
        out.append(byte << (8 - occupied))
    return len(data).to_bytes(4, "big") + out


def pack_hlh(data: bytes) -> bytes:
    """Greedy bounded LZ ring matches with a per-block frequency prefix tree."""
    if not 1 <= len(data) <= MAX_RESOURCE:
        raise ValueError("Narration resource exceeds its bounded size")
    positions, tokens, cursor = defaultdict(deque), [], 0
    while cursor < len(data):
        count, source = 0, 0
        candidates = positions[data[cursor:cursor + 3]]
        while candidates and candidates[0] < cursor - 4096:
            candidates.popleft()
        for earlier in reversed(list(candidates)[-128:]):
            length = 0
            while length < min(18, len(data) - cursor) and data[earlier + length] == data[cursor + length]:
                length += 1
            if length > count:
                count, source = length, (4078 + earlier) % 4096
            if count == 18:
                break
        consumed = count if count >= 3 else 1
        tokens.append((count + 253, source) if count >= 3 else (data[cursor], None))
        for index in range(cursor, cursor + consumed):
            positions[data[index:index + 3]].append(index)
        cursor += consumed
    output, byte, bits = bytearray(), 0, 0

    def put(value, width):
        nonlocal byte, bits
        for shift in range(width - 1, -1, -1):
            byte = byte * 2 + (value >> shift & 1)
            bits += 1
            if bits == 8:
                output.append(byte)
                byte, bits = 0, 0

    for start in range(0, len(tokens), 4096):
        block = tokens[start:start + 4096]
        frequencies = Counter(symbol for symbol, _ in block)
        queue = [(freq, symbol, symbol) for symbol, freq in frequencies.items()]
        heapq.heapify(queue)
        serial = 272
        while len(queue) > 1:
            first, second = heapq.heappop(queue), heapq.heappop(queue)
            heapq.heappush(queue, (first[0] + second[0], serial, (first[2], second[2])))
            serial += 1
        codes = {}

        def emit(node, code=0, width=0):
            put(isinstance(node, tuple), 1)
            if isinstance(node, int):
                put(node, 9)
                codes[node] = code, width
            else:
                emit(node[0], code * 2, width + 1)
                emit(node[1], code * 2 + 1, width + 1)

        emit(queue[0][2])
        for symbol, match in block:
            put(*codes[symbol])
            if match is not None:
                put(match, 12)
    if bits:
        output.append(byte << (8 - bits))
    return len(data).to_bytes(4, "big") + output


def archive_members(data: bytes) -> list[tuple[str, bytes]]:
    if not 4 <= len(data) <= 16 * 1024 * 1024:
        raise ValueError("Invalid narration archive size")
    table_bytes = struct.unpack_from("<I", data)[0]
    if table_bytes % 4 or not 4 <= table_bytes <= min(4096 * 4, len(data)):
        raise ValueError("Invalid narration archive offset table")
    offsets = list(struct.unpack_from(f"<{table_bytes // 4}I", data)) + [len(data)]
    if offsets[0] != table_bytes or any(a >= b or a % 32 for a, b in zip(offsets, offsets[1:])):
        raise ValueError("Invalid narration archive member spans")
    names = data[offsets[0]:offsets[1]].rstrip(b"\0").decode("ascii").splitlines()
    if len(names) != len(offsets) - 1 or len(set(x.lower() for x in names)) != len(names):
        raise ValueError("Narration archive directory does not match its offset table")
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", name) for name in names):
        raise ValueError("Invalid narration archive member name")
    return [(name, data[a:b]) for name, a, b in zip(names, offsets, offsets[1:])]


def rescale_waits(script: bytes, expected_calls: int) -> bytes:
    # Tokenize strings and comments as opaque tokens; never rewrite their text.
    token = re.compile(rb"--\[(=*)\[.*?\]\1\]|--[^\r\n]*|\[(=*)\[.*?\]\2\]|"
                       rb"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|"
                       rb"[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]", re.S)
    tokens = [m for m in token.finditer(script) if not m[0].startswith(b"--")]
    edits = []
    for index in range(len(tokens) - 5):
        seq = tokens[index:index + 6]
        if [x[0] for x in seq[:4]] != [b"System", b".", b"Wait", b"("]:
            continue
        if index and tokens[index - 1][0] in (b".", b":"):
            continue
        if seq[5][0] != b")" or not seq[4][0].isdigit():
            raise ValueError("Narration patch requires constant waits only")
        value = int(seq[4][0])
        if not 1 <= value <= 65535:
            raise ValueError("Narration wait is outside its bounded contract")
        edits.append((seq[4].start(), seq[4].end(), str(value * 2).encode("ascii")))
    if len(edits) != expected_calls:
        raise ValueError("Narration wait call count differs from the reviewed script")
    for start, end, value in reversed(edits):
        script = script[:start] + value + script[end:]
    return script


def transform_archive(data: bytes, contract: dict) -> tuple[bytes, dict]:
    digest = lambda blob: hashlib.sha256(blob).hexdigest()
    if digest(data) != contract["archive_sha256"]:
        raise ValueError("Narration archive identity mismatch")
    members = archive_members(data)
    names = [name for name, _ in members]
    if contract["member"] not in names:
        raise ValueError("Reviewed narration member is missing")
    index = names.index(contract["member"])
    original = unpack_hlh(members[index][1])
    if digest(original) != contract["script_sha256"]:
        raise ValueError("Narration script identity mismatch")
    rewritten = rescale_waits(original, contract["wait_calls"])
    replacement = pack_hlh(rewritten)
    if unpack_hlh(replacement) != rewritten:
        raise ValueError("Packed narration round trip failed")
    # Preserve file size and every other member offset. The guest may stat the
    # archive before opening it and allocate exactly its original byte count.
    if len(replacement) > len(members[index][1]):
        raise ValueError("Narration correction does not fit the original member span")
    replacement += bytes(len(members[index][1]) - len(replacement))
    members[index] = (members[index][0], replacement)
    position, offsets = len(members) * 4, []
    for _, blob in members:
        offsets.append(position)
        position += len(blob)
    result = struct.pack(f"<{len(offsets)}I", *offsets) + b"".join(blob for _, blob in members)
    if archive_members(result) != members:
        raise ValueError("Rebuilt narration archive directory failed verification")
    return result, {"member": contract["member"], "wait_calls": contract["wait_calls"],
                    "original_script_sha256": digest(original),
                    "rewritten_script_sha256": digest(rewritten),
                    "unchanged_members": len(members) - 1,
                    "effect": "narration script waits use two display ticks per authored step; audio/gameplay clocks unchanged"}


def prepare(root: Path, framework: Path, iso: Path, pin: dict) -> dict:
    from nk_core.iso_inspect import _lookup_iso_file, _read_iso_extent

    contract = json.loads((root / "local/narration-sync-sites.json").read_text(encoding="utf-8"))
    if contract.get("format") != "undead-knights-narration-sync-v1" or contract.get("iso") != pin["iso"]:
        raise ValueError("Narration patch is not bound to this original input")
    path = tuple(contract["disc_path"].split("/"))
    with iso.open("rb") as stream:
        found = _lookup_iso_file(stream, pin["iso"]["size_bytes"], path)
        if found is None:
            raise ValueError("Reviewed narration archive is unavailable")
        lba, size = found
        if size > 16 * 1024 * 1024:
            raise ValueError("Narration archive exceeds the bounded transform")
        original = _read_iso_extent(stream, pin["iso"]["size_bytes"], lba, size, 0, size)
    rewritten, report = transform_archive(original, contract)
    folder = root / "build/data/title-patches/ULUS10453"
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / "narration-sync.arc"
    output.write_bytes(rewritten)
    manifest = {"format": "undead-knights-narration-payload-v1", "iso": pin["iso"],
                "guest_path": "/".join(path[2:]), "stock_sha256": contract["archive_sha256"],
                "file": output.relative_to(root).as_posix(), "sha256": hashlib.sha256(rewritten).hexdigest(),
                "size_bytes": len(rewritten), "review": report,
                "transform_source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (folder / "narration-sync.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def launch_environment(root: Path, pin: dict, mode: str) -> dict:
    if mode == "original":
        return {}
    if mode != "corrected":
        raise ValueError("Unknown narration timing mode")
    folder = root / "build/data/title-patches/ULUS10453"
    manifest_path = folder / "narration-sync.json"
    if not manifest_path.is_file():
        raise ValueError("Narration correction missing. Run: python tools/recomp.py prepare-narration")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "undead-knights-narration-payload-v1" or manifest.get("iso") != pin["iso"]:
        raise ValueError("Narration payload input identity mismatch")
    if manifest.get("transform_source_sha256") != hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise ValueError("Narration transform changed; run prepare-narration again")
    payload_field = Path(manifest["file"])
    payload = (payload_field if payload_field.is_absolute() else root / payload_field).resolve()
    if payload != (folder / "narration-sync.arc").resolve():
        raise ValueError("Narration payload path differs from its generated location")
    data = payload.read_bytes()
    if len(data) != manifest["size_bytes"] or hashlib.sha256(data).hexdigest() != manifest["sha256"]:
        raise ValueError("Narration payload is missing, truncated or changed")
    return {"SR_DATA_REWRITE_GUEST": manifest["guest_path"],
            "SR_DATA_REWRITE_STOCK_SHA256": manifest["stock_sha256"],
            "SR_DATA_REWRITE_FILE": str(payload), "SR_DATA_REWRITE_SHA256": manifest["sha256"]}
