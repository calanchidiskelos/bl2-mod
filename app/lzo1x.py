"""Small, bounded LZO1X v0 decoder for UE3 data blocks (max 128 KiB)."""
from struct import error, unpack_from

LIMIT = 131072


def decode(data, expected):
    try:
        return _decode(data, expected)
    except (IndexError, error) as exc:
        raise ValueError("Blocco LZO troncato") from exc


def _decode(data, expected):
    if not 0 < expected <= LIMIT or len(data) < 3 or len(data) > 2 * LIMIT:
        raise ValueError("Dimensione del blocco LZO non valida")
    pos = 0
    out = bytearray()

    def length(code, mask, base):
        nonlocal pos
        small = code & mask
        if small:
            return base + small
        count = base + mask
        while data[pos] == 0:
            pos += 1
            count += 255
        pos += 1
        return count + data[pos - 1]

    def read_literals(count):
        nonlocal pos
        if pos + count > len(data) or len(out) + count > expected:
            raise ValueError("Sequenza di dati non valida")
        out.extend(data[pos:pos + count])
        pos += count
        return min(count, 4)

    state = 0
    if data[0] > 17:
        pos = 1
        state = read_literals(data[0] - 17)
    while pos < len(data):
        code = data[pos]
        pos += 1
        if code < 16 and state == 0:
            state = read_literals(length(code, 15, 3))
            continue
        if code >= 64:
            size = 1 + (code >> 5)
            distance = 1 + ((code >> 2) & 7) + (data[pos] << 3)
            pos += 1
            tail = code & 3
        elif code < 16:
            size = 3 if state == 4 else 2
            distance = (2049 if state == 4 else 1) + (code >> 2) + (data[pos] << 2)
            pos += 1
            tail = code & 3
        else:
            size = length(code, 31 if code >= 32 else 7, 2)
            word = unpack_from("<H", data, pos)[0]
            pos += 2
            distance = word >> 2
            tail = word & 3
            if code >= 32:
                distance += 1
            else:
                distance += 16384 + ((code & 8) << 11)
                if distance == 16384:
                    if size == 3 and pos == len(data) and len(out) == expected:
                        return bytes(out)
                    raise ValueError("Fine del blocco LZO non valida")
        if distance > len(out) or len(out) + size > expected:
            raise ValueError("Riferimento LZO fuori dal blocco")
        begin = len(out) - distance
        segment = out[begin:begin + size]
        if size > distance:
            segment = (segment * ((size + distance - 1) // distance))[:size]
        out.extend(segment)
        state = read_literals(tail)
    raise ValueError("Blocco LZO incompleto")
