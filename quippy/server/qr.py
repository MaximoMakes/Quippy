"""Pure-Python QR Code SVG generator (Byte mode, ECC Level M, Versions 1-6)."""

from __future__ import annotations

# GF(256) tables with primitive polynomial 0x11D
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


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_gen_poly(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        factor = _EXP[i]
        for j, c in enumerate(poly):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, factor)
        poly = nxt
    return poly


def _rs_encode(data: list[int], ec_count: int) -> list[int]:
    gen = _rs_gen_poly(ec_count)
    res = list(data) + [0] * ec_count
    for i in range(len(data)):
        coef = res[i]
        if coef != 0:
            for j in range(1, len(gen)):
                res[i + j] ^= _gf_mul(gen[j], coef)
    return res[len(data) :]


# Version specs for ECC Level M: (version, total_codewords, ec_per_block, num_blocks_g1, data_per_g1)
_VER_SPECS = [
    (1, 26, 10, 1, 16),
    (2, 44, 16, 1, 28),
    (3, 70, 26, 1, 44),
    (4, 100, 18, 2, 32),
    (5, 134, 24, 2, 43),
    (6, 172, 16, 4, 27),
]

_ALIGNMENT_POS = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
}


def encode_qr_matrix(text: str) -> list[list[bool]]:
    raw = text.encode("utf-8")
    spec = None
    for s in _VER_SPECS:
        ver, total_cw, ec_cw, blocks, data_cw = s
        cap = blocks * data_cw
        # 4-bit mode + 8-bit len + data + 4-bit terminator
        needed_bytes = 2 + len(raw)
        if needed_bytes <= cap:
            spec = s
            break
    if spec is None:
        raise ValueError("URL too long for QR Versions 1-6")

    ver, total_cw, ec_cw, blocks, data_cw = spec
    size = 17 + 4 * ver

    # Build bitstream (Byte mode = 0100)
    bits: list[int] = [0, 1, 0, 0]
    for b in range(7, -1, -1):
        bits.append((len(raw) >> b) & 1)
    for byte in raw:
        for b in range(7, -1, -1):
            bits.append((byte >> b) & 1)
    max_bits = blocks * data_cw * 8
    for _ in range(min(4, max_bits - len(bits))):
        bits.append(0)
    while len(bits) % 8 != 0:
        bits.append(0)
    pad_bytes = [0xEC, 0x11]
    pi = 0
    while len(bits) < max_bits:
        pb = pad_bytes[pi % 2]
        pi += 1
        for b in range(7, -1, -1):
            bits.append((pb >> b) & 1)

    data_bytes = []
    for i in range(0, len(bits), 8):
        val = 0
        for j in range(8):
            val = (val << 1) | bits[i + j]
        data_bytes.append(val)

    # Split blocks & compute ECC
    data_blocks: list[list[int]] = []
    ec_blocks: list[list[int]] = []
    idx = 0
    for _ in range(blocks):
        blk = data_bytes[idx : idx + data_cw]
        idx += data_cw
        data_blocks.append(blk)
        ec_blocks.append(_rs_encode(blk, ec_cw))

    interleaved: list[int] = []
    for i in range(data_cw):
        for blk in data_blocks:
            interleaved.append(blk[i])
    for i in range(ec_cw):
        for blk in ec_blocks:
            interleaved.append(blk[i])

    all_bits: list[int] = []
    for byte in interleaved:
        for b in range(7, -1, -1):
            all_bits.append((byte >> b) & 1)
    all_bits.extend([0] * 7)

    # Matrix setup
    mat: list[list[int | None]] = [[None] * size for _ in range(size)]
    reserved: list[list[bool]] = [[False] * size for _ in range(size)]

    def set_mod(r: int, c: int, val: int) -> None:
        mat[r][c] = val
        reserved[r][c] = True

    def place_finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < size and 0 <= c < size:
                    if 0 <= dr <= 6 and 0 <= dc <= 6:
                        on = dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                        set_mod(r, c, 1 if on else 0)
                    else:
                        set_mod(r, c, 0)

    place_finder(0, 0)
    place_finder(0, size - 7)
    place_finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        v = 1 if i % 2 == 0 else 0
        if not reserved[6][i]:
            set_mod(6, i, v)
        if not reserved[i][6]:
            set_mod(i, 6, v)

    # Alignment patterns
    pos = _ALIGNMENT_POS[ver]
    for r in pos:
        for c in pos:
            if reserved[r][c]:
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    on = abs(dr) == 2 or abs(dc) == 2 or (dr == 0 and dc == 0)
                    set_mod(r + dr, c + dc, 1 if on else 0)

    # Dark module & format info placeholders
    set_mod(size - 8, 8, 1)
    for i in range(9):
        if not reserved[8][i]:
            reserved[8][i] = True
            mat[8][i] = 0
        if not reserved[i][8]:
            reserved[i][8] = True
            mat[i][8] = 0
    for i in range(8):
        reserved[8][size - 1 - i] = True
        mat[8][size - 1 - i] = 0
        reserved[size - 1 - i][8] = True
        mat[size - 1 - i][8] = 0

    # Place data bits (mask 0: (r + c) % 2 == 0)
    bit_idx = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for c in (col, col - 1):
                if not reserved[r][c]:
                    b = all_bits[bit_idx] if bit_idx < len(all_bits) else 0
                    bit_idx += 1
                    if (r + c) % 2 == 0:
                        b ^= 1
                    mat[r][c] = b
        col -= 2
        up = not up

    # Format info for ECC M (00) + mask 0 (000) -> 00000 -> BCH(15,5) masked with 101010000010010
    # Precomputed 15-bit format string for M + mask 0: 101010000010010
    fmt = 0b101010000010010
    for i in range(6):
        bit = (fmt >> (14 - i)) & 1
        mat[8][i] = bit
        mat[size - 1 - i][8] = bit
    mat[8][7] = (fmt >> 8) & 1
    mat[8][8] = (fmt >> 7) & 1
    mat[7][8] = (fmt >> 6) & 1
    mat[size - 7][8] = (fmt >> 8) & 1
    for i in range(9, 15):
        bit = (fmt >> (14 - i)) & 1
        mat[14 - i][8] = bit
        mat[8][size - 15 + i] = bit

    return [[bool(cell) for cell in row] for row in mat]


def qr_svg(
    text: str,
    dark: str = "#1d1240",
    light: str = "#fff6e0",
    quiet: int = 2,
) -> str:
    mat = encode_qr_matrix(text)
    n = len(mat)
    vb = n + quiet * 2
    rects = []
    for r, row in enumerate(mat):
        for c, on in enumerate(row):
            if on:
                rects.append(f'<rect x="{c + quiet}" y="{r + quiet}" width="1" height="1"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vb} {vb}" '
        f'shape-rendering="crispEdges">'
        f'<rect width="{vb}" height="{vb}" fill="{light}"/>'
        f'<g fill="{dark}">{"".join(rects)}</g></svg>'
    )
