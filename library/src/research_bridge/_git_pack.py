"""Read Git packfiles (index v2, zlib, OFS_DELTA, and REF_DELTA) without running git."""

from __future__ import annotations

import mmap
import struct
import zlib
from pathlib import Path

_IDX_MAGIC = b"\xfftOc"
_IDX_VERSION = 2
_FANOUT_OFFSET = 8
_FANOUT_SIZE = 256 * 4
_OID_SIZE = 20
_OBJ_OFS_DELTA = 6
_OBJ_REF_DELTA = 7
_INFLATE_STEP = 64 * 1024
_TYPE_NAMES = {1: b"commit", 2: b"tree", 3: b"blob", 4: b"tag"}


def read_object(common_dir: Path, oid_hex: str) -> tuple[bytes, bytes] | None:
    """Read a Git object by 40-char hex SHA-1 from loose objects or packfiles."""
    if len(oid_hex) != 40:  # noqa: PLR2004
        return None
    loose = _read_loose_object(common_dir, oid_hex)
    if loose is not None:
        return loose
    try:
        oid = bytes.fromhex(oid_hex)
    except ValueError:
        return None
    return _read_packed_object(common_dir, oid)


def _read_loose_object(common_dir: Path, oid_hex: str) -> tuple[bytes, bytes] | None:
    path = common_dir / "objects" / oid_hex[:2] / oid_hex[2:]
    if not path.is_file():
        return None
    try:
        raw = zlib.decompress(path.read_bytes())
    except (OSError, zlib.error):
        return None
    nul = raw.find(b"\x00")
    if nul == -1:
        return None
    kind = raw[:nul].split(b" ", 1)[0]
    return kind, raw[nul + 1 :]


def _read_packed_object(
    common_dir: Path, oid: bytes, _depth: int = 0
) -> tuple[bytes, bytes] | None:
    if _depth > 32:  # noqa: PLR2004
        return None
    pack_dir = common_dir / "objects" / "pack"
    if not pack_dir.is_dir():
        return None
    for idx_path in sorted(pack_dir.glob("*.idx")):
        with _mapped(idx_path) as index_data:
            offset = _find_offset_in_idx_v2(index_data, oid)
        if offset is None:
            continue
        pack_path = idx_path.with_suffix(".pack")
        if not pack_path.is_file():
            continue
        with _mapped(pack_path) as pack_data:
            return _read_pack_entry(common_dir, pack_data, offset, _depth)
    return None


def _mapped(path: Path) -> mmap.mmap:
    """The file's bytes, read from disk only where they are used. Packs can be gigabytes."""
    with path.open("rb") as file:
        return mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)


def _find_offset_in_idx_v2(data: mmap.mmap, oid: bytes) -> int | None:  # noqa: PLR0911
    if len(data) < _FANOUT_OFFSET + _FANOUT_SIZE:
        return None
    if data[:4] != _IDX_MAGIC:
        return None
    version = struct.unpack(">I", data[4:8])[0]
    if version != _IDX_VERSION:
        return None
    fanout = struct.unpack(">256I", data[_FANOUT_OFFSET : _FANOUT_OFFSET + _FANOUT_SIZE])
    total = fanout[255]
    names_start = _FANOUT_OFFSET + _FANOUT_SIZE
    crc_start = names_start + total * _OID_SIZE
    offsets_start = crc_start + total * 4
    large_start = offsets_start + total * 4
    if len(data) < large_start:
        return None

    first = oid[0]
    lo = 0 if first == 0 else fanout[first - 1]
    hi = fanout[first]
    pos = _binary_search_oid(data, names_start, lo, hi, oid)
    if pos is None:
        return None
    raw_offset = struct.unpack(">I", data[offsets_start + pos * 4 : offsets_start + pos * 4 + 4])[0]
    if raw_offset & 0x80000000:
        large_idx = raw_offset & 0x7FFFFFFF
        start = large_start + large_idx * 8
        if start + 8 > len(data):
            return None
        return int(struct.unpack(">Q", data[start : start + 8])[0])
    return int(raw_offset)


def _binary_search_oid(
    data: mmap.mmap, names_start: int, lo: int, hi: int, target: bytes
) -> int | None:
    while lo < hi:
        mid = (lo + hi) // 2
        start = names_start + mid * _OID_SIZE
        entry = data[start : start + _OID_SIZE]
        if entry == target:
            return mid
        if entry < target:
            lo = mid + 1
        else:
            hi = mid
    return None


def _read_pack_entry(  # noqa: PLR0911
    common_dir: Path, pack_data: mmap.mmap, offset: int, depth: int
) -> tuple[bytes, bytes] | None:
    if offset < 0 or offset >= len(pack_data) or depth > 32:  # noqa: PLR2004
        return None
    byte = pack_data[offset]
    pos = offset + 1
    obj_type = (byte >> 4) & 0x07
    shift = 4
    while byte & 0x80:
        if pos >= len(pack_data):
            return None
        byte = pack_data[pos]
        pos += 1
        shift += 7

    if obj_type == _OBJ_OFS_DELTA:
        return _read_ofs_delta(common_dir, pack_data, offset, pos, depth)
    if obj_type == _OBJ_REF_DELTA:
        return _read_ref_delta(common_dir, pack_data, pos, depth)
    kind = _TYPE_NAMES.get(obj_type)
    if kind is None:
        return None
    payload = _inflate(pack_data, pos)
    if payload is None:
        return None
    return kind, payload


def _read_ofs_delta(
    common_dir: Path, pack_data: mmap.mmap, entry_offset: int, pos: int, depth: int
) -> tuple[bytes, bytes] | None:
    if pos >= len(pack_data):
        return None
    byte = pack_data[pos]
    pos += 1
    neg = byte & 0x7F
    while byte & 0x80:
        if pos >= len(pack_data):
            return None
        byte = pack_data[pos]
        pos += 1
        neg = ((neg + 1) << 7) | (byte & 0x7F)
    delta = _inflate(pack_data, pos)
    if delta is None:
        return None
    base = _read_pack_entry(common_dir, pack_data, entry_offset - neg, depth + 1)
    if base is None:
        return None
    patched = _apply_delta(base[1], delta)
    return (base[0], patched) if patched is not None else None


def _read_ref_delta(
    common_dir: Path, pack_data: mmap.mmap, pos: int, depth: int
) -> tuple[bytes, bytes] | None:
    if pos + _OID_SIZE > len(pack_data):
        return None
    base_oid = pack_data[pos : pos + _OID_SIZE]
    pos += _OID_SIZE
    delta = _inflate(pack_data, pos)
    if delta is None:
        return None
    base = _read_packed_object(common_dir, base_oid, depth + 1)
    if base is None:
        base = _read_loose_object(common_dir, base_oid.hex())
    if base is None:
        return None
    patched = _apply_delta(base[1], delta)
    return (base[0], patched) if patched is not None else None


def _inflate(data: mmap.mmap, pos: int) -> bytes | None:
    decompressor = zlib.decompressobj()
    out = bytearray()
    try:
        while not decompressor.eof and pos < len(data):
            out += decompressor.decompress(data[pos : pos + _INFLATE_STEP])
            pos += _INFLATE_STEP
    except zlib.error:
        return None
    return bytes(out) if decompressor.eof else None


def _skip_varint(delta: bytes, pos: int) -> int | None:
    while pos < len(delta):
        byte = delta[pos]
        pos += 1
        if not (byte & 0x80):
            return pos
    return None


def _apply_delta(base: bytes, delta: bytes) -> bytes | None:
    pos = _skip_varint(delta, 0)
    if pos is None:
        return None
    pos = _skip_varint(delta, pos)
    if pos is None:
        return None

    out = bytearray()
    total = len(delta)
    while pos < total:
        cmd = delta[pos]
        pos += 1
        if cmd & 0x80:
            copied, pos = _delta_copy(base, delta, pos, cmd)
            if copied is None:
                return None
            out.extend(copied)
        elif cmd > 0:
            if pos + cmd > total:
                return None
            out.extend(delta[pos : pos + cmd])
            pos += cmd
        else:
            return None
    return bytes(out)


def _delta_copy(base: bytes, delta: bytes, pos: int, cmd: int) -> tuple[bytes | None, int]:  # noqa: C901
    total = len(delta)
    offset = 0
    for bit, shift in ((0x01, 0), (0x02, 8), (0x04, 16), (0x08, 24)):
        if cmd & bit:
            if pos >= total:
                return None, pos
            offset |= delta[pos] << shift
            pos += 1
    size = 0
    for bit, shift in ((0x10, 0), (0x20, 8), (0x40, 16)):
        if cmd & bit:
            if pos >= total:
                return None, pos
            size |= delta[pos] << shift
            pos += 1
    if size == 0:
        size = 0x10000
    if offset + size > len(base):
        return None, pos
    return base[offset : offset + size], pos
