"""Generate literal SEGA-font 'BARBA' intro graphics (reusing SEGA's 'A') and Python PCM audio."""
from __future__ import annotations

import math
import random
import struct
import wave
import zlib
from pathlib import Path

from barba_art import (
    GENESIS_PAL0_RGB,
    P_TRANS,
    _compose_curled_barba,
    _extract_parts,
    _grid_to_4bpp_tile,
    load_z2_rom,
)
from sonic_codecs import compress_enigma, compress_nemesis, decompress_enigma, decompress_nemesis

SR = 16500
MAX_LOGO_TILES = 127  # ArtTile_ArtNem_Sega_Logo ($0001) .. ArtTile_ArtNem_Trails ($0080) - 1
MAX_PCM_BYTES = 0x6174  # Size_of_SEGA_sound in s2.constants.asm (24,948 bytes)

# Exact Sonic 2 SegaScreen final palette (BGR9 -> RGB888) matching Sega Screen 2 & 3 step 6:
#   Pal0[0..7]  = ['EEE', 'EEE', 'EEC', 'EC8', 'EA6', 'E84', 'E62', 'E60']
#   Pal0[8..15] = ['EEE', 'EEC', 'EC8', 'EA6', 'E84', 'E62', 'E60', 'EEE']
INTRO_PAL_RGB = [
    (252, 252, 252),  # 0: white (VDP backdrop)
    (252, 252, 252),  # 1: white (odd bg)
    (216, 252, 252),  # 2: pale ice blue
    (144, 216, 252),  # 3: light blue
    (108, 180, 252),  # 4: sky blue
    (72, 144, 252),   # 5: mid blue
    (36, 108, 252),   # 6: classic SEGA blue
    (0, 108, 252),    # 7: deep SEGA blue (odd letter core)
    (252, 252, 252),  # 8: white (even bg)
    (216, 252, 252),  # 9: pale ice blue
    (144, 216, 252),  # 10: light blue
    (108, 180, 252),  # 11: sky blue
    (72, 144, 252),   # 12: mid blue
    (36, 108, 252),   # 13: classic SEGA blue
    (0, 108, 252),    # 14: deep SEGA blue (even letter core)
    (252, 252, 252),  # 15: white
]


def _write_png(path: Path, w: int, h: int, rgb_rows: list[bytes]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + row for row in rgb_rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _extract_sega_A(s2disasm_dir: Path) -> list[list[float]]:
    """Extract the full unclipped literal 'A' coverage mask (62x58) from SEGA.nem."""
    raw = decompress_nemesis((s2disasm_dir / "art" / "nemesis" / "SEGA.nem").read_bytes())
    words_b = decompress_enigma((s2disasm_dir / "mappings" / "misc" / "SEGA mappings.eni").read_bytes())
    words = [struct.unpack_from(">H", words_b, i * 2)[0] for i in range(len(words_b) // 2)]

    orig = [[0] * 320 for _ in range(224)]
    for cy in range(28):
        for cx in range(40):
            w = words[cy * 40 + cx]
            tid = (w & 0x7FF) - 1
            hf = (w >> 11) & 1
            vf = (w >> 12) & 1
            if tid < 0 or tid * 32 >= len(raw):
                continue
            tile = raw[tid * 32 : (tid + 1) * 32]
            for py in range(8):
                sy = 7 - py if vf else py
                for px in range(8):
                    sx = 7 - px if hf else px
                    b = tile[sy * 4 + sx // 2]
                    orig[cy * 8 + py][cx * 8 + px] = (b >> 4) if (sx % 2 == 0) else (b & 0xF)

    def idx_to_cov(idx: int, is_even: bool) -> float:
        if is_even:
            return max(0.0, min(1.0, (idx - 8) / 6.0)) if idx <= 14 else 0.0
        return max(0.0, min(1.0, (idx - 1) / 6.0))

    # 'A' spans gx = 190..251 (62px wide at base), gy = 83..140 (58px tall).
    # Above gy=133, 'G' ends at gx<=194 while 'A' is at gx>=195; at gy=133..140,
    # 'G' touches 'A's lower-left leg, so clip cleanly along 'A's exact left slope
    # (197.6 at gy=125 -> 194.1 at gy=133 -> 191.0 at gy=140) with 1px AA.
    a_w, a_h = 62, 58
    cov = [[0.0] * a_w for _ in range(a_h)]
    for dy in range(a_h):
        gy = 83 + dy
        is_even = gy % 2 == 0
        edge_x = 197.6 - 0.44 * (gy - 125)
        for dx in range(a_w):
            gx = 190 + dx
            if dy <= 9 and gx >= 235:
                cov[dy][dx] = 0.0
            elif gy <= 132:
                cov[dy][dx] = 0.0 if gx < 195 else idx_to_cov(orig[gy][gx], is_even)
            else:
                aa = max(0.0, min(1.0, (gx + 0.5) - edge_x))
                cov[dy][dx] = aa * idx_to_cov(orig[gy][gx], is_even)
    return cov


def _sd_box(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    bx, by = (x1 - x0) * 0.5, (y1 - y0) * 0.5
    dx, dy = abs(px - cx) - bx, abs(py - cy) - by
    return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0)


def _sd_round_box(px: float, py: float, x0: float, y0: float, x1: float, y1: float, r: float) -> float:
    r = min(r, (x1 - x0) * 0.49, (y1 - y0) * 0.49)
    return _sd_box(px, py, x0 + r, y0 + r, x1 - r, y1 - r) - r


def _sd_d_bowl(px: float, py: float, x0: float, y0: float, x1: float, y1: float, round_left: float = 7.5) -> float:
    ry = (y1 - y0) * 0.5
    yc = (y0 + y1) * 0.5
    xc_r = x1 - ry
    d_left = _sd_round_box(px, py, x0, y0, max(x0 + 4.0, xc_r), y1, round_left)
    d_right = math.hypot(px - xc_r, py - yc) - ry
    return min(d_left, d_right)


def _sd_seg(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    d2 = vx * vx + vy * vy
    t = 0.0 if d2 == 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / d2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _sd_arc(px: float, py: float, cx: float, cy: float, r: float, a0: float, a1: float) -> float:
    tau = 2.0 * math.pi
    ang = math.atan2(py - cy, px - cx) % tau
    na0, na1 = a0 % tau, a1 % tau
    inside = (na0 <= ang <= na1) if na0 <= na1 else (ang >= na0 or ang <= na1)
    if inside:
        return abs(math.hypot(px - cx, py - cy) - r)
    return min(
        math.hypot(px - (cx + r * math.cos(a0)), py - (cy + r * math.sin(a0))),
        math.hypot(px - (cx + r * math.cos(a1)), py - (cy + r * math.sin(a1))),
    )


def _eval_B(px: float, py: float) -> bool:
    """'B' glyph with rounded SEGA-E left profile, matching literal 'A' weight & hairlines."""
    round_l = 7.5
    w_top = 40.5
    w_bot = 42.5
    d_top = _sd_d_bowl(px, py, 0.0, 0.0, w_top, 31.5, round_left=round_l)
    d_bot = _sd_d_bowl(px, py, 0.0, 26.5, w_bot, 58.0, round_left=round_l)
    d_spine = _sd_round_box(px, py, 0.0, 0.0, 18.0, 58.0, round_l)
    if min(d_top, d_bot, d_spine) > 0.0:
        return False

    d_ct = _sd_d_bowl(px, py, 18.0, 15.5, w_top - 14.0, 23.5, round_left=0.8)
    d_cb = _sd_d_bowl(px, py, 18.0, 34.5, w_bot - 14.0, 42.5, round_left=0.8)
    if d_ct <= 0.0 or d_cb <= 0.0:
        return False

    hl_x = 9.0
    hl_spine = _sd_seg(px, py, hl_x, 8.0, hl_x, 50.0)
    hl_top_r = (29.0 - 8.0) * 0.5
    hl_top_cx = w_top - 7.0 - hl_top_r
    hl_top = min(
        _sd_seg(px, py, hl_x, 8.0, hl_top_cx, 8.0),
        _sd_seg(px, py, hl_x, 29.0, hl_top_cx, 29.0),
        _sd_arc(px, py, hl_top_cx, (8.0 + 29.0) * 0.5, hl_top_r, -math.pi / 2, math.pi / 2),
    )
    hl_bot_r = (50.0 - 29.0) * 0.5
    hl_bot_cx = w_bot - 7.0 - hl_bot_r
    hl_bot = min(
        _sd_seg(px, py, hl_x, 29.0, hl_bot_cx, 29.0),
        _sd_seg(px, py, hl_x, 50.0, hl_bot_cx, 50.0),
        _sd_arc(px, py, hl_bot_cx, (29.0 + 50.0) * 0.5, hl_bot_r, -math.pi / 2, math.pi / 2),
    )
    return min(hl_spine, hl_top, hl_bot) > 1.05


def _eval_R(px: float, py: float, variant: str) -> bool:
    """Three 'R' variations sharing B's exact top bowl and left stem profile."""
    round_tl = 7.5
    w_top = 41.5
    d_bowl = _sd_d_bowl(px, py, 0.0, 0.0, w_top, 31.5, round_left=round_tl)
    d_stem_top = _sd_round_box(px, py, 0.0, 0.0, 18.0, 35.0, round_tl)
    d_stem_bot = _sd_box(px, py, 0.0, 20.0, 18.0, 58.0)
    d_stem = min(d_stem_top, d_stem_bot)

    if variant == "1":
        # Candidate 1: B-matched lower shoulder curving smoothly into vertical flat-bottomed leg
        d_shoulder = _sd_d_bowl(px, py, 0.0, 26.5, 42.5, 58.0, round_left=round_tl)
        d_vleg = _sd_box(px, py, 24.5, 41.0, 42.5, 58.0)
        d_leg = min(d_shoulder, d_vleg)
        if _sd_round_box(px, py, 18.0, 34.0, 25.0, 65.0, 3.3) <= 0.0:
            return False
        if min(d_bowl, d_stem, d_leg) > 0.0:
            return False
        hl_leg = min(
            _sd_seg(px, py, 9.0, 29.0, 25.0, 29.0),
            _sd_arc(px, py, 24.5, 39.5, 10.5, -math.pi / 2, 0.0),
            _sd_seg(px, py, 35.0, 39.5, 35.0, 59.0),
        )
    elif variant == "2":
        # Candidate 2: Heavy 17.6px diagonal leg matching A's slant and hairline exit
        d_leg_seg = _sd_seg(px, py, 25.0, 24.5, 39.2, 62.0) - 8.8
        if py > 58.0:
            d_leg_seg = 1.0
        if min(d_bowl, d_stem, d_leg_seg) > 0.0:
            return False
        arch_x1 = 20.8 + (py - 34.0) * 0.37
        if py > 34.0 and 18.0 < px < arch_x1:
            return False
        if math.hypot(px - 19.4, py - 35.0) < 1.5:
            return False
        hl_leg = _sd_seg(px, py, 25.0, 29.0, 38.0, 60.0)
    else:
        # Candidate 3: Smooth sweeping S-curved Sega R leg (no sharp inner pinch)
        # Centerline starts at (22.0, 29.0), smoothly curves right-and-down to (36.5, 58.0)
        d_curve = 1e9
        hl_leg = 1e9
        prev_x, prev_y = 22.0, 29.0
        for i in range(1, 29):
            u = i / 28.0
            # Cubic ease-in-out in x, linear in y -> smooth vertical-ish exit at bottom!
            s = u * u * (3.0 - 2.0 * u)
            cx_i = 22.0 + 14.5 * s
            cy_i = 29.0 + 30.0 * u
            d_curve = min(d_curve, _sd_seg(px, py, prev_x, prev_y, cx_i, cy_i) - 8.5)
            hl_leg = min(hl_leg, _sd_seg(px, py, prev_x, prev_y, cx_i, cy_i))
            prev_x, prev_y = cx_i, cy_i
        if py > 58.0:
            d_curve = 1.0
        if min(d_bowl, d_stem, d_curve) > 0.0:
            return False
        # Clean rounded arch hole below middle bar (y=34..58) left of curve's inner edge
        if py > 34.0:
            u = min(1.0, (py - 34.0) / 24.0)
            s = u * u * (3.0 - 2.0 * u)
            arch_right = 19.5 + 8.5 * s
            if 18.0 < px < arch_right:
                return False
            if math.hypot(px - 19.2, py - 35.0) < 1.3:
                return False

    d_ct = _sd_d_bowl(px, py, 18.0, 15.5, w_top - 14.0, 23.5, round_left=0.8)
    if d_ct <= 0.0:
        return False

    hl_x = 9.0
    hl_spine = _sd_seg(px, py, hl_x, 8.0, hl_x, 59.0)
    hl_top_r = (29.0 - 8.0) * 0.5
    hl_top_cx = w_top - 7.0 - hl_top_r
    hl_bowl = min(
        _sd_seg(px, py, hl_x, 8.0, hl_top_cx, 8.0),
        _sd_seg(px, py, hl_x, 29.0, hl_top_cx, 29.0),
        _sd_arc(px, py, hl_top_cx, (8.0 + 29.0) * 0.5, hl_top_r, -math.pi / 2, math.pi / 2),
    )
    return min(hl_spine, hl_bowl, hl_leg) > 1.05


def _rasterize_glyph(eval_fn, w: int, h: int) -> list[list[float]]:
    cov = [[0.0] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            c = 0
            for sy in range(4):
                py = y + (sy + 0.5) / 4.0
                for sx in range(4):
                    px = x + (sx + 0.5) / 4.0
                    if eval_fn(px, py):
                        c += 1
            cov[y][x] = c / 16.0
    return cov


def _cov_to_idx(c: float, is_even: bool) -> int:
    step = int(round(max(0.0, min(1.0, c)) * 6.0))
    return (8 + step) if is_even else (1 + step)


def render_barba_grid(variant: str, a_cov: list[list[float]], b_cov: list[list[float]]) -> list[list[int]]:
    """Render 320x224 palette-indexed grid for literal SEGA-font BARBA ('1', '2', or '3')."""
    r_cov = _rasterize_glyph(lambda px, py: _eval_R(px, py, variant), 50, 58)

    # Stride 152 px (19 tiles) between (B1, A1) and (B2, A2) keeps both pairs tile-aligned
    placements = [(b_cov, 34), (a_cov, 73), (r_cov, 137), (b_cov, 186), (a_cov, 225)]
    canvas = [[0.0] * 320 for _ in range(58)]
    for gcov, x0 in placements:
        gh, gw = len(gcov), len(gcov[0])
        for y in range(gh):
            for x in range(gw):
                if 0 <= x0 + x < 320:
                    canvas[y][x0 + x] = max(canvas[y][x0 + x], gcov[y][x])

    grid = [[0] * 320 for _ in range(224)]
    for gy in range(72, 152):
        is_even = gy % 2 == 0
        row = grid[gy]
        for x in range(320):
            c = canvas[gy - 83][x] if 83 <= gy <= 140 else 0.0
            row[x] = _cov_to_idx(c, is_even)
    return grid


def grid_to_nemesis_and_enigma(grid: list[list[int]]) -> tuple[bytes, bytes, int]:
    """Pack a 320x224 4bpp grid into (Nemesis tiles, Enigma 40x28 map, tile_count)."""
    unique_tiles: list[bytes] = []
    tile_lookup: dict[bytes, tuple[int, int]] = {}
    map_words: list[int] = []

    def encode_tile(px_rows: list[list[int]]) -> bytes:
        buf = bytearray(32)
        for ty in range(8):
            for tx in range(0, 8, 2):
                buf[ty * 4 + tx // 2] = ((px_rows[ty][tx] & 0xF) << 4) | (px_rows[ty][tx + 1] & 0xF)
        return bytes(buf)

    for cy in range(28):
        for cx in range(40):
            cell = [grid[cy * 8 + py][cx * 8 : cx * 8 + 8] for py in range(8)]
            if all(v == 0 for r in cell for v in r):
                map_words.append(0x0000)
                continue

            raw_norm = encode_tile(cell)
            if raw_norm in tile_lookup:
                tid, flips = tile_lookup[raw_norm]
                map_words.append(flips | (tid + 1))
                continue

            tid = len(unique_tiles)
            unique_tiles.append(raw_norm)
            for hf in (0, 1):
                for vf in (0, 1):
                    variant = [
                        [(cell[7 - y if vf else y][7 - x if hf else x]) for x in range(8)]
                        for y in range(8)
                    ]
                    key = encode_tile(variant)
                    if key not in tile_lookup:
                        tile_lookup[key] = (tid, (vf << 12) | (hf << 11))
            map_words.append(tid + 1)

    if len(unique_tiles) > MAX_LOGO_TILES:
        raise ValueError(
            f"BARBA intro uses {len(unique_tiles)} unique tiles (max {MAX_LOGO_TILES} before ArtTile_ArtNem_Trails)"
        )

    nem = compress_nemesis(b"".join(unique_tiles))
    map_bytes = b"".join(struct.pack(">H", w) for w in map_words)
    eni = compress_enigma(map_bytes)
    return nem, eni, len(unique_tiles)


def write_grid_preview(grid: list[list[int]], out_path: Path) -> None:
    rows = []
    for gy in range(74, 150):
        row = bytearray()
        for c in grid[gy]:
            row.extend(INTRO_PAL_RGB[c])
        rows.append(bytes(row))
    _write_png(out_path, 320, len(rows), rows)


def write_candidate_sheet(grids: dict[str, list[list[int]]], out_path: Path) -> None:
    rows: list[bytes] = []
    for idx, key in enumerate(("1", "2", "3")):
        if idx > 0:
            rows.append(bytes([195, 205, 220] * 320))
            rows.append(bytes([195, 205, 220] * 320))
        grid = grids[key]
        for gy in range(75, 149):
            row = bytearray()
            for c in grid[gy]:
                row.extend(INTRO_PAL_RGB[c])
            rows.append(bytes(row))
    _write_png(out_path, 320, len(rows), rows)


# --- Pure-Python 'BAR-BA!' Formant & Choir Synthesizer ---

def _biquad_bandpass(x_buf: list[float], freq_fn, bw_fn) -> list[float]:
    y = [0.0] * len(x_buf)
    y1 = y2 = x1 = x2 = 0.0
    for n, x0 in enumerate(x_buf):
        t = n / SR
        f0 = max(60.0, min(SR * 0.45, freq_fn(t)))
        bw = max(35.0, bw_fn(t))
        w0 = 2.0 * math.pi * f0 / SR
        r = math.exp(-math.pi * bw / SR)
        a1 = -2.0 * r * math.cos(w0)
        a2 = r * r
        gain = (1.0 - r) * 0.5
        yn = gain * (x0 - x2) - a1 * y1 - a2 * y2
        y[n] = yn
        x2, x1 = x1, x0
        y2, y1 = y1, yn
    return y


def _lerp(a: float, b: float, u: float) -> float:
    u = max(0.0, min(1.0, u))
    return a + (b - a) * u


def _smoothstep(a: float, b: float, x: float) -> float:
    u = max(0.0, min(1.0, (x - a) / (b - a))) if b > a else (1.0 if x >= a else 0.0)
    return u * u * (3.0 - 2.0 * u)


def _rosenberg_glottal(phase: float) -> float:
    p = phase % 1.0
    oq = 0.60
    if p < oq:
        u = p / oq
        return (6.0 * u - 6.0 * u * u) * (0.55 + 0.9 * u)
    return -0.28 * math.exp(-(p - oq) * 20.0)


def _synth_voice(duration: float, f0_fn, f1_fn, f2_fn, f3_fn, amp_fn, asp_fn, seed: int) -> list[float]:
    n_samples = int(duration * SR)
    rng = random.Random(seed)
    exc = [0.0] * n_samples
    phase = rng.random()
    for n in range(n_samples):
        t = n / SR
        vib = 1.0 + 0.007 * math.sin(2.0 * math.pi * 5.5 * t + seed)
        phase += (f0_fn(t) * vib) / SR
        g = _rosenberg_glottal(phase)
        noise = (rng.random() * 2.0 - 1.0) * asp_fn(t)
        exc[n] = g * amp_fn(t) + noise

    y1 = _biquad_bandpass(exc, f1_fn, lambda t: 60.0 + 0.04 * f1_fn(t))
    y2 = _biquad_bandpass(exc, f2_fn, lambda t: 85.0 + 0.04 * f2_fn(t))
    y3 = _biquad_bandpass(exc, f3_fn, lambda t: 120.0 + 0.04 * f3_fn(t))
    y4 = _biquad_bandpass(exc, lambda t: 3350.0, lambda t: 240.0)
    return [1.10 * y1[n] + 0.85 * y2[n] + 0.42 * y3[n] + 0.18 * y4[n] for n in range(n_samples)]


def _add_bilabial_burst(buf: list[float], t_burst: float, strength: float, seed: int) -> None:
    rng = random.Random(seed)
    start = int(t_burst * SR)
    length = int(0.014 * SR)
    raw = [(rng.random() * 2.0 - 1.0) * math.exp(-i / (0.0038 * SR)) for i in range(length)]
    shaped = _biquad_bandpass(raw, lambda t: 700.0, lambda t: 450.0)
    for i, v in enumerate(shaped):
        if 0 <= start + i < len(buf):
            buf[start + i] += v * strength


def _add_reverb(buf: list[float], wet: float) -> list[float]:
    delays = [int(SR * d) for d in (0.017, 0.029, 0.043)]
    gains = [0.45, 0.32, 0.22]
    out = list(buf)
    for d, g in zip(delays, gains):
        for i in range(d, len(buf)):
            t = i / SR
            duck = 0.25 if 0.465 <= t <= 0.545 else 1.0
            out[i] += wet * g * duck * buf[i - d]
    return out


def _barba_formants():
    def f1(t: float) -> float:
        if t < 0.030:
            return 200.0
        if t < 0.088:
            return _lerp(220.0, 760.0, _smoothstep(0.030, 0.088, t))
        if t < 0.25:
            return 760.0
        if t < 0.46:
            return _lerp(760.0, 480.0, _smoothstep(0.25, 0.43, t))
        if t < 0.545:
            return 210.0
        if t < 0.605:
            return _lerp(220.0, 770.0, _smoothstep(0.545, 0.605, t))
        return _lerp(770.0, 730.0, _smoothstep(0.66, 1.38, t))

    def f2(t: float) -> float:
        if t < 0.030:
            return 650.0
        if t < 0.088:
            return _lerp(650.0, 1140.0, _smoothstep(0.030, 0.088, t))
        if t < 0.25:
            return 1140.0
        if t < 0.46:
            return _lerp(1140.0, 1340.0, _smoothstep(0.25, 0.44, t))
        if t < 0.545:
            return 660.0
        if t < 0.605:
            return _lerp(660.0, 1210.0, _smoothstep(0.545, 0.605, t))
        return _lerp(1210.0, 1150.0, _smoothstep(0.66, 1.38, t))

    def f3(t: float) -> float:
        if t < 0.030:
            return 1900.0
        if t < 0.088:
            return _lerp(1900.0, 2480.0, _smoothstep(0.030, 0.088, t))
        if t < 0.23:
            return 2480.0
        if t < 0.46:
            return _lerp(2480.0, 1560.0, _smoothstep(0.23, 0.42, t))
        if t < 0.545:
            return 1880.0
        if t < 0.605:
            return _lerp(1880.0, 2500.0, _smoothstep(0.545, 0.605, t))
        return 2500.0

    def amp(t: float) -> float:
        if t < 0.028:
            return 0.09 * _smoothstep(0.0, 0.014, t)
        if t < 0.455:
            return 0.92 * _smoothstep(0.028, 0.052, t) * (1.0 - 0.14 * _smoothstep(0.32, 0.455, t))
        if t < 0.542:
            return _lerp(0.79, 0.05, _smoothstep(0.455, 0.488, t))
        return 1.18 * _smoothstep(0.542, 0.564, t) * (1.0 - 0.88 * _smoothstep(1.16, 1.44, t))

    def asp(t: float) -> float:
        return 0.08 if (0.030 <= t <= 0.055 or 0.545 <= t <= 0.570) else 0.012

    return f1, f2, f3, amp, asp


def _encode_pcm_wav(samples: list[float], target_rms: float = 0.44) -> bytes:
    import io

    cur_rms = math.sqrt(sum(x * x for x in samples) / len(samples)) or 1.0
    gain = target_rms / cur_rms
    limited = [math.tanh(x * gain * 1.15) * 0.96 for x in samples]
    fade = min(48, len(limited) // 12)
    for i in range(fade):
        limited[i] *= i / fade
        limited[-1 - i] *= i / fade
    pcm = bytes(max(0, min(255, int(round((x + 1.0) * 127.5)))) for x in limited)
    if len(pcm) > MAX_PCM_BYTES:
        raise ValueError(f"BARBA PCM exceeds {MAX_PCM_BYTES} bytes ({len(pcm)})")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(SR)
        w.writeframes(pcm)
    return buf.getvalue()


def synthesize_audio_candidate(variant: str) -> bytes:
    """Synthesize 'BAR-BA!' 16500 Hz 8-bit PCM WAV ('1'=choir, '2'=crisp+chime, '3'=boss)."""
    dur = 1.44
    f1, f2, f3, amp, asp = _barba_formants()

    if variant == "1":
        def make_f0(b1: float, b2: float, det: float):
            def f0(t: float) -> float:
                if t < 0.52:
                    return b1 * det
                return _lerp(b1 * 1.01, b2, _smoothstep(0.52, 0.57, t)) * det
            return f0

        voices = [
            (196.0, 164.8, 0.996, 1.00, 1),
            (196.0, 164.8, 1.005, 0.85, 2),
            (392.0, 329.6, 0.997, 0.65, 3),
            (392.0, 329.6, 1.004, 0.60, 4),
            (293.7, 246.9, 1.000, 0.32, 5),
        ]
        mix = [0.0] * int(dur * SR)
        for b1, b2, det, w, sd in voices:
            v = _synth_voice(dur, make_f0(b1, b2, det), f1, f2, f3, amp, asp, seed=sd)
            for i, x in enumerate(v):
                mix[i] += w * x
        sig_rms = math.sqrt(sum(x * x for x in mix) / len(mix)) or 1.0
        _add_bilabial_burst(mix, 0.030, sig_rms * 0.45, 11)
        _add_bilabial_burst(mix, 0.545, sig_rms * 0.60, 12)
        return _encode_pcm_wav(_add_reverb(mix, wet=0.18), target_rms=0.44)

    if variant == "2":
        def f0_lead(t: float) -> float:
            if t < 0.52:
                return _lerp(176.0, 196.0, _smoothstep(0.05, 0.25, t))
            return _lerp(206.0, 150.0, _smoothstep(0.54, 0.96, t))

        v1 = _synth_voice(dur, f0_lead, f1, f2, f3, amp, asp, seed=21)
        v2 = _synth_voice(dur, lambda t: f0_lead(t) * 1.005, f1, f2, f3, amp, asp, seed=22)
        mix = [v1[i] + 0.52 * v2[i] for i in range(len(v1))]
        sig_rms = math.sqrt(sum(x * x for x in mix) / len(mix)) or 1.0
        _add_bilabial_burst(mix, 0.030, sig_rms * 0.55, 23)
        _add_bilabial_burst(mix, 0.545, sig_rms * 0.70, 24)
        for n in range(len(mix)):
            t = n / SR
            env = 0.0
            if 0.03 <= t <= 0.46:
                env = 0.22 * sig_rms * _smoothstep(0.03, 0.08, t) * (1.0 - _smoothstep(0.38, 0.46, t))
            elif t >= 0.55:
                env = 0.34 * sig_rms * _smoothstep(0.55, 0.60, t) * (1.0 - _smoothstep(1.08, 1.44, t))
            freqs = (392.0, 493.88, 587.33) if t < 0.54 else (329.63, 415.30, 493.88, 659.25)
            pad = sum(math.sin(2.0 * math.pi * f * t) + 0.28 * math.sin(4.0 * math.pi * f * t) for f in freqs) / len(freqs)
            mix[n] += env * pad
        return _encode_pcm_wav(_add_reverb(mix, wet=0.14), target_rms=0.44)

    def make_f0_boss(b1: float, b2: float, det: float):
        def f0(t: float) -> float:
            if t < 0.52:
                return b1 * det
            return _lerp(b1 * 1.02, b2, _smoothstep(0.52, 0.59, t)) * det
        return f0

    voices = [
        (146.8, 123.5, 0.996, 1.00, 31),
        (146.8, 123.5, 1.005, 0.85, 32),
        (220.0, 164.8, 0.998, 0.58, 33),
        (293.7, 246.9, 1.003, 0.45, 34),
    ]
    mix = [0.0] * int(dur * SR)
    for b1, b2, det, w, sd in voices:
        v = _synth_voice(dur, make_f0_boss(b1, b2, det), f1, f2, f3, amp, asp, seed=sd)
        for i, x in enumerate(v):
            mix[i] += w * x
    sig_rms = math.sqrt(sum(x * x for x in mix) / len(mix)) or 1.0
    _add_bilabial_burst(mix, 0.030, sig_rms * 0.50, 35)
    _add_bilabial_burst(mix, 0.545, sig_rms * 0.65, 36)
    return _encode_pcm_wav(_add_reverb(mix, wet=0.16), target_rms=0.46)


def compile_barba_intro(
    s2disasm_dir: Path,
    candidates_dir: Path,
    *,
    visual_choice: str = "2",
    audio_choice: str = "1",
) -> dict[str, object]:
    """Build literal-SEGA-font BARBA intro art, Enigma map, PCM audio, and candidate previews."""
    candidates_dir.mkdir(parents=True, exist_ok=True)
    a_cov = _extract_sega_A(s2disasm_dir)
    b_cov = _rasterize_glyph(_eval_B, 44, 58)
    grids: dict[str, list[list[int]]] = {}
    tile_counts: dict[str, int] = {}

    for key, label in (("1", "curved_leg"), ("2", "diagonal_leg"), ("3", "swept_s_leg")):
        grid = render_barba_grid(key, a_cov, b_cov)
        grids[key] = grid
        write_grid_preview(grid, candidates_dir / f"barba_logo_{key}_{label}.png")
        nem, eni, ntiles = grid_to_nemesis_and_enigma(grid)
        tile_counts[key] = ntiles
        if key == visual_choice:
            barba_dir = s2disasm_dir / "barba"
            barba_dir.mkdir(parents=True, exist_ok=True)
            (barba_dir / "ArtNem_BarbaIntro.nem").write_bytes(nem)
            (barba_dir / "MapEng_BarbaIntro.eni").write_bytes(eni)

    write_candidate_sheet(grids, candidates_dir / "barba_logo_candidates.png")

    pcm_path = s2disasm_dir / "sound" / "PCM" / "BARBA.wav"
    if not pcm_path.is_file():
        wav_bytes = synthesize_audio_candidate(audio_choice)
        pcm_path.parent.mkdir(parents=True, exist_ok=True)
        pcm_path.write_bytes(wav_bytes)
        (candidates_dir / f"barba_audio_{audio_choice}_active.wav").write_bytes(wav_bytes)

    return {
        "active_visual": visual_choice,
        "active_audio": audio_choice,
        "active_tiles": tile_counts[visual_choice],
        "tile_counts": tile_counts,
    }


def _scale_2x_grid(grid: list[list[int]]) -> list[list[int]]:
    h, w = len(grid), len(grid[0])
    out = [[P_TRANS] * (w * 2) for _ in range(h * 2)]
    for y in range(h):
        for x in range(w):
            v = grid[y][x]
            out[y * 2][x * 2] = v
            out[y * 2][x * 2 + 1] = v
            out[y * 2 + 1][x * 2] = v
            out[y * 2 + 1][x * 2 + 1] = v
    return out


def _pack_intro_sprite_frame(
    grid: list[list[int]], ox: int, oy: int, tbase_start: int
) -> tuple[list[tuple[int, int, int, int, int]], list[bytes]]:
    """Pack a 2x-scaled Barba intro frame into <=4x4 Genesis pieces with cumulative tile offsets."""
    h, w = len(grid), len(grid[0])
    nz = [(x, y) for y in range(h) for x in range(w) if grid[y][x] != P_TRANS]
    min_x, max_x = min(x for x, _ in nz), max(x for x, _ in nz)
    min_y, max_y = min(y for _, y in nz), max(y for _, y in nz)
    cw = (max_x - min_x) // 8 + 1
    ch = (max_y - min_y) // 8 + 1

    has_px = [[False] * cw for _ in range(ch)]
    for cy in range(ch):
        for cx in range(cw):
            for py in range(8):
                for px in range(8):
                    gx, gy = min_x + cx * 8 + px, min_y + cy * 8 + py
                    if gx < w and gy < h and grid[gy][gx] != P_TRANS:
                        has_px[cy][cx] = True
                        break
                if has_px[cy][cx]:
                    break

    used = [[False] * cw for _ in range(ch)]
    pieces: list[tuple[int, int, int, int, int]] = []
    frame_tiles: list[bytes] = []
    tbase = tbase_start

    for cy in range(ch):
        for cx in range(cw):
            if not has_px[cy][cx] or used[cy][cx]:
                continue
            best = None
            for pw in range(4, 0, -1):
                for ph in range(4, 0, -1):
                    if cx + pw > cw or cy + ph > ch:
                        continue
                    if any(used[cy + dy][cx + dx] for dy in range(ph) for dx in range(pw)):
                        continue
                    nonempty = sum(1 for dy in range(ph) for dx in range(pw) if has_px[cy + dy][cx + dx])
                    if nonempty * 2 < pw * ph:
                        continue
                    score = (nonempty, -(pw * ph - nonempty))
                    if best is None or score > best[0]:
                        best = (score, pw, ph)
            _, pw, ph = best
            for dy in range(ph):
                for dx in range(pw):
                    used[cy + dy][cx + dx] = True

            pieces.append(((min_y + cy * 8) - oy, (min_x + cx * 8) - ox, pw, ph, tbase))
            for tx in range(pw):
                for ty in range(ph):
                    gx0 = min_x + (cx + tx) * 8
                    gy0 = min_y + (cy + ty) * 8
                    tile_px = [
                        [
                            grid[gy0 + py][gx0 + px] if (gx0 + px < w and gy0 + py < h) else P_TRANS
                            for px in range(8)
                        ]
                        for py in range(8)
                    ]
                    frame_tiles.append(_grid_to_4bpp_tile(tile_px))
            tbase += pw * ph

    return pieces, frame_tiles


def compile_barba_intro_runner(
    z2_path: Path, s2disasm_dir: Path, preview_path: Path
) -> dict[str, int]:
    """Compile 2x-upscaled 4-frame running Barba art & mappings for SegaScreen (ObjB0)."""
    z2_rom = load_z2_rom(z2_path)
    parts = _extract_parts(z2_rom)
    run0 = [
        _compose_curled_barba(
            parts,
            jaw="open" if i in (1, 3) else "half",
            head_dx=(0, 1, 0, -1)[i],
            head_dy=(0, -1, 0, 1)[i],
            neck_sway=i % 4,
            tail_wave=(0, -1, 0, -1)[i],
            tail_lift=(1, 2, 0, 1)[i],
            lean_run=6,
        )
        for i in range(4)
    ]

    all_tiles: list[bytes] = []
    frame_entries: list[bytes] = []
    tbase = 0
    scaled_frames: list[list[list[int]]] = []

    # Center vertically & horizontally around Barba's 2x body midpoint (ox=57, oy=73)
    ox2, oy2 = 57, 73
    for grid, _, _ in run0:
        g2 = _scale_2x_grid(grid)
        scaled_frames.append(g2)
        pieces, ftiles = _pack_intro_sprite_frame(g2, ox2, oy2, tbase)
        tbase += len(ftiles)
        all_tiles.extend(ftiles)
        entry = bytearray(struct.pack(">H", len(pieces)))
        for y_off, x_off, pw, ph, tb in pieces:
            sz = ((pw - 1) << 2) | (ph - 1)
            entry.extend(struct.pack(">bBHHh", y_off, sz, tb, tb >> 1, x_off))
        frame_entries.append(bytes(entry))

    # Build mappingsTable (4 x 2-byte big-endian offsets + entries)
    header_size = len(frame_entries) * 2
    offsets: list[int] = []
    body = bytearray()
    for entry in frame_entries:
        offsets.append(header_size + len(body))
        body.extend(entry)
    map_bin = b"".join(struct.pack(">H", o) for o in offsets) + bytes(body)
    art_bin = b"".join(all_tiles)

    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)
    (barba_dir / "ArtUnc_BarbaIntroSprite.bin").write_bytes(art_bin)
    (barba_dir / "MapUnc_BarbaIntroSprite.bin").write_bytes(map_bin)

    # Render composite preview: 2x Barba (frame 1 roaring) centered over active BARBA intro logo
    a_cov = _extract_sega_A(s2disasm_dir)
    b_cov = _rasterize_glyph(_eval_B, 44, 58)
    logo_grid = render_barba_grid("2", a_cov, b_cov)
    g2_sample = scaled_frames[1]
    rows: list[bytes] = []
    for gy in range(60, 164):
        row = bytearray()
        for gx in range(320):
            # Barba centered at (160, 112)
            sx = gx - (160 - ox2)
            sy = gy - (112 - oy2)
            if 0 <= sx < len(g2_sample[0]) and 0 <= sy < len(g2_sample) and g2_sample[sy][sx] != P_TRANS:
                rgb = GENESIS_PAL0_RGB[g2_sample[sy][sx]][:3]
            else:
                rgb = INTRO_PAL_RGB[logo_grid[gy][gx]]
            row.extend(rgb)
        rows.append(bytes(row))
    _write_png(preview_path, 320, len(rows), rows)

    return {
        "runner_frames": len(run0),
        "runner_tiles": len(all_tiles),
        "runner_art_bytes": len(art_bin),
        "runner_map_bytes": len(map_bin),
    }
