"""Compile 'BARBA THE DRAGON' title emblem, rising Barba sprite frames, and palette for Sonic 2."""
from __future__ import annotations

import base64
import math
import struct
import zlib
from pathlib import Path

from sonic_codecs import compress_enigma, compress_nemesis, decompress_enigma, decompress_nemesis

MAX_TITLE_TILES = 0x150         # ArtTile_ArtNem_TitleSprites ($0150)
MAX_TITLE_SPRITE_TILES = 0x2A2  # ArtTile_ArtNem_MenuJunk ($03F2) - ArtTile_ArtNem_TitleSprites ($0150)
BG_TILE_COUNT = 91              # Tiles 0..90 belong to MapEng_TitleScreen & MapEng_TitleBack

# Palette Line 1 (Pal_Title -> Pal_TitleBarba.bin):
# Preserves indices 0, 1, 3, 4, 5, 6, 11 used by Obj0E_FlashingStar while giving Barba 11 dedicated Genesis colors.
BARBA_TITLE_PAL_WORDS = [
    0xE20,  #  0: VDP backdrop blue (transparent for sprites)
    0x000,  #  1: black (outline, pupil, star)
    0x006,  #  2: dark red (scale shadow)
    0xA66,  #  3: star lavender
    0xEA8,  #  4: star pale blue
    0xECA,  #  5: star ice blue
    0xEEE,  #  6: pure white (horns, eyes, fangs, specular, star)
    0x0AE,  #  7: gold-orange (snout & brow)
    0x06E,  #  8: mid orange (snout shade)
    0x028,  #  9: dark burnt orange (belly/snout shadow)
    0x4CE,  # 10: warm yellow-cream (belly plates)
    0xEEC,  # 11: star warm white
    0x00E,  # 12: bright crimson red (scales)
    0x00A,  # 13: mid crimson red (scale midtone)
    0x8CE,  # 14: pale horn cream (horns & belly highlight)
    0x66E,  # 15: bright red specular highlight
]

# Clean 64x76 quantized pixel-index portrait of Barba the Dragon (4bpp palette indices into BARBA_TITLE_PAL_WORDS)
BARBA_PORTRAIT_W = 64
BARBA_PORTRAIT_H = 76
_BARBA_PORTRAIT_B64 = (
    "eNrdl9tyAyEIhkMulHbEff+3LQdR3KNt7mpn2qTZD/gBlbxe/3uBrA/omip8Qv8dbzQc1KwJUnpyDmox7f+9iAd4wT/s3ACkTq8EP+ONrov0PvgQ+"
    "WLqJ/eG17pcyQ9xJmp/HP6AE69WJHldf4e/YEulqAWAsqWtwO/wsjEO4tnwwgagN+8Cz4v6L33BmCXiOQ4g8W+YLP0LBLDa+I4TZVlkvOTjGWd95"
    "Hhmf8wjGT5qcoOrO8fVPfPFebbwgKfUDFCu6hoRqSWihXDvvmZ06agdQLESTcSVDkDShGni6C35ol7DXhPdy+cW2F3OJp203jDh27aZgcudLAYIx"
    "Tu3nLixoMENJG5HIrisI3+CIp4f4RBTFS2Vc+I62IB14wX+ZkqqJbEXSBJK5ZfRgAZwlX+qBTTFHPsGqqR1wYoBaR9qLcNLaDb1dr4Z0N15wUuz"
    "FHnc3SIAovPNgGbgvH5a+TLCFv/NDjdiK6YKSHC6ddV7UM316HzuAWgTwVnzhNiZlg7sOGY3oC1QE8zXqjxGbdM7naL7TGN3TgZ432mb5K/0jeR4"
    "0p/gnnLkwy4SJyj7VbY8ufI0eUf7YAiY8mZu8herMPkgtzR6DQlxnGYnPFrqsHcc+CuUU0Bo6eQrXho399DFDnoK9QTRY4gTVLOeRmf8VHTCBrf"
    "odMmVSF6BPR83ir0JDaoGpD5it/OnBqToMNPOs4iRgMNBqu0DNi4yfryPNf7aeDpsAH4reUbp6x2u2an1nn95ufn/eORn/ND/+lRLwi0+3MPJIXo"
    "6nAI5Xv0EsYtscZTTTWlruNfyLw2SGILP0f3aLNO1T+pXeRh0TD4tSrdrvykI+Brv0mUMyDNeEyx8+7C5UU1wFGMEOPbOufKOawxxgnjk9/gUvV7"
    "Tj9IDXsO5ZaW7T2Aft0Lqt/XSa8cnz1vA10qvdevB2zgS+LXUx74jGiPtc+13qY/hNwP3uZODbsZz9P80BN+5XxqB78I/3hxnI5CfNnPrtenx3gD"
    "QOO300gw8T6+PBiz8EbxO8DRPwHc52Nde1M8j+HZ7/h34qL+Er1XwX/gf1XRaNw=="
)


def _bgr9_to_rgb(word: int) -> tuple[int, int, int]:
    return (((word >> 1) & 7) * 36, ((word >> 5) & 7) * 36, ((word >> 9) & 7) * 36)


def _write_png(path: Path, w: int, h: int, rgba_rows: list[list[tuple[int, int, int, int]]]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in rgba_rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _decode_barba_portrait() -> list[list[int]]:
    raw = zlib.decompress(base64.b64decode(_BARBA_PORTRAIT_B64))
    assert len(raw) == BARBA_PORTRAIT_W * BARBA_PORTRAIT_H
    return [
        list(raw[y * BARBA_PORTRAIT_W : (y + 1) * BARBA_PORTRAIT_W])
        for y in range(BARBA_PORTRAIT_H)
    ]


def _make_barba_pose(base: list[list[int]], dx_head: float, dy_head: float) -> list[list[int]]:
    """Generate an arching/coiling animation frame using smooth inverse-mapped neck deformation."""
    g = [[0] * BARBA_PORTRAIT_W for _ in range(BARBA_PORTRAIT_H)]
    for y in range(BARBA_PORTRAIT_H):
        if y <= 40:
            t = 1.0
        elif y >= 62:
            t = 0.0
        else:
            u = (62 - y) / 22.0
            t = u * u * (3.0 - 2.0 * u)
        sx_off = int(round(-dx_head * t))
        sy_off = int(round(-dy_head * t))
        for x in range(BARBA_PORTRAIT_W):
            sx, sy = x + sx_off, y + sy_off
            if 0 <= sx < BARBA_PORTRAIT_W and 0 <= sy < BARBA_PORTRAIT_H:
                g[y][x] = base[sy][sx]
    return g


def _ribbon_curves(x: float) -> tuple[float, float, float, float]:
    dx = (x - 159.5) / 70.0
    d2 = dx * dx
    return 104.0 + 4.5 * d2, 117.0 + 4.5 * d2, 132.0 + 4.5 * d2, 147.0 + 3.0 * d2


def _sd_box(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
    cx, cy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    bx, by = (x1 - x0) * 0.5, (y1 - y0) * 0.5
    dx, dy = abs(px - cx) - bx, abs(py - cy) - by
    return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0)


def _sd_round_box(px: float, py: float, x0: float, y0: float, x1: float, y1: float, r: float) -> float:
    r = min(r, (x1 - x0) * 0.49, (y1 - y0) * 0.49)
    return _sd_box(px, py, x0 + r, y0 + r, x1 - r, y1 - r) - r


def _sd_d_bowl(px: float, py: float, x0: float, y0: float, x1: float, y1: float, r_left: float = 2.0) -> float:
    ry = (y1 - y0) * 0.5
    yc = (y0 + y1) * 0.5
    xc = x1 - ry
    return min(_sd_round_box(px, py, x0, y0, max(x0 + 3.0, xc), y1, r_left), math.hypot(px - xc, py - yc) - ry)


def _sd_seg(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    d2 = vx * vx + vy * vy
    t = 0.0 if d2 == 0 else max(0.0, min(1.0, (wx * vx + wy * vy) / d2))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _sd_poly(px: float, py: float, pts: list[tuple[float, float]]) -> float:
    d = 1e9
    n = len(pts)
    for i in range(n):
        ax, ay = pts[i]
        bx, by = pts[(i + 1) % n]
        ex, ey = bx - ax, by - ay
        wx, wy = px - ax, py - ay
        t = max(0.0, min(1.0, (wx * ex + wy * ey) / (ex * ex + ey * ey)))
        dx, dy = wx - ex * t, wy - ey * t
        d = min(d, dx * dx + dy * dy)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return -math.sqrt(d) if inside else math.sqrt(d)


def _sd_B(px: float, py: float) -> float:
    d_top = _sd_d_bowl(px, py, 0.0, 0.0, 25.0, 14.2, r_left=2.0)
    d_bot = _sd_d_bowl(px, py, 0.0, 11.8, 27.0, 27.0, r_left=2.0)
    d_spine = _sd_round_box(px, py, 0.0, 0.0, 11.0, 27.0, 2.0)
    d_outer = min(d_top, d_bot, d_spine)
    d_ct = _sd_d_bowl(px, py, 9.0, 5.2, 16.5, 9.8, r_left=0.8)
    d_cb = _sd_d_bowl(px, py, 9.0, 16.2, 18.0, 21.2, r_left=0.8)
    return max(d_outer, -min(d_ct, d_cb))


def _sd_A(px: float, py: float) -> float:
    d_outer = max(
        _sd_poly(px, py, [(8.5, 0.0), (19.5, 0.0), (28.0, 27.0), (0.0, 27.0)]),
        _sd_round_box(px, py, -1.0, 0.0, 29.0, 27.0, 1.8),
    )
    d_tri = _sd_poly(px, py, [(12.2, 6.0), (15.8, 6.0), (18.0, 12.8), (10.0, 12.8)])
    d_arch = _sd_round_box(px, py, 9.5, 19.2, 18.5, 34.0, 2.5)
    return max(d_outer, -min(d_tri, d_arch))


def _sd_R(px: float, py: float) -> float:
    d_top = _sd_d_bowl(px, py, 0.0, 0.0, 26.0, 14.8, r_left=2.0)
    d_stem = _sd_round_box(px, py, 0.0, 0.0, 9.5, 27.0, 1.8)
    d_leg = max(_sd_seg(px, py, 15.5, 12.5, 22.0, 27.0) - 4.9, _sd_box(px, py, 0.0, 0.0, 27.5, 27.0))
    d_outer = min(d_top, d_stem, d_leg)
    d_ct = _sd_d_bowl(px, py, 9.0, 5.2, 17.5, 10.2, r_left=0.8)
    d_arch = _sd_round_box(px, py, 9.5, 16.0, 17.2, 34.0, 2.5)
    return max(d_outer, -min(d_ct, d_arch))


def _encode_tile(px_rows: list[list[int]]) -> bytes:
    buf = bytearray(32)
    for ty in range(8):
        for tx in range(0, 8, 2):
            buf[ty * 4 + tx // 2] = ((px_rows[ty][tx] & 0xF) << 4) | (px_rows[ty][tx + 1] & 0xF)
    return bytes(buf)


def _build_emblem_logo(s2disasm_dir: Path) -> tuple[list[list[int]], bytes, bytes, int]:
    """Replace 'SONIC THE HEDGEHOG' with 'BARBA THE DRAGON' in ArtNem_Title & MapEng_TitleLogo."""
    orig_tiles = decompress_nemesis((s2disasm_dir / "art" / "nemesis" / "Main patterns from title screen.nem").read_bytes())
    orig_map_b = decompress_enigma(
        (s2disasm_dir / "mappings" / "misc" / "Sonic the Hedgehog 2 title screen logo mappings.eni").read_bytes()
    )
    orig_words = [struct.unpack_from(">H", orig_map_b, i * 2)[0] for i in range(40 * 28)]

    orig_grid = [[0] * 320 for _ in range(224)]
    for cy in range(28):
        for cx in range(40):
            w = orig_words[cy * 40 + cx]
            if w == 0:
                continue
            tid = w & 0x7FF
            hf = (w >> 11) & 1
            vf = (w >> 12) & 1
            tile = orig_tiles[tid * 32 : (tid + 1) * 32]
            for py in range(8):
                sy = 7 - py if vf else py
                for px in range(8):
                    sx = 7 - px if hf else px
                    b = tile[sy * 4 + sx // 2]
                    orig_grid[cy * 8 + py][cx * 8 + px] = (b >> 4) if (sx % 2 == 0) else (b & 0xF)

    # Clear SONIC + THE HEDGEHOG back to clean red/white curved ribbon
    out_grid = [list(r) for r in orig_grid]
    for x in range(91, 229):
        y_top, y_w_top, y_w_bot, _ = _ribbon_curves(x)
        for y in range(104, 148):
            if y < y_top:
                continue
            if y < y_w_top:
                out_grid[y][x] = 0xC
            elif y < y_w_bot:
                out_grid[y][x] = 0xA
            else:
                out_grid[y][x] = 0xC

    # Clean edge artifacts along x=88..90 and x=229..231 without disturbing blue star borders
    for x in (88, 89, 90, 229, 230, 231):
        for y in range(108, 139):
            if orig_grid[y][x] in (1, 3, 4, 5, 7, 8, 9, 10, 11):
                if x <= 90:
                    if y < 121:
                        out_grid[y][x] = 0xC
                    elif y < 125:
                        out_grid[y][x] = 0xA
                    elif y <= 135:
                        out_grid[y][x] = 2
                    else:
                        out_grid[y][x] = 0xC
                else:
                    if y < 120:
                        out_grid[y][x] = 0xC
                    elif y < 124:
                        out_grid[y][x] = 0xA
                    elif y <= 135:
                        out_grid[y][x] = 2
                    else:
                        out_grid[y][x] = 0xC

    # Remove the big '2' below the ribbon and reconstruct the clean bottom arc of the emblem ring
    # Ring center is at y = 99 (top outer edge y=36 mirrors to bottom outer edge y=162).
    # First clear the '2' completely for y >= 163
    for y in range(163, 194):
        for x in range(130, 190):
            out_grid[y][x] = 0

    # Reconstruct y=148..162 inside the '2' footprint by mirroring the clean top outer ring (y=36..50),
    # filling the yellow band cleanly with bright yellow (6) and a 1px gold rim (7) at the bottom inner edge,
    # and matching the exact left/right blue ring transition without notches.
    for y in range(148, 163):
        mir_y = 198 - y  # 50 down to 36
        for x in range(138, 182):
            c = orig_grid[mir_y][x]
            if y <= 155 or (c in (6, 7, 8)) or (42 <= mir_y <= 50 and (135 <= x <= 152 or 167 <= x <= 184)):
                # Inside yellow ring band: bright yellow (6) with subtle 1px gold rim (7) next to bottom blue ring
                c = 7 if y >= 156 else 6
            if c == 0xA:
                c = 4
            elif c == 0xB:
                c = 5
            out_grid[y][x] = c

    # Smooth the transition at x=136..138 and x=181..183 where the '2' outline met the blue/yellow ring
    for y in range(155, 161):
        for x in (136, 137, 182, 183):
            if out_grid[y][x] in (1, 2, 3, 4, 5, 0xA, 0xB):
                mir_c = orig_grid[198 - y][x]
                if mir_c in (6, 7, 8):
                    out_grid[y][x] = 6 if y == 155 else 7
                elif mir_c in (0, 1, 2, 3, 4, 5):
                    out_grid[y][x] = mir_c

    # Restore crisp 1px dark ribbon bottom shadow across the ring at y=148 (and subtle cast shadow at y=149..150)
    for x in range(122, 198):
        if out_grid[147][x] == 0xC:
            out_grid[148][x] = 9
            if out_grid[149][x] == 6:
                out_grid[149][x] = 8
            if out_grid[150][x] == 6:
                out_grid[150][x] = 7

    # Crisp 1px black outer border along the reconstructed bottom arc (y=159..162)
    for y in range(158, 163):
        for x in range(134, 186):
            if out_grid[y][x] != 0 and out_grid[y + 1][x] == 0:
                out_grid[y][x] = 1

    # Render "BARBA"
    letters = [
        (_sd_B, 27, 94),
        (_sd_A, 28, 120),
        (_sd_R, 28, 147),
        (_sd_B, 27, 174),
        (_sd_A, 28, 200),
    ]
    W, H, Y0 = 320, 224, 109
    masks = []
    for fn, lw, x0 in letters:
        m = [[False] * W for _ in range(H)]
        dists = [[99.0] * W for _ in range(H)]
        for y in range(Y0 - 2, Y0 + 31):
            for x in range(x0 - 2, x0 + lw + 3):
                d = fn(x - x0 + 0.5, y - Y0 + 0.5)
                dists[y][x] = d
                m[y][x] = d <= 0.0
        masks.append((m, dists, x0, lw))

    any_fill = [[any(lm[0][y][x] for lm in masks) for x in range(W)] for y in range(H)]
    for y in range(H):
        for x in range(W):
            if any_fill[y][x]:
                for dx, dy in ((1, 1), (2, 1), (1, 2), (2, 2), (3, 2), (2, 3), (3, 3)):
                    out_grid[y + dy][x + dx] = 1
    for y in range(H):
        for x in range(W):
            if any_fill[y][x]:
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        if not any_fill[y + dy][x + dx]:
                            out_grid[y + dy][x + dx] = 1

    for m, dists, x0, lw in masks:
        for y in range(Y0, Y0 + 28):
            for x in range(x0, x0 + lw):
                if not m[y][x]:
                    continue
                y_hor = 124.2 + 0.7 * math.sin((x - 160.0) / 28.0)
                dy = y - y_hor
                d_edge = -dists[y][x]
                if dy < -11.5:
                    c = 3
                elif dy < -8.0:
                    c = 4
                elif dy < -4.5:
                    c = 5
                elif dy < -0.5:
                    c = 0xB
                elif dy < 0.7:
                    c = 0xA
                elif dy < 2.0:
                    c = 9
                elif dy < 4.5:
                    c = 8
                else:
                    c = 7
                if d_edge <= 1.3 and y < y_hor - 2.0 and (not m[y - 1][x] or not m[y][x - 1]):
                    c = 0xA if dy > -7.0 else (4 if c == 3 else 5)
                if y >= Y0 + 24 and not m[y + 1][x]:
                    c = 0xA
                if -4.5 <= dy < -0.5 and d_edge <= 1.2 and not m[y][x + 1]:
                    c = 0xA
                out_grid[y][x] = c

    for idx in range(1, len(masks)):
        m_cur, _, x0, _ = masks[idx]
        m_prev, _, _, _ = masks[idx - 1]
        for y in range(Y0 - 1, Y0 + 29):
            for x in range(x0 - 1, x0 + 6):
                if m_cur[y][x] and (m_prev[y][x] or m_prev[y][x - 1]):
                    out_grid[y][x - 1] = 1

    # Render "THE DRAGON" matching the exact 6x6 font of "THE HEDGEHOG"
    def extract_glyph(gx0: int, gw: int) -> list[str]:
        return ["".join("#" if orig_grid[y][gx0 + dx] == 0xA else "." for dx in range(gw)) for y in range(140, 146)]

    sub_glyphs = {
        "T": extract_glyph(120, 6),
        "H": extract_glyph(127, 6),
        "E": extract_glyph(134, 5),
        "D": extract_glyph(159, 6),
        "G": extract_glyph(166, 6),
        "O": extract_glyph(186, 6),
        "R": ["#####.", "##..##", "#####.", "####..", "##.##.", "##..##"],
        "A": [".####.", "##..##", "######", "######", "##..##", "##..##"],
        "N": ["##..##", "###.##", "######", "##.###", "##..##", "##..##"],
    }
    sx = 128
    sub_white: set[tuple[int, int]] = set()
    for ch in "THE DRAGON":
        if ch == " ":
            sx += 5
            continue
        g = sub_glyphs[ch]
        for dy, row in enumerate(g):
            for dx, px_ch in enumerate(row):
                if px_ch == "#":
                    sub_white.add((sx + dx, 140 + dy))
        sx += len(g[0]) + 1

    for x, y in sub_white:
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if (x + dx, y + dy) not in sub_white:
                    out_grid[y + dy][x + dx] = 1
        if (x + 1, y + 2) not in sub_white:
            out_grid[y + 2][x + 1] = 1
    for x, y in sub_white:
        out_grid[y][x] = 0xA

    # Preserve BG tiles 0..90 verbatim, pack updated emblem tiles starting at index 91
    bg_chunk = orig_tiles[: BG_TILE_COUNT * 32]
    logo_tiles: list[bytes] = []
    tile_lookup: dict[bytes, tuple[int, int]] = {}
    map_words: list[int] = []

    for cy in range(28):
        for cx in range(40):
            cell = [out_grid[cy * 8 + py][cx * 8 : cx * 8 + 8] for py in range(8)]
            if all(v == 0 for r in cell for v in r):
                map_words.append(0x0000)
                continue
            raw_norm = _encode_tile(cell)
            if raw_norm in tile_lookup:
                tid, flips = tile_lookup[raw_norm]
                map_words.append(flips | (BG_TILE_COUNT + tid))
                continue
            tid = len(logo_tiles)
            logo_tiles.append(raw_norm)
            for hf in (0, 1):
                for vf in (0, 1):
                    var = [[cell[7 - y if vf else y][7 - x if hf else x] for x in range(8)] for y in range(8)]
                    key = _encode_tile(var)
                    if key not in tile_lookup:
                        tile_lookup[key] = (tid, (vf << 12) | (hf << 11))
            map_words.append(BG_TILE_COUNT + tid)

    total_tiles = BG_TILE_COUNT + len(logo_tiles)
    if total_tiles > MAX_TITLE_TILES:
        raise ValueError(f"ArtNem_Title uses {total_tiles} tiles (max {MAX_TITLE_TILES})")

    art_nem = compress_nemesis(bg_chunk + b"".join(logo_tiles))
    map_eni = compress_enigma(b"".join(struct.pack(">H", w) for w in map_words))
    return out_grid, art_nem, map_eni, total_tiles


def _pack_sprite_grid(
    grid: list[list[int]],
    tile_pool: list[bytes],
    tile_lookup: dict[bytes, int],
    *,
    x_origin: int,
    y_origin: int,
    pal: int,
    pri: int,
) -> list[tuple[int, int, int, int, int, int, int, int, int]]:
    """Pack a rectangular pixel grid into <=4x4 hardware sprite pieces (column-major tiles)."""
    h = len(grid)
    w = len(grid[0])
    tw = (w + 7) // 8
    th = (h + 7) // 8
    pieces: list[tuple[int, int, int, int, int, int, int, int, int]] = []

    for by in range(0, th, 4):
        for bx in range(0, tw, 4):
            bw = min(4, tw - bx)
            bh = min(4, th - by)
            # Find tight non-empty tile bounds inside this <=4x4 block
            non_empty = []
            for cx in range(bw):
                for cy in range(bh):
                    tx = bx + cx
                    ty = by + cy
                    cell = [
                        [
                            grid[ty * 8 + py][tx * 8 + px]
                            if (ty * 8 + py < h and tx * 8 + px < w)
                            else 0
                            for px in range(8)
                        ]
                        for py in range(8)
                    ]
                    if any(v != 0 for r in cell for v in r):
                        non_empty.append((cx, cy))
            if not non_empty:
                continue
            cx0 = min(c[0] for c in non_empty)
            cx1 = max(c[0] for c in non_empty)
            cy0 = min(c[1] for c in non_empty)
            cy1 = max(c[1] for c in non_empty)
            pw = cx1 - cx0 + 1
            ph = cy1 - cy0 + 1

            # Column-major tile sequence for this sprite piece
            piece_tiles: list[bytes] = []
            for cx in range(cx0, cx1 + 1):
                for cy in range(cy0, cy1 + 1):
                    tx = bx + cx
                    ty = by + cy
                    cell = [
                        [
                            grid[ty * 8 + py][tx * 8 + px]
                            if (ty * 8 + py < h and tx * 8 + px < w)
                            else 0
                            for px in range(8)
                        ]
                        for py in range(8)
                    ]
                    piece_tiles.append(_encode_tile(cell))

            blob = b"".join(piece_tiles)
            if blob in tile_lookup:
                tbase = tile_lookup[blob]
            else:
                tbase = len(tile_pool)
                tile_pool.extend(piece_tiles)
                tile_lookup[blob] = tbase

            pieces.append((
                x_origin + (bx + cx0) * 8,
                y_origin + (by + cy0) * 8,
                pw,
                ph,
                tbase,
                0,
                0,
                pal,
                pri,
            ))
    return pieces


def _fmt_hex(v: int) -> str:
    if v < 0:
        return f"-${-v:X}" if -v >= 10 else f"-{-v}"
    return f"${v:X}" if v >= 10 else f"{v}"


def _build_title_sprites(emblem_grid: list[list[int]], s2disasm_dir: Path) -> tuple[bytes, str, int]:
    """Build ArtNem_TitleSprites.nem and Map_obj0E.asm with Barba frames + updated LogoTop + TitleStars."""
    orig_sprites = decompress_nemesis(
        (s2disasm_dir / "art" / "nemesis" / "Sonic and Tails from title screen.nem").read_bytes()
    )

    tile_pool: list[bytes] = [b"\x00" * 32]  # Tile 0: empty transparent tile
    tile_lookup: dict[bytes, int] = {}

    base = _decode_barba_portrait()
    poses = {
        5: _make_barba_pose(base, -3.0, 5.0),
        6: _make_barba_pose(base, -1.0, 2.0),
        7: _make_barba_pose(base, 1.0, -2.0),
        8: _make_barba_pose(base, 0.0, -1.0),
        0x12: base,
    }
    barba_frames = {
        fid: _pack_sprite_grid(
            poses[fid],
            tile_pool,
            tile_lookup,
            x_origin=0,
            y_origin=8,
            pal=1,
            pri=1,
        )
        for fid in (5, 6, 7, 8, 0x12)
    }

    # LogoTop strip: x = 88..231 (-$48..+$47), y = 104..111 (0..7), pal=3, pri=1
    # Keep pixels above ribbon top curve transparent so Barba's neck passes cleanly in front of emblem & behind ribbon!
    top_strip = [[0] * 144 for _ in range(8)]
    for x in range(144):
        gx = 88 + x
        y_top, _, _, _ = _ribbon_curves(gx)
        for y in range(8):
            gy = 104 + y
            if gy >= y_top:
                top_strip[y][x] = emblem_grid[gy][gx]
    logo_top_pieces = _pack_sprite_grid(
        top_strip,
        tile_pool,
        tile_lookup,
        x_origin=-0x48,
        y_origin=0,
        pal=3,
        pri=1,
    )

    # Preserve original TitleStars ($291..$29F) and TM ($2A0..$2A1)
    star_base = len(tile_pool)
    for orig_tid in range(0x291, 0x2A2):
        tile_pool.append(orig_sprites[orig_tid * 32 : (orig_tid + 1) * 32])
    tm_tile = star_base + (0x2A0 - 0x291)

    total_tiles = len(tile_pool)
    if total_tiles > MAX_TITLE_SPRITE_TILES:
        raise ValueError(f"ArtNem_TitleSprites uses {total_tiles} tiles (max {MAX_TITLE_SPRITE_TILES})")

    art_nem = compress_nemesis(b"".join(tile_pool))

    # Build Map_obj0E.asm with all 20 frame slots (0..$13)
    logo_top_tm_pieces = list(logo_top_pieces) + [(0x58, 8, 2, 1, tm_tile, 0, 0, 3, 1)]
    frame_defs: dict[int, tuple[str, list[tuple[int, int, int, int, int, int, int, int, int]]]] = {
        0: ("Map_obj0E_Empty", []),
        1: ("Map_obj0E_Empty", []),
        2: ("Map_obj0E_Empty", []),
        3: ("Map_obj0E_Empty", []),
        4: ("Map_obj0E_Empty", []),
        5: ("Map_obj0E_Barba0", barba_frames[5]),
        6: ("Map_obj0E_Barba1", barba_frames[6]),
        7: ("Map_obj0E_Barba2", barba_frames[7]),
        8: ("Map_obj0E_Barba3", barba_frames[8]),
        9: ("Map_obj0E_Empty", []),
        0xA: ("Map_obj0E_LogoTop", logo_top_pieces),
        0xB: ("Map_obj0E_LogoTopTM", logo_top_tm_pieces),
        0xC: ("Map_obj0E_Star0", [(-4, -4, 1, 1, star_base + 0, 0, 0, 1, 0)]),
        0xD: ("Map_obj0E_Star1", [(-8, -8, 2, 2, star_base + 1, 0, 0, 1, 0)]),
        0xE: ("Map_obj0E_Star2", [(-12, -12, 3, 3, star_base + 5, 0, 0, 1, 0)]),
        0xF: ("Map_obj0E_Star3", [(-4, -4, 1, 1, star_base + 14, 0, 0, 1, 0)]),
        0x10: ("Map_obj0E_SmallStar", [(-8, -4, 2, 1, tm_tile, 0, 0, 0, 1)]),
        0x11: (
            "Map_obj0E_Mask",
            [
                (8, 0, 1, 4, 0, 0, 0, 0, 0),
                (0, 0, 1, 4, 0, 0, 0, 0, 0),
                (8, 0x20, 1, 4, 0, 0, 0, 0, 0),
                (0, 0x20, 1, 4, 0, 0, 0, 0, 0),
            ],
        ),
        0x12: ("Map_obj0E_BarbaFinal", barba_frames[0x12]),
        0x13: ("Map_obj0E_Empty", []),
    }

    lines = ["Map_obj0E:\tmappingsTable"]
    for fid in range(20):
        lbl, _ = frame_defs[fid]
        lines.append(f"\tmappingsTableEntry.w\t{lbl}")
    lines.append("")

    emitted: set[str] = set()
    for fid in range(20):
        lbl, pcs = frame_defs[fid]
        if lbl in emitted:
            continue
        emitted.add(lbl)
        lines.append(f"{lbl}:\tspriteHeader")
        for x, y, pw, ph, tid, xf, yf, pal, pri in pcs:
            lines.append(
                f"\tspritePiece\t{_fmt_hex(x)}, {_fmt_hex(y)}, {pw}, {ph}, {_fmt_hex(tid)}, {xf}, {yf}, {pal}, {pri}"
            )
        lines.append(f"{lbl}_End")
        lines.append("")
    lines.append("\teven\n")

    return art_nem, "\n".join(lines), total_tiles


def compile_barba_title(s2disasm_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Generate Barba title screen art, Enigma logo map, sprite mappings, and palette."""
    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)

    emblem_grid, title_nem, logo_eni, title_tiles_count = _build_emblem_logo(s2disasm_dir)
    sprites_nem, obj0e_asm, sprite_tiles_count = _build_title_sprites(emblem_grid, s2disasm_dir)
    pal_bytes = b"".join(struct.pack(">H", w) for w in BARBA_TITLE_PAL_WORDS)

    (barba_dir / "ArtNem_Title.nem").write_bytes(title_nem)
    (barba_dir / "MapEng_TitleLogo.eni").write_bytes(logo_eni)
    (barba_dir / "ArtNem_TitleSprites.nem").write_bytes(sprites_nem)
    (barba_dir / "Map_obj0E.asm").write_text(obj0e_asm, encoding="utf-8")
    (barba_dir / "Pal_TitleBarba.bin").write_bytes(pal_bytes)

    if preview_path is not None:
        pal_emblem = [
            _bgr9_to_rgb(struct.unpack_from(">H", b_data, i * 2)[0])
            for b_data in [(s2disasm_dir / "art" / "palettes" / "Title Emblem.bin").read_bytes()]
            for i in range(16)
        ]
        pal_bg = [
            _bgr9_to_rgb(struct.unpack_from(">H", b_data, i * 2)[0])
            for b_data in [(s2disasm_dir / "art" / "palettes" / "Title Background.bin").read_bytes()]
            for i in range(16)
        ]
        pal_barba = [_bgr9_to_rgb(w) for w in BARBA_TITLE_PAL_WORDS]
        raw_title = decompress_nemesis(title_nem)
        map_bg = [
            struct.unpack_from(
                ">H",
                decompress_enigma((s2disasm_dir / "mappings" / "misc" / "Mappings for title screen background.eni").read_bytes()),
                i * 2,
            )[0]
            for i in range(40 * 28)
        ]
        full = [[(0, 72, 252, 255) for _ in range(320)] for _ in range(224)]
        for cy in range(28):
            for cx in range(40):
                w = map_bg[cy * 40 + cx]
                if w == 0:
                    continue
                tid = w & 0x7FF
                hf = (w >> 11) & 1
                vf = (w >> 12) & 1
                t = raw_title[tid * 32 : (tid + 1) * 32]
                for py in range(8):
                    sy = 7 - py if vf else py
                    for px in range(8):
                        sx = 7 - px if hf else px
                        b = t[sy * 4 + sx // 2]
                        c = (b >> 4) if (sx % 2 == 0) else (b & 0xF)
                        if c != 0:
                            full[cy * 8 + py][cx * 8 + px] = (*pal_bg[c], 255)
        for y in range(224):
            for x in range(320):
                c = emblem_grid[y][x]
                if c != 0:
                    full[y][x] = (*pal_emblem[c], 255)
        barba = _decode_barba_portrait()
        bx0, by0 = 128, 35
        for y in range(BARBA_PORTRAIT_H):
            for x in range(BARBA_PORTRAIT_W):
                k = barba[y][x]
                if k != 0:
                    gy = by0 + y
                    if gy < 112:
                        full[gy][bx0 + x] = (*pal_barba[k], 255)
        for y in range(104, 112):
            for x in range(88, 232):
                y_top, _, _, _ = _ribbon_curves(x)
                if y >= y_top and emblem_grid[y][x] != 0:
                    full[y][x] = (*pal_emblem[emblem_grid[y][x]], 255)
        _write_png(preview_path, 320, 224, full)

    return {
        "title_tiles": title_tiles_count,
        "title_sprites_tiles": sprite_tiles_count,
        "art_title_nem_bytes": len(title_nem),
        "art_sprites_nem_bytes": len(sprites_nem),
    }
