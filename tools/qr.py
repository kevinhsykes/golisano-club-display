"""A QR code encoder with no dependencies, so the TV can show a real code without a CDN.

Byte mode, error correction level M, versions 1-10 (up to 213 bytes), all eight masks tried
and the lowest-penalty one kept, as ISO/IEC 18004 specifies. tools/qr_test.py checks the
module matrix against the `qrcode` package when it is installed.

    from qr import matrix, svg
    m = matrix("https://example.com/")      # list of rows of 0/1, no quiet zone
    svg(m, scale=8, border=4)               # an <svg> string
"""

# EC level M: (ec codewords per block, [(block count, data codewords per block), ...])
BLOCKS_M = {
    1: (10, [(1, 16)]),
    2: (16, [(1, 28)]),
    3: (26, [(1, 44)]),
    4: (18, [(2, 32)]),
    5: (24, [(2, 43)]),
    6: (16, [(4, 27)]),
    7: (18, [(4, 31)]),
    8: (22, [(2, 38), (2, 39)]),
    9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
         7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
FORMAT_M = 0b00  # EC level bits for M


def _gf_tables():
    exp, log = [0] * 512, [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


EXP, LOG = _gf_tables()


def _mul(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def _rs_generator(n):
    g = [1]
    for i in range(n):
        g = [0] + g
        for j in range(len(g) - 1):
            g[j] = _mul(g[j], EXP[i]) ^ g[j + 1]
        g[-1] = _mul(g[-1], EXP[i])
    return g


def _rs_ec(data, n):
    """n error-correction codewords for one block of data codewords."""
    gen = _rs_generator(n)
    rem = list(data) + [0] * n
    for i in range(len(data)):
        coef = rem[i]
        if coef:
            for j, g in enumerate(gen):
                rem[i + j] ^= _mul(g, coef)
    return rem[len(data):]


def _bits(data):
    out = []
    for byte in data:
        out.extend((byte >> i) & 1 for i in range(7, -1, -1))
    return out


def _codewords(payload, version):
    ec_per_block, groups = BLOCKS_M[version]
    capacity = sum(n * k for n, k in groups)
    bits = [0, 1, 0, 0]                                   # byte mode
    count_bits = 8 if version <= 9 else 16                  # byte-mode character count width
    bits += [(len(payload) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    bits += _bits(payload)
    bits += [0] * min(4, capacity * 8 - len(bits))        # terminator
    while len(bits) % 8:
        bits.append(0)
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = [0xEC, 0x11]
    while len(data) < capacity:
        data.append(pad[(len(data) - len(bits) // 8) % 2])
    blocks, pos = [], 0
    for count, size in groups:
        for _ in range(count):
            blocks.append(data[pos:pos + size])
            pos += size
    ecs = [_rs_ec(b, ec_per_block) for b in blocks]
    out = []
    for i in range(max(len(b) for b in blocks)):
        for b in blocks:
            if i < len(b):
                out.append(b[i])
    for i in range(ec_per_block):
        for e in ecs:
            out.append(e[i])
    return out


def _new_matrix(version):
    size = version * 4 + 17
    return [[None] * size for _ in range(size)]


def _place_function_patterns(m, version):
    size = len(m)

    def finder(r, c):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                rr, cc = r + dr, c + dc
                if 0 <= rr < size and 0 <= cc < size:
                    inside = 0 <= dr <= 6 and 0 <= dc <= 6
                    ring = dr in (0, 6) or dc in (0, 6)
                    core = 2 <= dr <= 4 and 2 <= dc <= 4
                    m[rr][cc] = 1 if (inside and (ring or core)) else 0

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for i in range(8, size - 8):
        m[6][i] = 1 - (i % 2)
        m[i][6] = 1 - (i % 2)
    centers = ALIGN[version]
    for r in centers:
        for c in centers:
            if (r < 9 and c < 9) or (r < 9 and c > size - 10) or (r > size - 10 and c < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    m[r + dr][c + dc] = 1 if max(abs(dr), abs(dc)) != 1 else 0
    # Reserve the format areas so data placement skips them.
    for i in range(9):
        if m[8][i] is None:
            m[8][i] = 0
        if m[i][8] is None:
            m[i][8] = 0
    for i in range(8):
        m[8][size - 1 - i] = 0
        m[size - 1 - i][8] = 0
    if version >= 7:
        for i in range(6):
            for j in range(3):
                m[size - 11 + j][i] = 0
                m[i][size - 11 + j] = 0
    m[size - 8][8] = 1                                    # dark module, always on


def _place_data(m, codewords):
    """Fill the data modules in the standard two-column zigzag; returns the cells it wrote."""
    size = len(m)
    bits = _bits(codewords)
    cells = set()
    idx, upward = 0, True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for c in (col, col - 1):
                if m[row][c] is None:
                    m[row][c] = bits[idx] if idx < len(bits) else 0
                    cells.add((row, c))
                    idx += 1
        upward = not upward
        col -= 2
    return cells


def _mask(m, n, cells):
    """Apply mask `n` to the data cells only: function patterns and format bits are never masked."""
    f = [lambda r, c: (r + c) % 2 == 0,
         lambda r, c: r % 2 == 0,
         lambda r, c: c % 3 == 0,
         lambda r, c: (r + c) % 3 == 0,
         lambda r, c: (r // 2 + c // 3) % 2 == 0,
         lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
         lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
         lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0][n]
    return [[(1 - cell if f(r, c) else cell) if (r, c) in cells else cell
             for c, cell in enumerate(row)] for r, row in enumerate(m)]


def _format_bits(mask):
    data = (FORMAT_M << 3) | mask
    rem = data << 10
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= 0x537 << i
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version):
    rem = version << 12
    for i in range(5, -1, -1):
        if rem & (1 << (i + 12)):
            rem ^= 0x1F25 << i
    return (version << 12) | rem


def _apply_format(m, mask, version):
    """Write the 15 format bits twice: around the top-left finder and split along the other two."""
    size = len(m)
    bits = _format_bits(mask)
    for i in range(15):
        bit = (bits >> (14 - i)) & 1
        if i < 6:
            m[8][i] = bit
        elif i == 6:
            m[8][7] = bit
        elif i == 7:
            m[8][8] = bit
        elif i == 8:
            m[7][8] = bit
        else:
            m[14 - i][8] = bit
        if i < 7:
            m[size - 1 - i][8] = bit
        else:
            m[8][size - 15 + i] = bit
    if version >= 7:
        vb = _version_bits(version)
        for i in range(18):
            bit = (vb >> i) & 1
            m[size - 11 + i % 3][i // 3] = bit
            m[i // 3][size - 11 + i % 3] = bit


def _penalty(m):
    size = len(m)
    score = 0
    for line in list(m) + [list(col) for col in zip(*m)]:
        run, prev = 1, line[0]
        for cell in line[1:]:
            if cell == prev:
                run += 1
            else:
                if run >= 5:
                    score += 3 + (run - 5)
                run, prev = 1, cell
        if run >= 5:
            score += 3 + (run - 5)
        s = "".join(map(str, line))
        for pat in ("10111010000", "00001011101"):
            start = s.find(pat)
            while start != -1:
                score += 40
                start = s.find(pat, start + 1)
    for r in range(size - 1):
        for c in range(size - 1):
            if m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1]:
                score += 3
    dark = sum(sum(row) for row in m)
    pct = dark * 100 // (size * size)
    score += 10 * (abs(pct - 50) // 5)
    return score


def matrix(text):
    """Module matrix (list of rows of 0/1) for `text`, EC level M, smallest version that fits."""
    payload = text.encode("utf-8")
    version = next((v for v in sorted(BLOCKS_M) if sum(n * k for n, k in BLOCKS_M[v][1]) >= len(payload) + 2), None)
    if version is None:
        raise ValueError(f"{len(payload)} bytes is too long for this encoder (max 213)")
    base = _new_matrix(version)
    _place_function_patterns(base, version)
    cells = _place_data(base, _codewords(payload, version))
    best = None
    for mask in range(8):
        cand = _mask(base, mask, cells)
        _apply_format(cand, mask, version)
        p = _penalty(cand)
        if best is None or p < best[0]:
            best = (p, cand)
    return best[1]


def svg(m, scale=8, border=4, dark="#0b1620", light="#ffffff", radius=0):
    """An <svg> string for a matrix, with a quiet zone of `border` modules."""
    size = len(m)
    dim = (size + border * 2) * scale
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {dim} {dim}" width="{dim}" height="{dim}" '
             f'shape-rendering="crispEdges" role="img" aria-label="QR code">',
             f'<rect width="{dim}" height="{dim}" fill="{light}" rx="{radius}"/>']
    for r, row in enumerate(m):
        c = 0
        while c < size:
            if row[c]:
                start = c
                while c < size and row[c]:
                    c += 1
                parts.append(f'<rect x="{(start + border) * scale}" y="{(r + border) * scale}" '
                             f'width="{(c - start) * scale}" height="{scale}" fill="{dark}"/>')
            else:
                c += 1
    parts.append("</svg>")
    return "".join(parts)
