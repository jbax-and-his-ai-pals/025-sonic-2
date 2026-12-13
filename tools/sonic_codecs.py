"""Pure-Python Kosinski, Nemesis, and Enigma codecs verified against Sonic 2's decoders."""
from __future__ import annotations

import heapq
import struct
from collections import Counter


def decompress_kosinski(data: bytes) -> bytes:
    """Decompress Kosinski-compressed bytes (matching Sonic 2 KosDec)."""
    out = bytearray()
    pos = 2
    desc = struct.unpack_from("<H", data, 0)[0]
    bits = 16

    def next_bit() -> int:
        nonlocal pos, desc, bits
        b = desc & 1
        desc >>= 1
        bits -= 1
        if bits == 0:
            desc = struct.unpack_from("<H", data, pos)[0]
            pos += 2
            bits = 16
        return b

    while True:
        if next_bit():
            out.append(data[pos])
            pos += 1
        else:
            if next_bit():
                lo = data[pos]
                hi = data[pos + 1]
                pos += 2
                offset = (((hi & 0xF8) << 5) | lo) - 0x2000
                cnt = hi & 7
                if cnt == 0:
                    cnt = data[pos]
                    pos += 1
                    if cnt == 0:
                        break
                    if cnt == 1:
                        continue
                    cnt += 1
                else:
                    cnt += 2
            else:
                b1 = next_bit()
                b0 = next_bit()
                cnt = (b1 << 1 | b0) + 2
                offset = data[pos] - 256
                pos += 1
            for _ in range(cnt):
                out.append(out[len(out) + offset])
    return bytes(out)


def compress_kosinski(raw: bytes) -> bytes:
    """Compress raw bytes into valid Kosinski format using an 8 KiB LZSS window."""
    n = len(raw)
    out = bytearray()
    pos = 0

    # Bit-buffered Kosinski packet writer: descriptor word sits *before* the
    # payload bytes produced for its 16 bits.
    desc_val = 0
    desc_bits = 0
    payload = bytearray()

    def flush_block() -> None:
        nonlocal desc_val, desc_bits, payload
        out.extend(struct.pack("<H", desc_val))
        out.extend(payload)
        desc_val = 0
        desc_bits = 0
        payload = bytearray()

    def put_bit(b: int) -> None:
        nonlocal desc_val, desc_bits
        if b:
            desc_val |= 1 << desc_bits
        desc_bits += 1
        if desc_bits == 16:
            flush_block()

    # Index 2-byte prefixes for fast LZSS search
    last_seen: dict[bytes, list[int]] = {}

    while pos < n:
        best_len = 1
        best_off = 0
        if pos + 2 <= n:
            key = raw[pos : pos + 2]
            candidates = last_seen.get(key, ())
            limit = max(0, pos - 0x2000)
            max_len = min(256, n - pos)
            for cand in reversed(candidates):
                if cand < limit:
                    break
                cur = 2
                while cur < max_len and raw[cand + cur] == raw[pos + cur]:
                    cur += 1
                # Short match (cnt 2..5) requires offset in [-256, -1]
                if cur > best_len and (cur >= 3 or pos - cand <= 256):
                    if cur <= 5 and pos - cand <= 256:
                        best_len = cur
                        best_off = cand - pos
                    elif cur >= 3:
                        best_len = cur
                        best_off = cand - pos
                    if best_len == max_len:
                        break

        if best_len >= 2:
            if best_len <= 5 and -256 <= best_off <= -1:
                put_bit(0)
                put_bit(0)
                cnt_enc = best_len - 2
                put_bit((cnt_enc >> 1) & 1)
                put_bit(cnt_enc & 1)
                payload.append(best_off & 0xFF)
            else:
                put_bit(0)
                put_bit(1)
                enc_off = best_off & 0x1FFF
                lo = enc_off & 0xFF
                hi_top = (enc_off >> 5) & 0xF8
                if best_len <= 9:
                    payload.append(lo)
                    payload.append(hi_top | (best_len - 2))
                else:
                    payload.append(lo)
                    payload.append(hi_top)
                    payload.append(best_len - 1)
            for k in range(pos, min(pos + best_len, n - 1)):
                p = raw[k : k + 2]
                lst = last_seen.setdefault(p, [])
                lst.append(k)
                if len(lst) > 32:
                    del lst[:16]
            pos += best_len
        else:
            put_bit(1)
            payload.append(raw[pos])
            if pos + 1 < n:
                p = raw[pos : pos + 2]
                lst = last_seen.setdefault(p, [])
                lst.append(pos)
                if len(lst) > 32:
                    del lst[:16]
            pos += 1

    # End-of-stream marker: bits 0, 1 + 00 00 00
    put_bit(0)
    put_bit(1)
    payload.extend((0x00, 0x00, 0x00))
    flush_block()
    return bytes(out)


def decompress_nemesis(data: bytes) -> bytes:
    """Decompress Nemesis-compressed 4bpp tile art (matching Sonic 2 NemDec)."""
    header = struct.unpack_from(">H", data, 0)[0]
    xor_mode = bool(header & 0x8000)
    num_tiles = header & 0x7FFF
    pos = 2
    code_table: dict[tuple[int, int], tuple[int, int]] = {}
    pal_idx = 0
    while pos < len(data):
        b = data[pos]
        pos += 1
        if b == 0xFF:
            break
        if b & 0x80:
            pal_idx = b & 0xF
            b = data[pos]
            pos += 1
        rep = ((b >> 4) & 7) + 1
        code_len = b & 0xF
        code = data[pos]
        pos += 1
        code_table[(code_len, code)] = (rep, pal_idx)

    bit_buf = 0
    bit_cnt = 0

    def read_bit() -> int:
        nonlocal pos, bit_buf, bit_cnt
        if bit_cnt == 0:
            bit_buf = data[pos] if pos < len(data) else 0
            pos += 1
            bit_cnt = 8
        bit_cnt -= 1
        return (bit_buf >> bit_cnt) & 1

    nibbles: list[int] = []
    target = num_tiles * 64
    while len(nibbles) < target:
        code = 0
        for clen in range(1, 9):
            code = (code << 1) | read_bit()
            if clen == 6 and code == 0x3F:
                r = (read_bit() << 2) | (read_bit() << 1) | read_bit()
                p = (read_bit() << 3) | (read_bit() << 2) | (read_bit() << 1) | read_bit()
                nibbles.extend([p] * (r + 1))
                break
            if (clen, code) in code_table:
                rep, p = code_table[(clen, code)]
                nibbles.extend([p] * rep)
                break
        else:
            raise ValueError(f"Invalid Nemesis code near nibble {len(nibbles)}")

    out = bytearray()
    prev_row = 0
    for t in range(num_tiles):
        for y in range(8):
            row_val = 0
            for x in range(8):
                row_val = (row_val << 4) | nibbles[t * 64 + y * 8 + x]
            if xor_mode:
                row_val ^= prev_row
                prev_row = row_val
            out.extend(struct.pack(">I", row_val))
    return bytes(out)


def _encode_nemesis_runs(runs: list[tuple[int, int]], xor_mode: bool, num_tiles: int) -> bytes:
    """Build a valid Nemesis stream from (palette_nibble, run_len_1_to_8) runs."""
    freq = Counter(runs)
    # Build canonical Huffman lengths <= 8 bits while reserving 6-bit prefix 0b111111
    # for Nemesis inline literals: we restrict table to <= 32 most frequent symbols
    # using a safe length-limited prefix tree that never starts with 111111.
    # Safe 5-bit prefix slots under 0..0b11110 (31 slots max of length <= 5, or 62 of length 6
    # under 00..111110) are guaranteed never to collide with 0b111111!
    top_syms = [sym for sym, _ in freq.most_common(60)]
    if not top_syms:
        top_syms = [(0, 8)]

    # Assign prefix codes under root excluding 111111*:
    # Use a 6-bit fixed/canonical code from 0..61 when >31 symbols, or <=5 bits when <=31!
    codes: dict[tuple[int, int], tuple[int, int]] = {}
    if len(top_syms) <= 31:
        # Build Huffman tree for top_syms + 1 sentinel weight for 111111 escape branch,
        # capped to depth 5 by simple binary codes if tree exceeds depth 5.
        # Reserve 0b11111x (prefix '11111') for escape, leaving 31 5-bit codes 0..30 (or shorter).
        # Build Huffman on top_syms + dummy sentinel, then check max depth <= 5:
        heap: list[tuple[int, int, object]] = []
        uid = 0
        for s in top_syms:
            heapq.heappush(heap, (freq[s], uid, s))
            uid += 1
        sentinel = ("__ESC__", 0)
        # Heavy weight for sentinel keeps it shallow so it absorbs 11111x
        heapq.heappush(heap, (sum(freq.values()) // 2 + 1, uid, sentinel))
        uid += 1
        while len(heap) > 1:
            w1, _, n1 = heapq.heappop(heap)
            w2, _, n2 = heapq.heappop(heap)
            heapq.heappush(heap, (w1 + w2, uid, (n1, n2)))
            uid += 1

        lengths: dict[object, int] = {}

        def walk(node: object, depth: int) -> None:
            if isinstance(node, tuple) and len(node) == 2 and isinstance(node[0], (int, str)):
                lengths[node] = depth
            else:
                walk(node[0], depth + 1)
                walk(node[1], depth + 1)

        walk(heap[0][2], 0)
        if max(lengths.values()) <= 5 and lengths.get(sentinel, 99) <= 5:
            # Canonical assignment putting sentinel at the highest code (all 1s)
            sym_lens = sorted((l, s) for s, l in lengths.items() if s != sentinel)
            esc_len = lengths[sentinel]
            # Assign codes from 0 upward
            cur = 0
            prev_l = 0
            for l, s in sym_lens:
                cur <<= l - prev_l
                codes[s] = (l, cur)
                cur += 1
                prev_l = l
            # Ensure no code starts with 6 ones (impossible since max length <= 5!)
        else:
            # Simple safe 5-bit table for top 31 symbols (0..30)
            for idx, s in enumerate(top_syms[:31]):
                codes[s] = (5, idx)
    else:
        for idx, s in enumerate(top_syms[:60]):
            codes[s] = (6, idx)

    # Emit header + code table
    out = bytearray(struct.pack(">H", (0x8000 if xor_mode else 0) | num_tiles))
    by_pal: dict[int, list[tuple[int, int, int]]] = {}
    for (pal, rep), (clen, code) in codes.items():
        by_pal.setdefault(pal, []).append((rep, clen, code))
    for pal in sorted(by_pal):
        out.append(0x80 | pal)
        for rep, clen, code in by_pal[pal]:
            out.append(((rep - 1) << 4) | clen)
            out.append(code)
    out.append(0xFF)

    # Emit MSB-first bitstream
    bit_buf = 0
    bit_cnt = 0

    def write_bits(val: int, length: int) -> None:
        nonlocal bit_buf, bit_cnt
        for shift in range(length - 1, -1, -1):
            bit_buf = (bit_buf << 1) | ((val >> shift) & 1)
            bit_cnt += 1
            if bit_cnt == 8:
                out.append(bit_buf)
                bit_buf = 0
                bit_cnt = 0

    for sym in runs:
        if sym in codes:
            clen, code = codes[sym]
            write_bits(code, clen)
        else:
            pal, rep = sym
            write_bits(0x3F, 6)
            write_bits(rep - 1, 3)
            write_bits(pal, 4)

    if bit_cnt:
        out.append(bit_buf << (8 - bit_cnt))
    return bytes(out)


def compress_nemesis(raw: bytes) -> bytes:
    """Compress 4bpp Genesis tiles into Nemesis format (picks smaller of normal vs XOR)."""
    if len(raw) % 32:
        raise ValueError("Nemesis data must be a multiple of 32 bytes")
    num_tiles = len(raw) // 32

    def to_runs(xor_mode: bool) -> list[tuple[int, int]]:
        nibbles: list[int] = []
        prev_row = 0
        for t in range(num_tiles):
            for y in range(8):
                row_val = struct.unpack_from(">I", raw, t * 32 + y * 4)[0]
                if xor_mode:
                    encoded = row_val ^ prev_row
                    prev_row = row_val
                else:
                    encoded = row_val
                for shift in range(28, -1, -4):
                    nibbles.append((encoded >> shift) & 0xF)
        runs: list[tuple[int, int]] = []
        i = 0
        while i < len(nibbles):
            p = nibbles[i]
            r = 1
            while i + r < len(nibbles) and r < 8 and nibbles[i + r] == p:
                r += 1
            runs.append((p, r))
            i += r
        return runs

    cand_norm = _encode_nemesis_runs(to_runs(False), False, num_tiles)
    cand_xor = _encode_nemesis_runs(to_runs(True), True, num_tiles)
    return cand_xor if len(cand_xor) <= len(cand_norm) else cand_norm


def decompress_enigma(data: bytes, base_tile: int = 0) -> bytes:
    """Decompress Enigma-compressed 16-bit plane mappings (matching Sonic 2 EniDec)."""
    inline_bits = data[0]
    flags = data[1]
    inc_word = (struct.unpack_from(">H", data, 2)[0] + base_tile) & 0xFFFF
    lit_word = (struct.unpack_from(">H", data, 4)[0] + base_tile) & 0xFFFF
    pos = 6
    bit_buf = 0
    bit_cnt = 0

    def read_bits(n: int) -> int:
        nonlocal pos, bit_buf, bit_cnt
        val = 0
        while n > 0:
            if bit_cnt == 0:
                bit_buf = data[pos]
                pos += 1
                bit_cnt = 8
            take = min(n, bit_cnt)
            val = (val << take) | ((bit_buf >> (bit_cnt - take)) & ((1 << take) - 1))
            bit_cnt -= take
            n -= take
        return val

    def read_inline() -> int:
        v = base_tile
        for bit_idx in range(4, -1, -1):
            if (flags >> bit_idx) & 1:
                v |= read_bits(1) << (11 + bit_idx)
        return (v + read_bits(inline_bits)) & 0xFFFF

    out = bytearray()
    while True:
        if read_bits(1) == 0:
            mode = read_bits(1)
            cnt = read_bits(4) + 1
            for _ in range(cnt):
                out.extend(struct.pack(">H", inc_word if mode == 0 else lit_word))
                if mode == 0:
                    inc_word = (inc_word + 1) & 0xFFFF
        else:
            mode = read_bits(2)
            if mode == 3:
                cnt = read_bits(4)
                if cnt == 0xF:
                    break
                for _ in range(cnt + 1):
                    out.extend(struct.pack(">H", read_inline()))
            else:
                cnt = read_bits(4) + 1
                v = read_inline()
                step = 0 if mode == 0 else (1 if mode == 1 else -1)
                for _ in range(cnt):
                    out.extend(struct.pack(">H", v))
                    v = (v + step) & 0xFFFF
    return bytes(out)


def compress_enigma(raw: bytes) -> bytes:
    """Compress big-endian 16-bit plane mapping words into Enigma format."""
    if len(raw) % 2:
        raise ValueError("Enigma data must be a multiple of 2 bytes")
    words = [struct.unpack_from(">H", raw, i)[0] for i in range(0, len(raw), 2)]

    # Determine required PCCVH flags and inline bit width from all tile words
    flags = 0
    max_tid = 0
    for w in words:
        max_tid = max(max_tid, w & 0x7FF)
        for bit_idx in range(5):
            if (w >> (11 + bit_idx)) & 1:
                flags |= 1 << bit_idx
    inline_bits = max(1, max_tid.bit_length())

    # Pick most frequent word as lit_word, and 0 or 1 as initial inc_word
    lit_word = Counter(words).most_common(1)[0][0] if words else 0
    inc_word = words[0] if words else 0

    out = bytearray([inline_bits, flags])
    out.extend(struct.pack(">HH", inc_word, lit_word))

    bit_buf = 0
    bit_cnt = 0

    def write_bits(val: int, length: int) -> None:
        nonlocal bit_buf, bit_cnt
        for shift in range(length - 1, -1, -1):
            bit_buf = (bit_buf << 1) | ((val >> shift) & 1)
            bit_cnt += 1
            if bit_cnt == 8:
                out.append(bit_buf)
                bit_buf = 0
                bit_cnt = 0

    def write_inline(w: int) -> None:
        for bit_idx in range(4, -1, -1):
            if (flags >> bit_idx) & 1:
                write_bits((w >> (11 + bit_idx)) & 1, 1)
        write_bits(w & ((1 << inline_bits) - 1), inline_bits)

    i = 0
    n = len(words)
    cur_inc = inc_word
    while i < n:
        # 1. Incremental run matching cur_inc
        if words[i] == cur_inc:
            cnt = 1
            while i + cnt < n and cnt < 16 and words[i + cnt] == ((cur_inc + cnt) & 0xFFFF):
                cnt += 1
            if cnt >= 1:
                write_bits(0b00, 2)
                write_bits(cnt - 1, 4)
                cur_inc = (cur_inc + cnt) & 0xFFFF
                i += cnt
                continue

        # 2. Literal run matching lit_word
        if words[i] == lit_word:
            cnt = 1
            while i + cnt < n and cnt < 16 and words[i + cnt] == lit_word:
                cnt += 1
            write_bits(0b01, 2)
            write_bits(cnt - 1, 4)
            i += cnt
            continue

        # 3. Repeated inline word (same / +1 / -1)
        w0 = words[i]
        rep_same = 1
        while i + rep_same < n and rep_same < 16 and words[i + rep_same] == w0:
            rep_same += 1
        rep_inc = 1
        while i + rep_inc < n and rep_inc < 16 and words[i + rep_inc] == ((w0 + rep_inc) & 0xFFFF):
            rep_inc += 1
        rep_dec = 1
        while i + rep_dec < n and rep_dec < 16 and words[i + rep_dec] == ((w0 - rep_dec) & 0xFFFF):
            rep_dec += 1

        best_len = max(rep_same, rep_inc, rep_dec)
        if best_len >= 2:
            if rep_same == best_len:
                write_bits(0b100, 3)
            elif rep_inc == best_len:
                write_bits(0b101, 3)
            else:
                write_bits(0b110, 3)
            write_bits(best_len - 1, 4)
            write_inline(w0)
            i += best_len
            continue

        # 4. Raw inline run (up to 15 words, stopping when a cheaper run starts)
        raw_chunk: list[int] = [w0]
        j = i + 1
        while j < n and len(raw_chunk) < 15:
            wj = words[j]
            if wj == cur_inc or wj == lit_word:
                break
            if j + 1 < n and words[j + 1] in (wj, (wj + 1) & 0xFFFF, (wj - 1) & 0xFFFF):
                break
            raw_chunk.append(wj)
            j += 1
        write_bits(0b111, 3)
        write_bits(len(raw_chunk) - 1, 4)
        for rw in raw_chunk:
            write_inline(rw)
        i += len(raw_chunk)

    # End marker 111 + 1111, flush bits, and ensure even length + spare byte for EniDec prefetch
    write_bits(0b1111111, 7)
    if bit_cnt:
        out.append(bit_buf << (8 - bit_cnt))
    out.append(0)
    if len(out) % 2:
        out.append(0)
    return bytes(out)
