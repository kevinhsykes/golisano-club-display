"""A QR code generator in the standard library only, so the memo link needs no CDN and no dependency.

Byte mode, error correction level Q (25% recovery: a phone reading a TV from across the cafe
should still get it), versions 1-10, all eight masks scored by the standard penalty rules.

    qr.svg("https://example.org/moves.html?d=2026-12-09")  ->  an <svg> string

test/test_qr.py decodes every version produced here with an independent decoder.
"""
from __future__ import annotations

# --- Galois field GF(256), primitive polynomial 0x11D -------------------------------------
_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a, b):
    return 0 if (a == 0 or b == 0) else _EXP[_LOG[a] + _LOG[b]]


def _poly_mul(p, q):
    out = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            out[i + j] ^= _mul(a, b)
    return out


def _rs_remainder(data, n):
    """The n Reed-Solomon error-correction codewords for `data`."""
    g = [1]
    for i in range(n):
        g = _poly_mul(g, [1, _EXP[i]])
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, len(g)):
                rem[i + j] ^= _mul(g[j], c)
    return rem[len(data):]


# --- version tables (ISO/IEC 18004) --------------------------------------------------------
# Level Q: (error-correction codewords per block, [(blocks, data codewords per block), ...]).
_Q_BLOCKS = {
    1: (13, [(1, 13)]),
    2: (22, [(1, 22)]),
    3: (18, [(2, 17)]),
    4: (26, [(2, 24)]),
    5: (18, [(2, 15), (2, 16)]),
    6: (24, [(4, 19)]),
    7: (18, [(2, 14), (4, 15)]),
    8: (22, [(4, 18), (2, 19)]),
    9: (20, [(4, 16), (4, 17)]),
    10: (24, [(6, 19), (2, 20)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
          7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
_EC_LEVEL_Q = 0b11
_G15 = 0x537          # BCH generator for the 15-bit format word
_G15_MASK = 0x5412    # XOR mask applied to the format word
_G18 = 0x1F25         # BCH generator for the 18-bit version word


def _data_capacity(version):
    return sum(n * d for n, d in _Q_BLOCKS[version][1])


def _pick_version(nbytes):
    for v in range(1, 11):
        count_bits = 8 if v <= 9 else 16
        if 4 + count_bits + 8 * nbytes + 4 <= 8 * _data_capacity(v):
            return v
    raise ValueError(f"{nbytes} bytes is too long for a version 10 code at level Q")


def _bch(value, generator):
    while value.bit_length() >= generator.bit_length():
        value ^= generator << (value.bit_length() - generator.bit_length())
    return value


def _format_bits(mask):
    word = (_EC_LEVEL_Q << 3) | mask
    return ((word << 10) | _bch(word << 10, _G15)) ^ _G15_MASK


def _version_bits(version):
    return (version << 12) | _bch(version << 12, _G18)


_MASKS = [lambda i, j: (i + j) % 2 == 0,
          lambda i, j: i % 2 == 0,
          lambda i, j: j % 3 == 0,
          lambda i, j: (i + j) % 3 == 0,
          lambda i, j: (i // 2 + j // 3) % 2 == 0,
          lambda i, j: (i * j) % 2 + (i * j) % 3 == 0,
          lambda i, j: ((i * j) % 2 + (i * j) % 3) % 2 == 0,
          lambda i, j: ((i * j) % 3 + (i + j) % 2) % 2 == 0]


def _penalty(grid):
    n = len(grid)
    score = 0
    lines = list(grid) + [[grid[r][c] for r in range(n)] for c in range(n)]
    for line in lines:                                  # rule 1: runs of five or more
        run, prev = 0, None
        for cell in line:
            if cell == prev:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run, prev = 1, cell
        if run >= 5:
            score += 3 + (run - 5)
    for r in range(n - 1):                              # rule 2: 2x2 blocks
        for c in range(n - 1):
            a = grid[r][c]
            if a == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    p1 = [True, False, True, True, True, False, True, False, False, False, False]
    p2 = [False, False, False, False, True, False, True, True, True, False, True]
    for line in lines:                                  # rule 3: finder-like patterns
        for i in range(n - 10):
            if line[i:i + 11] == p1 or line[i:i + 11] == p2:
                score += 40
    dark = sum(sum(1 for cell in row if cell) for row in grid)
    score += int(abs(dark / (n * n) * 100 - 50) / 5) * 10   # rule 4: dark/light balance
    return score


def encode(text, version=None):
    """The module matrix for `text` (byte mode, level Q). True is dark."""
    data = text.encode("utf-8")
    v = version or _pick_version(len(data))
    count_bits = 8 if v <= 9 else 16
    bits = [0, 1, 0, 0]                                    # byte mode
    bits += [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for b in data:
        bits += [(b >> i) & 1 for i in range(7, -1, -1)]
    cap = 8 * _data_capacity(v)
    bits += [0] * min(4, cap - len(bits))
    while len(bits) % 8:
        bits.append(0)
    codewords = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    k = 0
    while len(codewords) < _data_capacity(v):
        codewords.append(pad[k % 2])
        k += 1

    ec_per_block, groups = _Q_BLOCKS[v]
    blocks, ecs, i = [], [], 0
    for n, d in groups:
        for _ in range(n):
            block = codewords[i:i + d]
            i += d
            blocks.append(block)
            ecs.append(_rs_remainder(block, ec_per_block))
    interleaved = []
    for col in range(max(len(b) for b in blocks)):
        interleaved += [b[col] for b in blocks if col < len(b)]
    for col in range(ec_per_block):
        interleaved += [b[col] for b in ecs]
    stream = [(b >> i) & 1 for b in interleaved for i in range(7, -1, -1)]

    size = 17 + 4 * v
    modules = [[None] * size for _ in range(size)]
    function = [[False] * size for _ in range(size)]      # finder, timing, alignment, format, version

    def put(r, c, dark):
        if 0 <= r < size and 0 <= c < size:
            modules[r][c] = dark
            function[r][c] = True

    def finder(r, c):                                      # finder plus its separator
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                dark = 0 <= dr <= 6 and 0 <= dc <= 6 and (
                    dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4))
                put(r + dr, c + dc, dark)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for i2 in range(8, size - 8):                          # timing patterns
        put(6, i2, i2 % 2 == 0)
        put(i2, 6, i2 % 2 == 0)
    for r in _ALIGN[v]:                                    # alignment patterns
        for c in _ALIGN[v]:
            # The three centres that sit on a finder corner are not drawn; the others are,
            # even where they overwrite the timing pattern.
            if (r == 6 and c == 6) or (r == 6 and c == size - 7) or (r == size - 7 and c == 6):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    put(r + dr, c + dc, max(abs(dr), abs(dc)) != 1)

    def place_format(mask):
        word = _format_bits(mask)
        for i2 in range(15):                               # vertical copy
            bit = bool((word >> i2) & 1)
            r = i2 if i2 < 6 else i2 + 1 if i2 < 8 else size - 15 + i2
            modules[r][8] = bit
            function[r][8] = True
        for i2 in range(15):                               # horizontal copy
            bit = bool((word >> i2) & 1)
            c = size - i2 - 1 if i2 < 8 else 15 - i2 if i2 < 9 else 15 - i2 - 1
            modules[8][c] = bit
            function[8][c] = True
        modules[size - 8][8] = True                        # the always-dark module
        function[size - 8][8] = True

    place_format(0)
    if v >= 7:                                             # version information, two blocks
        word = _version_bits(v)
        for i2 in range(18):
            bit = bool((word >> i2) & 1)
            modules[i2 // 3][i2 % 3 + size - 11] = bit
            function[i2 // 3][i2 % 3 + size - 11] = True
            modules[i2 % 3 + size - 11][i2 // 3] = bit
            function[i2 % 3 + size - 11][i2 // 3] = True

    row, inc, col, k = size - 1, -1, size - 1, 0           # data, zigzagging up and down
    while col > 0:
        if col <= 6:
            col -= 1
        while True:
            for c in (col, col - 1):
                if modules[row][c] is None:
                    modules[row][c] = bool(stream[k]) if k < len(stream) else False
                    k += 1
            row += inc
            if row < 0 or row >= size:
                row -= inc
                inc = -inc
                break
        col -= 2

    def masked(mask):
        out = [r[:] for r in modules]
        for r in range(size):
            for c in range(size):
                if not function[r][c] and _MASKS[mask](r, c):
                    out[r][c] = not out[r][c]
        # the format word belongs to the mask: rewrite it after the data modules
        word = _format_bits(mask)
        for i2 in range(15):
            bit = bool((word >> i2) & 1)
            out[i2 if i2 < 6 else i2 + 1 if i2 < 8 else size - 15 + i2][8] = bit
            out[8][size - i2 - 1 if i2 < 8 else 15 - i2 if i2 < 9 else 15 - i2 - 1] = bit
        out[size - 8][8] = True
        return out

    best = min(range(8), key=lambda m: _penalty(masked(m)))
    return [[bool(cell) for cell in r] for r in masked(best)]


def svg(text, module=8, quiet=4, dark="#0b1f2e", light="#ffffff", title="QR code"):
    """An <svg> string for `text`. `module` is the pixel size of one module."""
    grid = encode(text)
    n = len(grid)
    size = (n + 2 * quiet) * module
    paths, r = [], 0
    while r < n:
        c = 0
        while c < n:
            if grid[r][c]:
                start = c
                while c < n and grid[r][c]:
                    c += 1
                x, y, w = (start + quiet) * module, (r + quiet) * module, (c - start) * module
                paths.append(f"M{x} {y}h{w}v{module}h{-w}z")
            else:
                c += 1
        r += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}" '
            f'role="img" aria-label="{title}"><title>{title}</title>'
            f'<rect width="{size}" height="{size}" fill="{light}"/><path fill="{dark}" d="{"".join(paths)}"/></svg>')
