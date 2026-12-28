#!/usr/bin/env python3
"""Lossless, dependency-free image optimisation for the files in ``src/static/``.

The pixel encoder is deliberately conservative:
- PNG: decode PNG scanline filters, choose better filters and recompress IDAT with stdlib zlib.
- SVG: remove only formatting whitespace between structural XML elements; preserve all attributes,
  path data, textual content, styles, comments, namespaces and metadata.
- JPEG: remove redundant DQT/DHT table definitions and bytes after EOI; never re-encode pixels.
- WebP: validate/rebuild the RIFF container and remove bytes outside its declared extent; never re-encode pixels.

Python's standard-library ``zlib`` is the only compression backend.  No Pillow, image codec,
subprocess, executable, network access or third-party package is used.  JPEG/WebP entropy-coded
image payloads are already compressed; recompressing them meaningfully without a format encoder
would require lossy transcoding or implementing the complete codec.  This module never does that.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import os
import re
import shutil
import struct
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
MAX_INPUT_BYTES = 256 * 1024 * 1024
MAX_DECODED_BYTES = 512 * 1024 * 1024
MAX_METADATA_BYTES = 32 * 1024 * 1024
MAX_PNG_CHUNKS = 100_000
IDAT_CHUNK_SIZE = 1024 * 1024
DEFLATE_STEP = 64 * 1024


class ImageOptimizationError(ValueError):
    """The image is malformed, unsupported or exceeds safe processing limits."""


@dataclass(frozen=True)
class ImageResult:
    path: str
    image_format: str
    before: int
    after: int
    status: str
    method: str
    detail: str = ""

    @property
    def saved(self) -> int:
        return self.before - self.after


@dataclass
class ImageReport:
    results: list[ImageResult] = field(default_factory=list)

    @property
    def files(self) -> int:
        return len(self.results)

    @property
    def optimized(self) -> int:
        return sum(item.status == "optimized" for item in self.results)

    @property
    def unchanged(self) -> int:
        return sum(item.status == "unchanged" for item in self.results)

    @property
    def skipped(self) -> int:
        return sum(item.status == "skipped" for item in self.results)

    @property
    def before(self) -> int:
        return sum(item.before for item in self.results)

    @property
    def after(self) -> int:
        return sum(item.after for item in self.results)

    @property
    def saved(self) -> int:
        return self.before - self.after

    def add(self, result: ImageResult) -> None:
        self.results.append(result)


# --------------------------------------------------------------------------- PNG: full lossless scanline optimisation

def _png_chunks(data: bytes) -> tuple[list[tuple[bytes, bytes, bytes]], bytes]:
    if not data.startswith(PNG_SIGNATURE):
        raise ImageOptimizationError("invalid PNG signature")
    chunks: list[tuple[bytes, bytes, bytes]] = []
    pos = len(PNG_SIGNATURE)
    found_iend = False
    seen_idat = False
    idat_finished = False
    while pos < len(data):
        if len(chunks) >= MAX_PNG_CHUNKS:
            raise ImageOptimizationError("PNG has too many chunks")
        if pos + 12 > len(data):
            raise ImageOptimizationError("truncated PNG chunk header")
        length = struct.unpack_from(">I", data, pos)[0]
        kind = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(data):
            raise ImageOptimizationError("truncated PNG chunk payload")
        payload = data[pos + 8:pos + 8 + length]
        stored_crc = struct.unpack_from(">I", data, pos + 8 + length)[0]
        actual_crc = zlib.crc32(kind + payload) & 0xFFFFFFFF
        if stored_crc != actual_crc:
            raise ImageOptimizationError(f"PNG {kind.decode('ascii', 'replace')} chunk has an invalid CRC")
        if kind == b"IDAT":
            if idat_finished:
                raise ImageOptimizationError("PNG IDAT chunks are not consecutive")
            seen_idat = True
        elif seen_idat:
            idat_finished = True
        raw = data[pos:end]
        chunks.append((kind, payload, raw))
        pos = end
        if kind == b"IEND":
            found_iend = True
            break
    if not found_iend:
        raise ImageOptimizationError("PNG has no IEND chunk")
    if pos < len(data):
        trailing = data[pos:]
    else:
        trailing = b""
    if not chunks or chunks[0][0] != b"IHDR":
        raise ImageOptimizationError("PNG does not begin with IHDR")
    if sum(kind == b"IHDR" for kind, _payload, _raw in chunks) != 1:
        raise ImageOptimizationError("PNG must contain exactly one IHDR")
    if not any(kind == b"IDAT" for kind, _payload, _raw in chunks):
        raise ImageOptimizationError("PNG has no IDAT image data")
    return chunks, trailing


# Rows are filtered as one big integer instead of byte by byte: CPython then does the arithmetic in C. The helpers
# below add and subtract every byte of two rows at once, modulo 256, without a carry reaching the next byte.
# Integers are little-endian, so a shift of 8 * bpp bits to the left gives each byte its left neighbour.

@lru_cache(maxsize=64)
def _byte_masks(length: int) -> tuple[int, int, int, int]:
    """Repeated masks for rows of `length` bytes: 0x7F, 0x80 and 0xFE per byte, and 0x00FF per pair of bytes."""
    low, high, even = (int.from_bytes(bytes((value,)) * length, "little") for value in (0x7F, 0x80, 0xFE))
    alternate = int.from_bytes((b"\xff\x00" * (length // 2 + 1))[:length], "little")
    return low, high, even, alternate


def _add_bytes(x: int, y: int, low: int, high: int) -> int:
    return ((x & low) + (y & low)) ^ ((x ^ y) & high)


def _subtract_bytes(x: int, y: int, low: int, high: int) -> int:
    return ((x | high) - (y & low)) ^ ((x ^ y ^ high) & high)


def _absolute_lanes(difference: int, sign: int) -> int:
    """Absolute value of each 16-bit lane of (x | sign) - y: the sign bit stays set where x >= y."""
    negative = (~difference & sign) >> 15
    return ((difference & (sign - (sign >> 15))) ^ ((negative << 15) - negative)) + negative


def _paeth_lanes(left: int, up: int, corner: int, sign: int) -> int:
    """Paeth predictor of the bytes held one per 16-bit lane; `sign` has bit 15 of every lane set."""
    ones = sign >> 15
    distance_left = _absolute_lanes((up | sign) - corner, sign)
    distance_up = _absolute_lanes((left | sign) - corner, sign)
    distance_corner = _absolute_lanes(((left + up) | sign) - 2 * corner, sign)
    # The sign bit of (y | sign) - x tells where x <= y.
    use_left = ((distance_up | sign) - distance_left) & ((distance_corner | sign) - distance_left) & sign
    use_up = ((distance_corner | sign) - distance_up) & sign & ~use_left
    left_mask = (use_left >> 15) * 0xFF
    up_mask = (use_up >> 15) * 0xFF
    return (left & left_mask) | (up & up_mask) | (corner & (ones * 0xFF ^ left_mask ^ up_mask))


def _paeth_predictor(left: int, up: int, corner: int, length: int) -> int:
    alternate = _byte_masks(length)[3]
    sign = (int.from_bytes(b"\x01\x00" * ((length + 1) // 2), "little")) << 15
    first = _paeth_lanes(left & alternate, up & alternate, corner & alternate, sign)
    second = _paeth_lanes(left >> 8 & alternate, up >> 8 & alternate, corner >> 8 & alternate, sign)
    return first | second << 8


def _unfilter_sub(filtered: bytes, bpp: int) -> bytes:
    """Undo the Sub filter: a running sum per channel, computed by doubling the distance at each step."""
    length = len(filtered)
    low, high, _even, _alternate = _byte_masks(length)
    whole = low | high
    value = int.from_bytes(filtered, "little")
    distance = bpp
    while distance < length:
        value = _add_bytes(value, value << 8 * distance & whole, low, high)
        distance *= 2
    return value.to_bytes(length, "little")


def _unfilter_average(filtered: bytes, previous: bytes, bpp: int) -> bytearray:
    row = bytearray(len(filtered))
    for channel in range(min(bpp, len(filtered))):
        left = 0
        output = bytearray()
        for value, up in zip(filtered[channel::bpp], previous[channel::bpp], strict=True):
            left = (value + (left + up >> 1)) & 0xFF
            output.append(left)
        row[channel::bpp] = output
    return row


def _unfilter_paeth(filtered: bytes, previous: bytes, bpp: int) -> bytearray:
    row = bytearray(len(filtered))
    for channel in range(min(bpp, len(filtered))):
        left = corner = 0
        output = bytearray()
        for value, up in zip(filtered[channel::bpp], previous[channel::bpp], strict=True):
            distance_left = up - corner
            distance_up = left - corner
            distance_corner = abs(distance_left + distance_up)
            distance_left = abs(distance_left)
            distance_up = abs(distance_up)
            if distance_left > distance_up or distance_left > distance_corner:
                left = up if distance_up <= distance_corner else corner
            left = (value + left) & 0xFF
            corner = up
            output.append(left)
        row[channel::bpp] = output
    return row


def _unfilter_row(filtered: bytes, previous: bytes, bpp: int, filter_type: int) -> bytes | bytearray:
    if filter_type > 4:
        raise ImageOptimizationError(f"unsupported PNG filter type {filter_type}")
    if filter_type == 0:
        return filtered
    if filter_type == 1:
        return _unfilter_sub(filtered, bpp)
    previous = previous or bytes(len(filtered))
    if filter_type == 2:
        low, high, _even, _alternate = _byte_masks(len(filtered))
        value = _add_bytes(int.from_bytes(filtered, "little"), int.from_bytes(previous, "little"), low, high)
        return value.to_bytes(len(filtered), "little")
    if filter_type == 3:
        return _unfilter_average(filtered, previous, bpp)
    return _unfilter_paeth(filtered, previous, bpp)


# Distance to zero of each residual read as a signed byte: the score of a row is the sum over its bytes.
_RESIDUAL_COST = bytes(min(value, 256 - value) for value in range(256))


def _filter_candidate(row: bytes | bytearray, previous: bytes | bytearray, bpp: int, filter_type: int) -> bytes:
    if filter_type == 0:
        return bytes(row)
    length = len(row)
    low, high, even, _alternate = _byte_masks(length)
    whole = low | high
    value = int.from_bytes(row, "little")
    up = int.from_bytes(previous, "little")
    left = value << 8 * bpp & whole
    if filter_type == 1:
        predictor = left
    elif filter_type == 2:
        predictor = up
    elif filter_type == 3:
        predictor = (left & up) + (((left ^ up) & even) >> 1)
    else:
        predictor = _paeth_predictor(left, up, up << 8 * bpp & whole, length)
    return _subtract_bytes(value, predictor, low, high).to_bytes(length, "little")


def _best_filter(row: bytes | bytearray, previous: bytes, bpp: int, source_type: int, source: bytes) -> tuple[int, bytes]:
    """The filter with the lowest score (the first one on a tie). `source` is the row as filtered in the file."""
    best_type, best_data, best_score = 0, b"", -1
    for kind in range(5):
        encoded = source if kind == source_type else _filter_candidate(row, previous, bpp, kind)
        score = sum(encoded.translate(_RESIDUAL_COST))
        if best_score < 0 or score < best_score:
            best_type, best_data, best_score = kind, encoded, score
        if best_score == 0:
            break
    return best_type, best_data


def _pass_geometry(width: int, height: int, interlace: int) -> Iterable[tuple[int, int, int, int, int, int]]:
    if interlace == 0:
        yield 0, 0, 1, 1, width, height
        return
    # Adam7: (x start, y start, x step, y step).
    for x0, y0, dx, dy in ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8),
                           (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)):
        pw = 0 if width <= x0 else (width - x0 + dx - 1) // dx
        ph = 0 if height <= y0 else (height - y0 + dy - 1) // dy
        if pw and ph:
            yield x0, y0, dx, dy, pw, ph


def _png_expected_size(width: int, height: int, channels: int, bit_depth: int, interlace: int) -> int:
    total = 0
    for _x, _y, _dx, _dy, pw, ph in _pass_geometry(width, height, interlace):
        row_bytes = (pw * channels * bit_depth + 7) // 8
        total += ph * (row_bytes + 1)
    if total > MAX_DECODED_BYTES:
        raise ImageOptimizationError(f"decoded PNG would exceed {MAX_DECODED_BYTES:,} bytes")
    return total


def _rebuild_png_filters(raw: bytes, width: int, height: int, channels: int,
                         bit_depth: int, interlace: int) -> bytes:
    result = bytearray()
    offset = 0
    bpp = max(1, (channels * bit_depth + 7) // 8)
    for _x, _y, _dx, _dy, pass_width, pass_height in _pass_geometry(width, height, interlace):
        row_bytes = (pass_width * channels * bit_depth + 7) // 8
        previous = b""
        for _row_index in range(pass_height):
            end = offset + 1 + row_bytes
            if end > len(raw):
                raise ImageOptimizationError("PNG decompressed scanlines end unexpectedly")
            filter_type = raw[offset]
            filtered = raw[offset + 1:end]
            reconstructed = _unfilter_row(filtered, previous, bpp, filter_type)
            best_type, best_data = _best_filter(reconstructed, previous, bpp, filter_type, filtered)
            result.append(best_type)
            result.extend(best_data)
            previous = bytes(reconstructed)
            offset = end
    if offset != len(raw):
        raise ImageOptimizationError("PNG contains unexpected decompressed scanline data")
    return bytes(result)


def _smallest_deflate(data: bytes, best: bytes) -> bytes:
    """The shortest level-9 zlib stream of `data`, or `best` when none is shorter.

    Z_FIXED is not tried: Z_DEFAULT_STRATEGY finds the same matches and already uses fixed codes in each block
    where they are shorter.
    """
    for strategy in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED, zlib.Z_RLE, zlib.Z_HUFFMAN_ONLY):
        best = _deflate_if_shorter(data, strategy, best)
    return best


def _deflate_if_shorter(data: bytes, strategy: int, best: bytes) -> bytes:
    """Compress in steps and give up as soon as the output is as long as `best`."""
    compressor = zlib.compressobj(level=9, method=zlib.DEFLATED, wbits=15, memLevel=9, strategy=strategy)
    output = bytearray()
    for start in range(0, len(data), DEFLATE_STEP):
        output += compressor.compress(data[start:start + DEFLATE_STEP])
        if len(output) >= len(best):
            return best
    output += compressor.flush(zlib.Z_FINISH)
    return bytes(output) if len(output) < len(best) else best


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF))


def _inflate_metadata_stream(compressed: bytes) -> bytes | None:
    """Inflate a PNG ancillary zlib stream within a strict metadata-size limit."""
    inflater = zlib.decompressobj()
    try:
        expanded = inflater.decompress(compressed, MAX_METADATA_BYTES + 1)
        if len(expanded) > MAX_METADATA_BYTES or inflater.unconsumed_tail:
            return None
        expanded += inflater.flush()
    except zlib.error:
        return None
    if len(expanded) > MAX_METADATA_BYTES or not inflater.eof or inflater.unused_data:
        return None
    return expanded


def _metadata_stream_start(kind: bytes, payload: bytes) -> int | None:
    """Where the zlib stream of an iCCP, zTXt or iTXt payload starts; None when it has none we can read."""
    separator = payload.find(b'\x00')
    if separator < 1 or separator > 79:
        return None
    if kind != b'iTXt':
        # Profile name (iCCP) or keyword (zTXt) NUL, compression method 0, zlib stream.
        return separator + 2 if payload[separator + 1:separator + 2] == b'\x00' else None
    # Keyword NUL, compression flag, method, language NUL, translated keyword NUL, text.
    if payload[separator + 1:separator + 3] != b'\x01\x00':
        return None
    language_end = payload.find(b'\x00', separator + 3)
    translated_end = payload.find(b'\x00', language_end + 1) if language_end >= 0 else -1
    return translated_end + 1 if translated_end >= 0 else None


def _optimise_png_compressed_metadata(kind: bytes, payload: bytes) -> bytes:
    """Recompress iCCP/zTXt/iTXt payloads without changing their uncompressed contents."""
    if kind not in (b'iCCP', b'zTXt', b'iTXt'):
        return payload
    start = _metadata_stream_start(kind, payload)
    if start is None or start >= len(payload):
        return payload
    expanded = _inflate_metadata_stream(payload[start:])
    if expanded is None:
        return payload
    return payload[:start] + _smallest_deflate(expanded, payload[start:])


_PNG_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_PNG_DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}


def _png_layout(ihdr: bytes) -> tuple[int, int, int, int, int]:
    """Validate IHDR and return (width, height, channels, bit depth, interlace)."""
    if len(ihdr) != 13:
        raise ImageOptimizationError("PNG IHDR must contain 13 bytes")
    width, height, bit_depth, color_type, compression, filtering, interlace = struct.unpack(">IIBBBBB", ihdr)
    if not width or not height or color_type not in _PNG_CHANNELS:
        raise ImageOptimizationError("PNG has invalid dimensions or colour type")
    if compression != 0 or filtering != 0 or interlace not in (0, 1):
        raise ImageOptimizationError("PNG uses unsupported compression, filter or interlace method")
    if bit_depth not in _PNG_DEPTHS[color_type]:
        raise ImageOptimizationError("PNG has an invalid bit depth for its colour type")
    return width, height, _PNG_CHANNELS[color_type], bit_depth, interlace


def _inflate_png_scanlines(compressed: bytes, expected: int) -> bytes:
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(compressed, expected + 1)
        if inflater.unconsumed_tail:
            raise ImageOptimizationError("PNG decompressed data exceeds its declared dimensions")
        raw += inflater.flush()
    except zlib.error as exc:
        raise ImageOptimizationError(f"PNG image stream is invalid: {exc}") from exc
    if len(raw) != expected or not inflater.eof or inflater.unused_data:
        raise ImageOptimizationError("PNG image stream length does not match its dimensions")
    return raw


def _rebuild_png(chunks: list[tuple[bytes, bytes, bytes]], idat: bytes) -> tuple[bytes, bool]:
    """The PNG with `idat` as its image stream and compact metadata, and whether any metadata changed."""
    rebuilt = bytearray(PNG_SIGNATURE)
    inserted = False
    metadata_changed = False
    for kind, payload, original in chunks:
        if kind == b"IDAT":
            if not inserted:
                for start in range(0, len(idat), IDAT_CHUNK_SIZE):
                    rebuilt.extend(_png_chunk(b"IDAT", idat[start:start + IDAT_CHUNK_SIZE]))
                inserted = True
            continue
        metadata = _optimise_png_compressed_metadata(kind, payload)
        if metadata != payload:
            metadata_changed = True
            rebuilt.extend(_png_chunk(kind, metadata))
        else:
            rebuilt.extend(original)
    return bytes(rebuilt), metadata_changed


def optimize_png(data: bytes) -> tuple[bytes, str]:
    chunks, trailing = _png_chunks(data)
    layout = _png_layout(chunks[0][1])
    expected = _png_expected_size(*layout)
    compressed = b"".join(payload for kind, payload, _raw in chunks if kind == b"IDAT")
    raw = _inflate_png_scanlines(compressed, expected)
    filtered = _rebuild_png_filters(raw, *layout)
    best = _smallest_deflate(raw, compressed)
    if filtered != raw:  # Equal when the file already has the best filters: do not compress the same bytes twice.
        best = _smallest_deflate(filtered, best)
    # Bytes after IEND are not part of a PNG image. Dropping them is lossless for the decoded image.
    output, metadata_changed = _rebuild_png(chunks, best)
    if len(output) < len(data):
        return output, "png-filter-and-deflate" + ("-metadata" if metadata_changed else "")
    if trailing:
        # Even if the image stream itself does not shrink, invalid trailing bytes can be removed.
        return data[:-len(trailing)], "png-trailing-data-removal"
    return data, "already-compact"


# --------------------------------------------------------------------------- SVG: conservative XML whitespace compaction

_SVG_TEXT_CONTEXTS = {
    "text", "tspan", "textpath", "title", "desc", "style", "script",
    "foreignobject", "metadata", "a",
}
_SVG_XML_SPACE = re.compile(r"\bxml:space\s*=\s*([\"'])(.*?)\1", re.DOTALL)


def _svg_tag_name(token: str) -> str:
    """Return a lower-case local element name from an already isolated XML tag token."""
    body = token[1:-1].strip()
    if body.startswith("/"):
        body = body[1:].lstrip()
    if body.endswith("/"):
        body = body[:-1].rstrip()
    name = body.split(None, 1)[0] if body else ""
    return name.rsplit(":", 1)[-1].lower()


def _svg_tag_end(source: str, start: int) -> int:
    """Find a tag's closing `>` while respecting quoted attribute values."""
    quote = ""
    for index in range(start + 1, len(source)):
        char = source[index]
        if quote:
            if char == quote:
                quote = ""
        elif char in ("'", '"'):
            quote = char
        elif char == ">":
            return index + 1
    raise ImageOptimizationError("SVG contains an unterminated XML tag")


def _svg_root_tag(data: bytes) -> str:
    """Parse an SVG safely and return its expanded root tag; reject DTD/entity declarations."""
    if len(data) > MAX_INPUT_BYTES:
        raise ImageOptimizationError(f"SVG exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB safety limit")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ImageOptimizationError("UTF-16 SVG is valid but is left unchanged by the UTF-8-only optimiser")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImageOptimizationError("SVG is not valid UTF-8; it is left unchanged") from exc
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ImageOptimizationError("SVG with a DOCTYPE or entity declaration is not rewritten")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ImageOptimizationError(f"SVG XML is malformed: {exc}") from exc
    tag = root.tag
    if not isinstance(tag, str):
        raise ImageOptimizationError("SVG root element is invalid")
    if tag.startswith("{"):
        namespace, local = tag[1:].split("}", 1)
        if namespace != "http://www.w3.org/2000/svg" or local.lower() != "svg":
            raise ImageOptimizationError("XML root is not an SVG in the standard SVG namespace")
    elif tag.lower() != "svg":
        raise ImageOptimizationError("XML root element is not <svg>")
    return tag


def _compact_svg_xml(source: str) -> str:
    """Remove indentation-only XML text nodes outside text-bearing SVG elements.

    This is deliberately not a general SVG optimiser: no path coordinates, numeric values,
    attributes, CSS, comments, namespaces or metadata are rewritten.
    """
    output: list[str] = []
    # Each stack item carries the local name and inherited xml:space preservation state.
    stack: list[tuple[str, bool]] = []
    pos = 0
    length = len(source)
    while pos < length:
        if source[pos] != "<":
            end = source.find("<", pos)
            if end < 0:
                end = length
            text = source[pos:end]
            preserve = bool(stack and stack[-1][1])
            if preserve or text.strip():
                output.append(text)
            pos = end
            continue

        if source.startswith("<!--", pos):
            end = source.find("-->", pos + 4)
            if end < 0:
                raise ImageOptimizationError("SVG contains an unterminated XML comment")
            # Keep all comments: they may carry copyright/licensing information.
            output.append(source[pos:end + 3])
            pos = end + 3
            continue

        if source.startswith("<![CDATA[", pos):
            end = source.find("]]>", pos + 9)
            if end < 0:
                raise ImageOptimizationError("SVG contains an unterminated CDATA section")
            output.append(source[pos:end + 3])
            pos = end + 3
            continue

        if source.startswith("<?", pos):
            end = source.find("?>", pos + 2)
            if end < 0:
                raise ImageOptimizationError("SVG contains an unterminated processing instruction")
            output.append(source[pos:end + 2])
            pos = end + 2
            continue

        if source.startswith("<!", pos):
            # DTD/entity declarations were rejected before parsing. Do not guess at other
            # declaration syntax; let the source remain unchanged instead.
            raise ImageOptimizationError("SVG contains an unsupported XML declaration")

        end = _svg_tag_end(source, pos)
        token = source[pos:end]
        is_closing = token.startswith("</")
        if is_closing:
            if stack:
                stack.pop()
        else:
            name = _svg_tag_name(token)
            if name and not token[:-1].rstrip().endswith("/"):
                inherited_preserve = stack[-1][1] if stack else False
                space_attr = _SVG_XML_SPACE.search(token)
                if space_attr:
                    policy = space_attr.group(2).strip().lower()
                    if policy == "preserve":
                        inherited_preserve = True
                    elif policy == "default":
                        inherited_preserve = False
                preserve = inherited_preserve or name in _SVG_TEXT_CONTEXTS
                stack.append((name, preserve))
        output.append(token)
        pos = end

    return "".join(output)


def optimize_svg(data: bytes) -> tuple[bytes, str]:
    """Minify only insignificant SVG XML formatting; preserve rendered and textual content."""
    _svg_root_tag(data)
    had_utf8_bom = data.startswith(b"\xef\xbb\xbf")
    source = data.decode("utf-8-sig")
    compact = _compact_svg_xml(source)
    if compact == source:
        return data, "already-compact"
    candidate = compact.encode("utf-8")
    if had_utf8_bom:
        candidate = b"\xef\xbb\xbf" + candidate
    # Parse the candidate again before allowing it into the output tree.
    _svg_root_tag(candidate)
    if len(candidate) >= len(data):
        return data, "already-compact"
    return candidate, "svg-xml-whitespace-compaction"


# --------------------------------------------------------------------------- JPEG: lossless marker/table compaction

def _jpeg_table_payload(marker: int, payload: bytes, seen: dict[tuple[int, int], bytes]) -> bytes:
    kept = bytearray()
    pos = 0
    while pos < len(payload):
        start = pos
        if marker == 0xDB:  # DQT: precision/id + 64 or 128 quantisation values.
            info = payload[pos]
            pos += 1
            precision, table_id = info >> 4, info & 0x0F
            if precision not in (0, 1) or table_id > 3:
                raise ImageOptimizationError("JPEG has an invalid DQT table header")
            size = 64 * (precision + 1)
            if pos + size > len(payload):
                raise ImageOptimizationError("JPEG has a truncated DQT table")
            pos += size
            key = (precision, table_id)
        else:  # DHT: class/id + 16 code counts + symbol list.
            if pos + 17 > len(payload):
                raise ImageOptimizationError("JPEG has a truncated DHT table")
            info = payload[pos]
            table_class, table_id = info >> 4, info & 0x0F
            if table_class not in (0, 1) or table_id > 3:
                raise ImageOptimizationError("JPEG has an invalid DHT table header")
            count = sum(payload[pos + 1:pos + 17])
            pos += 17 + count
            if pos > len(payload):
                raise ImageOptimizationError("JPEG has a truncated DHT symbols list")
            key = (table_class, table_id)
        definition = payload[start:pos]
        if seen.get(key) != definition:
            kept.extend(definition)
            seen[key] = definition
    return bytes(kept)


def _jpeg_next_scan_marker(data: bytes, start: int) -> int:
    pos = start
    while pos < len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker_start = pos
        pos += 1
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            break
        marker = data[pos]
        if marker == 0x00 or 0xD0 <= marker <= 0xD7:
            pos += 1
            continue
        return marker_start
    raise ImageOptimizationError("JPEG scan has no terminating marker")


def optimize_jpeg(data: bytes) -> tuple[bytes, str]:
    if not data.startswith(b"\xff\xd8"):
        raise ImageOptimizationError("invalid JPEG SOI marker")
    output = bytearray(data[:2])
    pos = 2
    quant_tables: dict[tuple[int, int], bytes] = {}
    huffman_tables: dict[tuple[int, int], bytes] = {}
    saw_eoi = False
    saw_frame = False
    saw_scan = False
    while pos < len(data):
        if data[pos] != 0xFF:
            raise ImageOptimizationError("JPEG marker stream is malformed")
        start = pos
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos >= len(data):
            raise ImageOptimizationError("truncated JPEG marker")
        marker = data[pos]
        marker_code_pos = pos
        pos += 1
        if marker == 0xD9:  # EOI
            output.extend(data[start:pos])
            saw_eoi = True
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            output.extend(data[start:pos])
            continue
        if pos + 2 > len(data):
            raise ImageOptimizationError("truncated JPEG segment length")
        segment_length = struct.unpack_from(">H", data, pos)[0]
        if segment_length < 2 or pos + segment_length > len(data):
            raise ImageOptimizationError("invalid JPEG segment length")
        payload_start = pos + 2
        segment_end = pos + segment_length
        payload = data[payload_start:segment_end]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            saw_frame = True
        if marker == 0xDB:
            payload = _jpeg_table_payload(marker, payload, quant_tables)
        elif marker == 0xC4:
            payload = _jpeg_table_payload(marker, payload, huffman_tables)
        if marker in (0xDB, 0xC4) and not payload:
            pos = segment_end
            continue
        prefix = data[start:marker_code_pos]
        if marker in (0xDB, 0xC4):
            new_length = len(payload) + 2
            if new_length > 0xFFFF:
                raise ImageOptimizationError("rebuilt JPEG table segment is too large")
            output.extend(prefix + bytes((marker,)) + struct.pack(">H", new_length) + payload)
        else:
            output.extend(data[start:segment_end])
        pos = segment_end
        if marker == 0xDA:  # SOS: entropy-coded data until the next unstuffed marker.
            saw_scan = True
            marker_pos = _jpeg_next_scan_marker(data, pos)
            output.extend(data[pos:marker_pos])
            pos = marker_pos
    if not saw_eoi:
        raise ImageOptimizationError("JPEG has no EOI marker")
    if not saw_frame or not saw_scan:
        raise ImageOptimizationError("JPEG is missing its frame or scan header")
    # Bytes after EOI are padding or unrelated trailing data, not part of the decoded JPEG.
    compact = bytes(output)
    if len(compact) < len(data):
        return compact, "jpeg-table-deduplication-and-tail-cleanup"
    return data, "already-compact"


# --------------------------------------------------------------------------- WebP: lossless RIFF container validation and compaction

def optimize_webp(data: bytes) -> tuple[bytes, str]:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ImageOptimizationError("invalid WebP RIFF header")
    riff_size = struct.unpack_from("<I", data, 4)[0]
    riff_end = 8 + riff_size
    if riff_end > len(data) or riff_size < 4:
        raise ImageOptimizationError("WebP RIFF size exceeds the file or is invalid")
    pos = 12
    has_image_data = False
    while pos < riff_end:
        if pos + 8 > riff_end:
            raise ImageOptimizationError("truncated WebP chunk header")
        chunk_type = data[pos:pos + 4]
        chunk_size = struct.unpack_from("<I", data, pos + 4)[0]
        padded_size = chunk_size + (chunk_size & 1)
        end = pos + 8 + padded_size
        if end > riff_end:
            raise ImageOptimizationError("truncated WebP chunk payload")
        if chunk_type in (b"VP8 ", b"VP8L", b"ANMF"):
            has_image_data = True
        pos = end
    if not has_image_data:
        raise ImageOptimizationError("WebP has no VP8/VP8L image or animation frame data")
    if pos != riff_end:
        raise ImageOptimizationError("WebP chunks do not end at the RIFF boundary")
    if riff_end < len(data):
        # Only bytes outside the declared RIFF container are removed.
        return data[:riff_end], "webp-riff-tail-cleanup"
    return data, "already-compact"


# --------------------------------------------------------------------------- format dispatch and static-folder integration

def detect_format(data: bytes) -> str | None:
    if data.startswith(PNG_SIGNATURE):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def optimize_bytes(data: bytes, suffix: str, cache: PngCache | None = None) -> tuple[bytes, str, str]:
    """Return (possibly smaller bytes, detected format, method). Never transcodes or resizes."""
    if len(data) > MAX_INPUT_BYTES:
        raise ImageOptimizationError(f"file exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB safety limit")
    image_format = detect_format(data)
    suffix = suffix.lower()
    allowed = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp", ".svg": "svg"}
    if image_format is None and suffix == ".svg":
        image_format = "svg"
    if image_format is None:
        raise ImageOptimizationError("file signature is not PNG, JPEG, WebP or SVG")
    if allowed.get(suffix) != image_format:
        raise ImageOptimizationError(f"extension {suffix or '(none)'} does not match detected {image_format.upper()} data")
    if image_format == "png":
        result, method = cache.optimize(data) if cache is not None else optimize_png(data)
    elif image_format == "jpeg":
        result, method = optimize_jpeg(data)
    elif image_format == "webp":
        result, method = optimize_webp(data)
    else:
        result, method = optimize_svg(data)
    if len(result) > len(data):
        return data, image_format, "kept-original-no-growth"
    return result, image_format, method


def _write_atomic(path: Path, data: bytes) -> None:
    """Publish one complete file in the destination directory, never a partial image."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        # mkstemp creates mode 0600. Static assets must remain readable by the web server,
        # matching the normal 0644 mode used by build.py for copied public files.
        os.chmod(temporary, 0o644)
        Path(temporary).replace(path)
    except Exception:
        with contextlib.suppress(OSError):
            Path(temporary).unlink(missing_ok=True)
        raise


class PngCache:
    """Results of earlier builds, so a PNG that has not changed is not processed again.

    One file per source image, named by the SHA-256 of its bytes, of this module and of the zlib version: a change in
    any of them is a new name, never a stale result. An entry holds the method, the SHA-256 of the result and the
    result itself, which is empty for an image that was already compact. A damaged entry is ignored. The folder can be
    deleted at any time, and a folder that cannot be written only means that nothing is remembered.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = Path(folder)
        self._used: set[str] = set()
        self._engine = hashlib.sha256(Path(__file__).read_bytes() + zlib.ZLIB_RUNTIME_VERSION.encode()).digest()

    def optimize(self, data: bytes) -> tuple[bytes, str]:
        """The same answer as optimize_png(), from the cache when it is there."""
        name = hashlib.sha256(self._engine + data).hexdigest()
        self._used.add(name)
        known = self._read(name, data)
        if known is not None:
            return known
        result, method = optimize_png(data)
        self._write(name, b"" if result == data else result, method)
        return result, method

    def _read(self, name: str, data: bytes) -> tuple[bytes, str] | None:
        try:
            method, digest, result = (self.folder / name).read_bytes().split(b"\n", 2)
        except (OSError, ValueError):
            return None
        if hashlib.sha256(method + result).hexdigest().encode() != digest:
            return None
        return result or data, method.decode("ascii", "replace")

    def _write(self, name: str, result: bytes, method: str) -> None:
        digest = hashlib.sha256(method.encode() + result).hexdigest().encode()
        with contextlib.suppress(OSError):
            self.folder.mkdir(parents=True, exist_ok=True)
            ignore = self.folder / ".gitignore"
            if not ignore.exists():
                ignore.write_text("*\n", encoding="utf-8")
            _write_atomic(self.folder / name, b"\n".join((method.encode(), digest, result)))

    def prune(self) -> None:
        """Forget the images that this build did not use."""
        with contextlib.suppress(OSError):
            for path in self.folder.iterdir():
                if re.fullmatch(r"[0-9a-f]{64}", path.name) and path.name not in self._used:
                    path.unlink()


def optimize_static_file(source: Path, target: Path, report: ImageReport, relative: str,
                         cache: PngCache | None = None) -> None:
    original = source.read_bytes()
    try:
        optimized, image_format, method = optimize_bytes(original, source.suffix, cache)
    except ImageOptimizationError as exc:
        _write_atomic(target, original)
        report.add(ImageResult(relative, source.suffix.lower().lstrip(".") or "unknown", len(original), len(original),
                                "skipped", "copy-original", str(exc)))
        return
    _write_atomic(target, optimized)
    status = "optimized" if len(optimized) < len(original) else "unchanged"
    report.add(ImageResult(relative, image_format, len(original), len(optimized), status, method))


def optimize_tree(source: Path, target: Path) -> ImageReport:
    """Publish a clean mirror of source at target, optimising eligible images in a staging tree.

    Existing output is replaced only after the complete source tree has been copied successfully. This
    prevents stale files from previous runs and preserves the previous output if a source read or image
    validation fails midway through the operation.
    """
    source, target = Path(source), Path(target)
    if not source.is_dir():
        raise ImageOptimizationError(f"static source directory does not exist: {source}")
    source_resolved = source.resolve()
    target_resolved = target.resolve()
    if source_resolved == target_resolved or source_resolved in target_resolved.parents or target_resolved in source_resolved.parents:
        raise ImageOptimizationError("source and output directories must not contain one another")
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ImageOptimizationError(f"output path must be a real directory, not a file or symbolic link: {target}")

    target.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.stage-", dir=str(target.parent)))
    backup: Path | None = None
    report = ImageReport()
    try:
        for path in sorted(source.rglob("*")):
            if path.is_symlink():
                raise ImageOptimizationError(f"static tree contains a symbolic link; refusing to follow it: {path}")
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix.lower() in IMAGE_SUFFIXES:
                optimize_static_file(path, destination, report, relative.as_posix())
            else:
                destination.write_bytes(path.read_bytes())

        # Match normal static-directory permissions; mkdtemp itself starts private (0700).
        os.chmod(stage, 0o755)
        if target.exists():
            backup = Path(tempfile.mkdtemp(prefix=f".{target.name}.backup-", dir=str(target.parent)))
            backup.rmdir()
            os.replace(target, backup)
        try:
            os.replace(stage, target)
        except Exception:
            if backup is not None and backup.exists() and not target.exists():
                os.replace(backup, target)
                backup = None
            raise
        if backup is not None:
            # The new output is already installed. Backup cleanup must not turn a successful
            # publication into a reported failure or tempt a caller to retry over valid output.
            shutil.rmtree(backup, ignore_errors=True)
            backup = None
        return report
    except Exception:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        if backup is not None and backup.exists() and not target.exists():
            os.replace(backup, target)
        raise


def _human_bytes(value: int) -> str:
    return f"{value:,} B"


def run_cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lossless, standard-library-only PNG/JPEG/WebP/SVG static image optimiser.")
    parser.add_argument("--source", type=Path, default=Path("src/static"), help="source static folder (default: src/static)")
    parser.add_argument("--out", type=Path, required=True, help="required output folder; choose a separate directory")
    args = parser.parse_args(argv)
    try:
        report = optimize_tree(args.source, args.out)
    except (OSError, ImageOptimizationError) as exc:
        print(f"IMAGE OPTIMIZER FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"Images scanned: {report.files}; optimised: {report.optimized}; unchanged: {report.unchanged}; skipped: {report.skipped}")
    print(f"Image bytes: {_human_bytes(report.before)} -> {_human_bytes(report.after)}; saved: {_human_bytes(report.saved)}")
    for item in report.results:
        state = item.status.upper()
        message = f"{item.path}: {state}, {_human_bytes(item.before)} -> {_human_bytes(item.after)} ({item.saved:+,} B)"
        if item.detail:
            message += f" — {item.detail}"
        else:
            message += f" — {item.method}"
        print(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(run_cli())
