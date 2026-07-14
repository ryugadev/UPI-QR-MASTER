#!/usr/bin/env python3
"""Recover historical UPI textarea values from Chromium's LevelDB files."""

from __future__ import annotations

import argparse
import re
import struct
from dataclasses import dataclass
from pathlib import Path


LEVELDB_DIR = Path.home() / ".config/google-chrome/Default/Local Storage/leveldb"
TARGET_KEY = b"gpt_reg.input.upi"
COMBO_RE = re.compile(
    r"[A-Za-z0-9._+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"
    r"\|[^\x00\r\n|]{1,160}\|[A-Z2-7]{16,64}"
)


@dataclass(frozen=True)
class Version:
    sequence: int
    source: str
    value: bytes


def read_varint(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while offset < len(data) and shift <= 63:
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, offset
        shift += 7
    raise ValueError("invalid varint")


def decompress_snappy(data: bytes) -> bytes:
    expected_size, cursor = read_varint(data, 0)
    output = bytearray()
    while cursor < len(data):
        tag = data[cursor]
        cursor += 1
        kind = tag & 0x03
        if kind == 0:
            length_code = tag >> 2
            if length_code < 60:
                length = length_code + 1
            else:
                byte_count = length_code - 59
                if cursor + byte_count > len(data):
                    raise ValueError("snappy literal length bị thiếu")
                length = int.from_bytes(data[cursor : cursor + byte_count], "little") + 1
                cursor += byte_count
            if cursor + length > len(data):
                raise ValueError("snappy literal bị thiếu")
            output.extend(data[cursor : cursor + length])
            cursor += length
            continue

        if kind == 1:
            length = 4 + ((tag >> 2) & 0x07)
            if cursor >= len(data):
                raise ValueError("snappy copy-1 bị thiếu")
            distance = ((tag & 0xE0) << 3) | data[cursor]
            cursor += 1
        elif kind == 2:
            length = 1 + (tag >> 2)
            if cursor + 2 > len(data):
                raise ValueError("snappy copy-2 bị thiếu")
            distance = int.from_bytes(data[cursor : cursor + 2], "little")
            cursor += 2
        else:
            length = 1 + (tag >> 2)
            if cursor + 4 > len(data):
                raise ValueError("snappy copy-4 bị thiếu")
            distance = int.from_bytes(data[cursor : cursor + 4], "little")
            cursor += 4

        if distance <= 0 or distance > len(output):
            raise ValueError("snappy copy distance không hợp lệ")
        for _ in range(length):
            output.append(output[-distance])

    if len(output) != expected_size:
        raise ValueError(f"snappy size sai: {len(output)} != {expected_size}")
    return bytes(output)


def read_block(blob: bytes, offset: int, size: int) -> bytes:
    if offset + size + 5 > len(blob):
        raise ValueError("block nằm ngoài file")
    content = blob[offset : offset + size]
    compression = blob[offset + size]
    if compression == 0:
        return content
    if compression == 1:
        return decompress_snappy(content)
    raise ValueError(f"compression type không hỗ trợ: {compression}")


def parse_block_entries(block: bytes) -> list[tuple[bytes, bytes]]:
    if len(block) < 4:
        return []
    restart_count = struct.unpack_from("<I", block, len(block) - 4)[0]
    data_end = len(block) - 4 * (restart_count + 1)
    if data_end < 0:
        return []

    result: list[tuple[bytes, bytes]] = []
    previous = b""
    offset = 0
    while offset < data_end:
        shared, offset = read_varint(block, offset)
        non_shared, offset = read_varint(block, offset)
        value_length, offset = read_varint(block, offset)
        end_key = offset + non_shared
        end_value = end_key + value_length
        if shared > len(previous) or end_value > data_end:
            break
        key = previous[:shared] + block[offset:end_key]
        value = block[end_key:end_value]
        result.append((key, value))
        previous = key
        offset = end_value
    return result


def parse_block_handle(data: bytes) -> tuple[int, int]:
    offset, cursor = read_varint(data, 0)
    size, _ = read_varint(data, cursor)
    return offset, size


def parse_sstable(path: Path) -> list[Version]:
    blob = path.read_bytes()
    if len(blob) < 48 or blob[-8:] != bytes.fromhex("57fb808b247547db"):
        return []

    cursor = len(blob) - 48
    _, cursor = read_varint(blob, cursor)
    _, cursor = read_varint(blob, cursor)
    index_offset, cursor = read_varint(blob, cursor)
    index_size, _ = read_varint(blob, cursor)
    index = read_block(blob, index_offset, index_size)

    versions: list[Version] = []
    for _, handle in parse_block_entries(index):
        block_offset, block_size = parse_block_handle(handle)
        block = read_block(blob, block_offset, block_size)
        for internal_key, value in parse_block_entries(block):
            if len(internal_key) < 8 or TARGET_KEY not in internal_key[:-8]:
                continue
            trailer = struct.unpack_from("<Q", internal_key, len(internal_key) - 8)[0]
            versions.append(Version(trailer >> 8, path.name, value))
    return versions


def logical_log_records(blob: bytes) -> list[bytes]:
    records: list[bytes] = []
    fragments: list[bytes] = []
    offset = 0
    block_size = 32768
    while offset + 7 <= len(blob):
        block_remaining = block_size - (offset % block_size)
        if block_remaining < 7:
            offset += block_remaining
            continue
        _, length, record_type = struct.unpack_from("<IHB", blob, offset)
        offset += 7
        if length == 0 and record_type == 0:
            offset += block_size - (offset % block_size)
            continue
        payload = blob[offset : offset + length]
        offset += length
        if len(payload) != length:
            break
        if record_type == 1:
            records.append(payload)
            fragments.clear()
        elif record_type == 2:
            fragments = [payload]
        elif record_type == 3:
            fragments.append(payload)
        elif record_type == 4:
            fragments.append(payload)
            records.append(b"".join(fragments))
            fragments.clear()
    return records


def parse_log(path: Path) -> list[Version]:
    versions: list[Version] = []
    for batch in logical_log_records(path.read_bytes()):
        if len(batch) < 12:
            continue
        sequence, count = struct.unpack_from("<QI", batch, 0)
        offset = 12
        for index in range(count):
            if offset >= len(batch):
                break
            tag = batch[offset]
            offset += 1
            try:
                key_length, offset = read_varint(batch, offset)
                key = batch[offset : offset + key_length]
                offset += key_length
                if tag == 1:
                    value_length, offset = read_varint(batch, offset)
                    value = batch[offset : offset + value_length]
                    offset += value_length
                    if TARGET_KEY in key:
                        versions.append(Version(sequence + index, path.name, value))
                elif tag != 0:
                    break
            except ValueError:
                break
    return versions


def decode_value(value: bytes) -> str:
    candidates = [value, value[1:] if value[:1] in {b"\x00", b"\x01"} else value]
    decoded: list[str] = []
    for candidate in candidates:
        for encoding in ("utf-8", "utf-16-le"):
            try:
                decoded.append(candidate.decode(encoding))
            except UnicodeDecodeError:
                pass
    return max(decoded, key=lambda text: len(COMBO_RE.findall(text)), default="")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--leveldb-dir", type=Path, default=LEVELDB_DIR)
    parser.add_argument("--target-count", type=int, default=45)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    versions: list[Version] = []
    for path in sorted(args.leveldb_dir.iterdir()):
        try:
            if path.suffix == ".ldb":
                versions.extend(parse_sstable(path))
            elif path.suffix == ".log" and path.name[:1].isdigit():
                versions.extend(parse_log(path))
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"SKIP {path.name}: {exc}")

    unique: dict[tuple[str, ...], Version] = {}
    for version in sorted(versions, key=lambda item: item.sequence):
        combos = tuple(COMBO_RE.findall(decode_value(version.value)))
        if combos:
            unique[combos] = version

    snapshots = sorted(
        ((version, combos) for combos, version in unique.items()),
        key=lambda item: item[0].sequence,
    )
    print(f"Tìm thấy {len(snapshots)} snapshot UPI input")
    for version, combos in snapshots:
        marker = " <-- target" if len(combos) == args.target_count else ""
        print(f"seq={version.sequence} source={version.source} count={len(combos)}{marker}")

    targets = [(version, combos) for version, combos in snapshots if len(combos) == args.target_count]
    if args.output and targets:
        target_combos = targets[-1][1]
        unique_count = len(set(target_combos))
        if unique_count != args.target_count:
            raise SystemExit(
                f"Snapshot có {args.target_count} dòng nhưng chỉ {unique_count} account duy nhất"
            )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text("\n".join(target_combos) + "\n", encoding="utf-8")
        written = tuple(args.output.read_text(encoding="utf-8").splitlines())
        if written != target_combos:
            raise SystemExit("File recovery không khớp snapshot sau khi ghi")
        print(f"Đã ghi {unique_count} account duy nhất: {args.output}")


if __name__ == "__main__":
    main()
