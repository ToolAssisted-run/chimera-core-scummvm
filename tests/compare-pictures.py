#!/usr/bin/env python3
"""Two pictures, the same pixels? Each may be a 32-bit TGA (stored top-down
or bottom-up: run-native writes the one, chimera-run the other) or a PNG
(what Chimera's window saves). Alpha is not compared.

usage: compare-pictures.py [--region x,y,w,h] [--shown X:Y] <a> <b>   (exit 0 when the same)

--region compares that rectangle of the two pictures only.

--shown says that <b> is a screenshot Chimera's window saved of <a> shown in
the shape X:Y (4:3, say). The window saves a screenshot in the shape the
picture is shown in (Chimera issue 697): one side keeps the machine's pixels
and the other is grown to that shape, each of its rows (or columns) the
machine's one nearest to it, and a picture already in that shape is saved as
it is. So <b> must be that size, and each of its rows (or columns) the one
of <a>'s nearest to it; where two are as near, either.
"""
import struct
import sys
import zlib


def tga(d):
    w, h = struct.unpack("<HH", d[12:16])
    if d[16] != 32:
        sys.exit(f"a TGA of {d[16]} bits a pixel")
    px = d[18 + d[0]:18 + d[0] + w * h * 4]
    lines = [bytes(b for i, b in enumerate(px[y * w * 4:(y + 1) * w * 4]) if i % 4 != 3) for y in range(h)]
    if not d[17] & 0x20:
        lines.reverse()
    # BGR to RGB
    lines = [bytes(v for x in range(0, len(l), 3) for v in (l[x + 2], l[x + 1], l[x])) for l in lines]
    return w, h, lines


def png(d):
    pos, idat, w = 8, b"", 0
    while pos < len(d):
        n = struct.unpack(">I", d[pos:pos + 4])[0]
        kind, body = d[pos + 4:pos + 8], d[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
            if depth != 8 or ctype not in (2, 6) or inter:
                sys.exit(f"a PNG this script does not read (depth {depth}, colour type {ctype}, interlace {inter})")
            bpp = 3 if ctype == 2 else 4
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    lines = []
    for y in range(h):
        f = raw[y * (stride + 1)]
        cur = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = cur[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                cur[i] = (cur[i] + a) & 255
            elif f == 2:
                cur[i] = (cur[i] + b) & 255
            elif f == 3:
                cur[i] = (cur[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                cur[i] = (cur[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = cur
        lines.append(bytes(v for x in range(0, stride, bpp) for v in cur[x:x + 3]))
    return w, h, lines


def read(path):
    d = open(path, "rb").read()
    return png(d) if d[:8] == b"\x89PNG\r\n\x1a\n" else tga(d)


def shown_size(w, h, sx, sy):
    # Chimera's DisplayFit::shotSize: the side that would shrink keeps its
    # pixels, the other grows to the shape (rounded half away from zero)
    wide, tall = h * sx / sy, w * sy / sx
    if wide > w:
        return int(wide + 0.5), h
    return w, int(tall + 0.5)


def nearest(i, n, m):
    # the rows (or columns) of n nearest to the middle of row i of m:
    # one, or two where the middle is on the line between them
    t, d = (2 * i + 1) * n, 2 * m
    j = t // d
    return (j - 1, j) if t % d == 0 and j > 0 else (min(j, n - 1),)


def grown(a, w, h):
    # does <a> grown to w x h, row (and column) nearest, give each picture
    # this can be? Returns the rows of <b> it cannot be.
    aw, ah, al = a
    def ok(y, line):
        rows = [al[j] for j in nearest(y, ah, h)]
        if w == aw:
            return line in rows
        for x in range(w):
            px = line[x * 3:x * 3 + 3]
            if not any(r[c * 3:c * 3 + 3] == px for r in rows for c in nearest(x, aw, w)):
                return False
        return True
    return ok


args = sys.argv[1:]
region = None
shown = None
while args and args[0] in ("--region", "--shown"):
    if args[0] == "--region":
        region = [int(v) for v in args[1].split(",")]
    else:
        shown = [int(v) for v in args[1].split(":")]
    args = args[2:]
a, b = read(args[0]), read(args[1])
if shown:
    w, h = shown_size(a[0], a[1], shown[0], shown[1])
    if b[:2] != (w, h):
        sys.exit(f"{a[0]}x{a[1]} shown at {shown[0]}:{shown[1]} is saved {w}x{h}, not {b[0]}x{b[1]}")
    ok = grown(a, w, h)
    diff = sum(1 for y, line in enumerate(b[2]) if not ok(y, line))
    if diff:
        sys.exit(f"{diff} of {h} lines are not the reference's grown to {w}x{h}")
    print(f"{a[0]}x{a[1]} shown at {shown[0]}:{shown[1]}, saved {w}x{h}: each line the reference's nearest, every pixel the same")
    sys.exit(0)
if a[:2] != b[:2]:
    sys.exit(f"sizes differ: {a[:2]} and {b[:2]}")
if region:
    x, y, w, h = region
    la = [l[x * 3:(x + w) * 3] for l in a[2][y:y + h]]
    lb = [l[x * 3:(x + w) * 3] for l in b[2][y:y + h]]
    diff = sum(1 for p, q in zip(la, lb) if p != q)
    if diff:
        sys.exit(f"{diff} of the region's {h} lines differ")
    print(f"the {w}x{h} region at {x},{y}, every pixel the same")
else:
    diff = sum(1 for x, y in zip(a[2], b[2]) if x != y)
    if diff:
        sys.exit(f"{diff} of {a[1]} lines differ")
    print(f"{a[0]}x{a[1]}, every pixel the same")
