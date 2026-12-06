"""QR images for a short Terrace address. Byte mode, error correction M, versions 1–6."""

import binascii
import struct
import zlib

# version: data codewords, EC per block, (block count, data per block) groups, remainder bits, alignment centers
_LEVEL_M = {
    1: (16, 10, ((1, 16),), 0, ()),
    2: (28, 16, ((1, 28),), 7, (6, 18)),
    3: (44, 26, ((1, 44),), 7, (6, 22)),
    4: (64, 18, ((2, 32),), 7, (6, 26)),
    5: (86, 24, ((2, 43),), 7, (6, 30)),
    6: (108, 16, ((4, 27),), 7, (6, 34)),
}

# Error correction M, masks 0–7. Bit 14 is the most significant bit.
_FORMAT_M = (0x5412, 0x5125, 0x5E7C, 0x5B4B, 0x45F9, 0x40CE, 0x4F97, 0x4AA0)

_EXP = [0] * 512
_LOG = [0] * 256
_value = 1
for _i in range(255):
    _EXP[_i] = _value
    _LOG[_value] = _i
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul_poly(left, right):
    out = [0] * (len(left) + len(right) - 1)
    for i, a in enumerate(left):
        if not a:
            continue
        for j, b in enumerate(right):
            if b:
                out[i + j] ^= _EXP[_LOG[a] + _LOG[b]]
    return out


def _generator(length):
    poly = [1]
    for i in range(length):
        poly = _mul_poly(poly, [1, _EXP[i]])
    return poly


def _reed_solomon(data, ec_len):
    gen = _generator(ec_len)
    msg = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = msg[i]
        if not coef:
            continue
        for j, factor in enumerate(gen):
            msg[i + j] ^= _EXP[_LOG[coef] + _LOG[factor]]
    return msg[-ec_len:]


def _bytes_for(payload, version, data_len):
    bits = []

    def add(value, width):
        for shift in range(width - 1, -1, -1):
            bits.append((value >> shift) & 1)

    add(0b0100, 4)
    add(len(payload), 8 if version < 10 else 16)
    for byte in payload:
        add(byte, 8)
    capacity = data_len * 8
    terminator = min(4, capacity - len(bits))
    bits.extend([0] * terminator)
    while len(bits) % 8:
        bits.append(0)
    words = []
    for start in range(0, len(bits), 8):
        word = 0
        for bit in bits[start:start + 8]:
            word = (word << 1) | bit
        words.append(word)
    toggle = 0
    while len(words) < data_len:
        words.append(0xEC if toggle % 2 == 0 else 0x11)
        toggle += 1
    if len(words) != data_len:
        raise ValueError("That address does not fit in a QR code.")
    return words


def _interleave(data, groups, ec_len):
    blocks = []
    offset = 0
    for count, size in groups:
        for _ in range(count):
            chunk = data[offset:offset + size]
            offset += size
            blocks.append((chunk, _reed_solomon(chunk, ec_len)))
    stream = []
    longest = max(len(chunk) for chunk, _ec in blocks)
    for index in range(longest):
        for chunk, _ec in blocks:
            if index < len(chunk):
                stream.append(chunk[index])
    for index in range(ec_len):
        for _chunk, ec in blocks:
            stream.append(ec[index])
    return stream


def _modules(payload):
    text = payload.encode("utf-8")
    version = None
    spec = None
    for candidate, item in _LEVEL_M.items():
        if 4 + 8 + len(text) * 8 <= item[0] * 8:
            version = candidate
            spec = item
            break
    if spec is None:
        raise ValueError("That address does not fit in a QR code.")
    data_len, ec_len, groups, remainder, align = spec
    words = _interleave(_bytes_for(text, version, data_len), groups, ec_len)
    bits = []
    for word in words:
        for shift in range(7, -1, -1):
            bits.append((word >> shift) & 1)
    bits.extend([0] * remainder)
    size = 17 + version * 4
    modules = [[False] * size for _ in range(size)]
    function = [[False] * size for _ in range(size)]

    def paint(row, col, dark):
        modules[row][col] = dark
        function[row][col] = True

    def finder(top, left):
        for row in range(7):
            for col in range(7):
                edge = row in (0, 6) or col in (0, 6)
                core = 2 <= row <= 4 and 2 <= col <= 4
                paint(top + row, left + col, edge or core)
        for offset in range(-1, 8):
            for row, col in (
                (top - 1, left + offset),
                (top + 7, left + offset),
                (top + offset, left - 1),
                (top + offset, left + 7),
            ):
                if 0 <= row < size and 0 <= col < size and not function[row][col]:
                    paint(row, col, False)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for index in range(size):
        if not function[6][index]:
            paint(6, index, index % 2 == 0)
        if not function[index][6]:
            paint(index, 6, index % 2 == 0)
    for row in align:
        for col in align:
            if (row < 9 and col < 9) or (row < 9 and col > size - 10) or (row > size - 10 and col < 9):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    paint(row + dr, col + dc, max(abs(dr), abs(dc)) != 1)
    _reserve_format(modules, function, size)

    bit_index = 0
    upward = True
    col = size - 1
    while col > 0:
        if col == 6:
            col -= 1
        for step in range(size):
            row = size - 1 - step if upward else step
            for data_col in (col, col - 1):
                if function[row][data_col]:
                    continue
                modules[row][data_col] = bool(bits[bit_index]) if bit_index < len(bits) else False
                bit_index += 1
        upward = not upward
        col -= 2

    best = None
    best_mask = 0
    best_score = None
    for mask in range(8):
        drawn = [row[:] for row in modules]
        for row in range(size):
            for col in range(size):
                if function[row][col]:
                    continue
                if _masked(mask, row, col):
                    drawn[row][col] = not drawn[row][col]
        _write_format(drawn, size, mask)
        score = _penalty(drawn)
        if best_score is None or score < best_score:
            best_score = score
            best = drawn
            best_mask = mask
    return best, best_mask


def _reserve_format(modules, function, size):
    voffset = 0
    hoffset = 0
    for i in range(8):
        if i == 6:
            voffset += 1
            hoffset = 1
        for row, col in (
            (i + voffset, 8),
            (8, i + hoffset),
            (8, size - 1 - i),
            (size - 1 - i, 8),
        ):
            modules[row][col] = False
            function[row][col] = True
    modules[size - 8][8] = True
    function[size - 8][8] = True


def _write_format(modules, size, mask):
    info = _FORMAT_M[mask]
    voffset = 0
    hoffset = 0
    for i in range(8):
        vbit = bool((info >> i) & 1)
        hbit = bool((info >> (14 - i)) & 1)
        if i == 6:
            voffset += 1
            hoffset = 1
        modules[i + voffset][8] = vbit
        modules[8][i + hoffset] = hbit
        modules[8][size - 1 - i] = vbit
        modules[size - 1 - i][8] = hbit
    modules[size - 8][8] = True


def _masked(mask, row, col):
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    return ((row + col) % 2 + (row * col) % 3) % 2 == 0


def _n3(seq):
    pattern = (1, 0, 1, 1, 1, 0, 1)
    size = len(seq)
    score = 0
    start = 0
    while start <= size - 7:
        if tuple(seq[start:start + 7]) != pattern:
            start += 1
            continue
        offset = start + 7
        before = seq[max(start - 4, 0):start]
        after = seq[offset:min(offset + 4, size)]
        if start in (0, size - 7) or not any(before) or not any(after):
            score += 40
            start = offset
        else:
            start += 4
    return score


def _penalty(modules):
    size = len(modules)
    score = 0
    dark = 0
    previous_row = None
    for row_index in range(size):
        row_run = 0
        col_run = 0
        row_prev = None
        col_prev = None
        column = []
        for col_index in range(size):
            row_bit = modules[row_index][col_index]
            col_bit = modules[col_index][row_index]
            column.append(col_bit)
            dark += int(row_bit)
            left = row_prev
            if row_bit == row_prev:
                row_run += 1
            else:
                if row_run >= 5:
                    score += row_run - 2
                row_prev = row_bit
                row_run = 1
            if col_bit == col_prev:
                col_run += 1
            else:
                if col_run >= 5:
                    score += col_run - 2
                col_prev = col_bit
                col_run = 1
            if previous_row and col_index and row_bit == left == previous_row[col_index] == previous_row[col_index - 1]:
                score += 3
        if row_run >= 5:
            score += row_run - 2
        if col_run >= 5:
            score += col_run - 2
        score += _n3([int(bit) for bit in modules[row_index]])
        score += _n3([int(bit) for bit in column])
        previous_row = modules[row_index]
    percent = dark / (size * size)
    score += 10 * int(abs(percent * 100 - 50) / 5)
    return score


def _png(modules, scale=8, quiet=4):
    count = len(modules)
    side = (count + quiet * 2) * scale
    rows = []
    for y in range(side):
        module_y = y // scale - quiet
        row = bytearray([0])
        for x in range(side):
            module_x = x // scale - quiet
            dark = 0 <= module_y < count and 0 <= module_x < count and modules[module_y][module_x]
            row.append(0 if dark else 255)
        rows.append(bytes(row))

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", binascii.crc32(body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0)
    image = b"\x89PNG\r\n\x1a\n"
    image += chunk(b"IHDR", header)
    image += chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    image += chunk(b"IEND", b"")
    return image


def qr_png(text):
    modules, _mask = _modules(text)
    return _png(modules)
