#!/usr/bin/env python3
"""Compare a reference screenshot with a screenshot of the changed screen and list where they differ.

Usage: shot_diff.py REFERENCE.png SHOT.png [--max-percent P] [--tolerance T]

Exit 0 MATCH (at most P percent of pixels differ; default 0), 1 DIFF, 3 COULD_NOT_COMPARE (never a pass).
Differing regions are listed in either of the first two cases. A channel counts as different when it is off by
more than T (default 8, for anti-aliasing). Reads 8-bit RGB or RGBA non-interlaced PNG, which is what browser
screenshots are. Reads the two files and writes only to stdout.
"""
import argparse
import struct
import sys
import zlib

MAX_PIXELS = 40_000_000  # ponytail: pure Python, a bigger capture takes too long; crop it
CELL = 16  # differing pixels in touching 16x16 cells are reported as one region


def read_png(path):
    """(width, height, rows of RGBA bytes). Raises OSError, ValueError, struct.error or zlib.error."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError(f"{path}: not a PNG")
    w, h, depth, color, _, _, interlace = struct.unpack(">IIBBBBB", data[16:29])
    if depth != 8 or color not in (2, 6) or interlace or not 0 < w * h <= MAX_PIXELS:
        raise ValueError(f"{path}: need 8-bit RGB or RGBA, not interlaced, at most {MAX_PIXELS} pixels")
    pos, idat = 8, bytearray()
    while pos + 8 <= len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind == b"IDAT":
            idat += data[pos + 8:pos + 8 + n]
        pos += n + 12
    bpp = 3 if color == 2 else 4
    stride = w * bpp
    raw = zlib.decompressobj().decompress(bytes(idat), (stride + 1) * h)
    if len(raw) != (stride + 1) * h:
        raise ValueError(f"{path}: truncated image data")
    rows, prev = [], bytearray(stride)
    for y in range(h):
        at = y * (stride + 1)
        kind, row = raw[at], bytearray(raw[at + 1:at + 1 + stride])
        if kind == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif kind == 2:
            row = bytearray((a + b) & 255 for a, b in zip(row, prev))
        elif kind == 3:
            for i in range(stride):
                row[i] = (row[i] + ((row[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif kind == 4:
            for i in range(stride):
                a, b, c = (row[i - bpp] if i >= bpp else 0), prev[i], (prev[i - bpp] if i >= bpp else 0)
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                row[i] = (row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif kind:
            raise ValueError(f"{path}: unknown row filter {kind}")
        prev = row
        if bpp == 3:
            full = bytearray(b"\xff") * (w * 4)
            for k in range(3):
                full[k::4] = row[k::3]
            row = full
        rows.append(bytes(row))
    return w, h, rows


def compare(ref, shot, tolerance):
    """(differing pixel count, regions as (x, y, width, height) in reading order) for two equal-sized row lists."""
    count, cells = 0, {}
    for y, (a, b) in enumerate(zip(ref, shot)):
        if a == b:
            continue
        for x in range(len(a) // 4):
            i = x * 4
            if a[i:i + 4] != b[i:i + 4] and any(abs(a[i + k] - b[i + k]) > tolerance for k in range(4)):
                count += 1
                box = cells.setdefault((x // CELL, y // CELL), [x, y, x, y])
                box[:] = min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)
    regions = []
    while cells:
        key, box = cells.popitem()
        todo = [key]
        while todo:
            cx, cy = todo.pop()
            for near in [(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]:
                other = cells.pop(near, None)
                if other:
                    todo.append(near)
                    box = [min(box[0], other[0]), min(box[1], other[1]), max(box[2], other[2]), max(box[3], other[3])]
        regions.append((box[0], box[1], box[2] - box[0] + 1, box[3] - box[1] + 1))
    return count, sorted(regions, key=lambda r: (r[1], r[0]))


def main(argv=None):
    """Print the verdict and the differing regions; return the exit code from the module docstring."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reference")
    ap.add_argument("shot")
    ap.add_argument("--max-percent", type=float, default=0.0)
    ap.add_argument("--tolerance", type=int, default=8)
    args = ap.parse_args(argv)
    try:
        rw, rh, ref = read_png(args.reference)
        sw, sh, shot = read_png(args.shot)
    except (OSError, ValueError, struct.error, zlib.error) as exc:
        print(f"COULD_NOT_COMPARE {exc}")
        return 3
    if (rw, rh) != (sw, sh):
        print(f"DIFF size: reference {rw}x{rh}, shot {sw}x{sh}; capture at the reference's viewport and scale")
        return 1
    count, regions = compare(ref, shot, args.tolerance)
    percent = 100.0 * count / (rw * rh)
    ok = percent <= args.max_percent
    print(f"{'MATCH' if ok else 'DIFF'} {count} pixels differ ({percent:.3f}%, tolerance {args.tolerance} of 255 per channel), {len(regions)} region(s)")
    for x, y, w, h in regions[:30]:
        print(f"  x={x} y={y} {w}x{h}")
    if len(regions) > 30:
        print(f"  and {len(regions) - 30} more region(s)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
