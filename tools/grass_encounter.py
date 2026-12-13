"""Compile Zelda II Grass Encounter level tiles, mappings, palette, HUD life icon, and enemies.

All Zelda II pixels are extracted at build time from ``roms/z2.nes``.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from barba_art import (
    GENESIS_PAL0_RGB,
    P_AMBER,
    P_BLACK,
    P_CREAM,
    P_DARK_RED,
    P_GOLD,
    P_RED,
    P_TRANS,
    P_WHITE,
    Z2_CHR_OFFSET,
    _decode_nes_tile,
    load_z2_rom,
)
from sonic_codecs import (
    compress_kosinski,
    compress_nemesis,
    decompress_kosinski,
    decompress_nemesis,
)

# Blue ramp in Pal_SonicTails (for Blue Bot slime!)
P_BLUE_DARK = 2
P_BLUE_MID = 3
P_BLUE_BRIGHT = 4
P_BLUE_LIGHT = 5

# Zelda II West Hyrule Grass Encounter daytime sky blue (NES $22 -> Genesis 9-bit BGR)
Z2_SKY_BGR = 0x0EA6

# BG tile pool inside EHZ_HTZ.kos (exclusively used by BG chunks 0xF8..0xFF)
BG_TILE_POOL_START = 0x24A
BG_TILE_POOL_END = 0x2FA  # exclusive (176 slots)

# Freed palm-tree tile range in GrassEncounter.kos reused for FG Zelda II earth blocks
FG_EARTH_TILE_START = 0x1F8

# Palm tree, Sonic-style lollipop bush, and static flower-bush blocks in BM16_EHZ (non-solid decorative blocks)
TREE_AND_BUSH_CLEAR_BLOCKS = set(range(304, 369)) | {111, 173, 175, 184, 192}
# Static flower-topped flat grass blocks (col_idx=164, matching block 5)
FLOWER_GRASS_REPLACE_BLOCKS = {93, 94}
# Grass-top slope blocks under trees/bushes that match block 30's collision (col_idx=12)
GRASS_BASE_REPLACE_BLOCKS = {165, 369}
# Pure interior solid dirt blocks in BM16_EHZ are detected dynamically (< 300, opaque, non-green)
# so every Sonic 2 chocolate-bar bevel block becomes Zelda II cobblestone/earth.
FG_DIRT_BLOCK_LIMIT = 300


def _z2_tile(z2: bytes, bank4k: int, tid: int) -> list[list[int]]:
    off = Z2_CHR_OFFSET + bank4k * 4096 + tid * 16
    return _decode_nes_tile(z2[off : off + 16])


def _z2_pair(z2: bytes, bank4k: int, tid: int) -> list[list[int]]:
    return _z2_tile(z2, bank4k, tid) + _z2_tile(z2, bank4k, tid + 1)


def _resize_grid(grid: list[list[int]], new_w: int, new_h: int) -> list[list[int]]:
    old_h, old_w = len(grid), len(grid[0])
    return [
        [
            grid[min(old_h - 1, (y * old_h) // new_h)][min(old_w - 1, (x * old_w) // new_w)]
            for x in range(new_w)
        ]
        for y in range(new_h)
    ]


def _outline_and_map(
    nes_grid: list[list[int]],
    cmap: dict[int, int],
    *,
    shade_map: dict[int, int] | None = None,
) -> list[list[int]]:
    """Map 2-bit NES grid (0..3) to Genesis palette indices and add 1px black outline."""
    h, w = len(nes_grid), len(nes_grid[0])
    out = [[P_TRANS] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            v = nes_grid[y][x]
            if v == 0:
                if any(
                    0 <= nx < w and 0 <= ny < h and nes_grid[ny][nx] != 0
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    out[y][x] = P_BLACK
            else:
                c = cmap[v]
                if shade_map and v in shade_map and y + 1 < h and nes_grid[y + 1][x] == 0:
                    c = shade_map[v]
                out[y][x] = c
    return out


def _pad_canvas(grid: list[list[int]], target_w: int, target_h: int, anchor: str = "center") -> list[list[int]]:
    h, w = len(grid), len(grid[0])
    out = [[P_TRANS] * target_w for _ in range(target_h)]
    ox = (target_w - w) // 2
    oy = (target_h - h) if anchor == "bottom" else (target_h - h) // 2
    for y in range(h):
        for x in range(w):
            if 0 <= oy + y < target_h and 0 <= ox + x < target_w:
                out[oy + y][ox + x] = grid[y][x]
    return out


def _encode_8x8_tile(grid8: list[list[int]]) -> bytes:
    """Encode an 8x8 pixel grid (indices 0..15) into a 32-byte 4bpp Genesis tile."""
    buf = bytearray(32)
    for py in range(8):
        for px in range(0, 8, 2):
            c0 = grid8[py][px] & 0xF
            c1 = grid8[py][px + 1] & 0xF
            buf[py * 4 + px // 2] = (c0 << 4) | c1
    return bytes(buf)


def _grid_to_col_tiles(grid: list[list[int]]) -> list[bytes]:
    """Encode a (8*W)x(8*H) grid into column-major 32-byte 4bpp Genesis tiles."""
    h, w = len(grid), len(grid[0])
    assert w % 8 == 0 and h % 8 == 0
    tiles: list[bytes] = []
    for tx in range(w // 8):
        for ty in range(h // 8):
            sub = [grid[ty * 8 + py][tx * 8 : tx * 8 + 8] for py in range(8)]
            tiles.append(_encode_8x8_tile(sub))
    return tiles


def _tile_hflip(grid8: list[list[int]]) -> list[list[int]]:
    return [row[::-1] for row in grid8]


def _tile_vflip(grid8: list[list[int]]) -> list[list[int]]:
    return grid8[::-1]


def _build_palettes() -> tuple[bytes, bytes]:
    """Build Zelda II West Hyrule Grass Encounter Pal_Grass (96B) & Water cycle (32B)."""
    # Line 1: Zelda II sky blue ($22), deep cobalt->foam waterfall blues, whites/greys (HUD + Zelda II clouds), gold
    pal1 = [
        Z2_SKY_BGR, 0x0000, 0x0A20, 0x0C62, 0x0EA6, 0x0420, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0E86, 0x00CE, 0x0068, 0x0EA8, 0x0ECA,
    ]
    # Line 2: Zelda II sky ($22), black ($0F), desert sand/earth (2..7), Zelda II meadow greens (8..15)
    pal2 = [
        Z2_SKY_BGR, 0x0000, 0x0022, 0x0024, 0x0246, 0x0268, 0x048A, 0x06AC,
        0x0020, 0x0042, 0x0262, 0x0284, 0x0286, 0x02A4, 0x04C6, 0x04C8,
    ]
    # Line 3: Sky ($22), tall grass greens & subtle wildflower highlights
    pal3 = [
        Z2_SKY_BGR, 0x0020, 0x0000, 0x0246, 0x06AC, 0x0024, 0x0EEE, 0x006E,
        0x004C, 0x000A, 0x04CE, 0x0060, 0x0040, 0x0082, 0x00C6, 0x02E6,
    ]
    pal_bytes = struct.pack(">48H", *(pal1 + pal2 + pal3))
    water_cycle = [
        0x0A20, 0x0C42, 0x0E64, 0x0ECA,
        0x0ECA, 0x0A20, 0x0C42, 0x0E64,
        0x0E64, 0x0ECA, 0x0A20, 0x0C42,
        0x0C42, 0x0E64, 0x0ECA, 0x0A20,
    ]
    return pal_bytes, struct.pack(">16H", *water_cycle)


def _is_checker_tile(td: bytes) -> bool:
    """Detect EHZ's solid 4x4 geometric checkerboard dirt tiles."""
    px = [
        [(td[y * 4 + x // 2] >> 4) if x % 2 == 0 else (td[y * 4 + x // 2] & 0xF) for x in range(8)]
        for y in range(8)
    ]
    vals = {v for row in px for v in row}
    if not (vals <= {1, 2, 3, 4, 5, 6, 7}) or len(vals) < 2:
        return False
    q00 = [r[:4] for r in px[:4]]
    q01 = [r[4:] for r in px[:4]]
    q10 = [r[:4] for r in px[4:]]
    q11 = [r[4:] for r in px[4:]]
    return q00 == q11 and q01 == q10 and q00 != q01


def _scaled_z2_16x16(z2: bytes) -> list[list[int]]:
    """Build a 1.33x-scaled 16x16 Zelda II grass/desert pattern from Bank 9 $A0..$A3."""
    t = [_z2_tile(z2, 9, tid) for tid in (0xA0, 0xA1, 0xA2, 0xA3)]
    full16 = [[t[(y // 8) * 2 + (x // 8)][y % 8][x % 8] for x in range(16)] for y in range(16)]
    return [[full16[(y * 12) // 16][(x * 12) // 16] for x in range(16)] for y in range(16)]


def _build_z2_earth_grid(z2: bytes, variant: int) -> list[list[int]]:
    """Build an 8x8 quadrant of a 1.33x-scaled 16x16 Zelda II desert ground block (Pal 2 indices 3..6)."""
    scaled16 = _scaled_z2_16x16(z2)
    earth_map = {0: 4, 1: 3, 2: 5, 3: 6}
    sx = 1 if (variant % 4) in (2, 3) else 0
    sy = 1 if (variant % 4) in (1, 3) else 0
    return [
        [earth_map[scaled16[sy * 8 + y][sx * 8 + x]] for x in range(8)]
        for y in range(8)
    ]


def _build_z2_earth_tile(z2: bytes, variant: int) -> bytes:
    return _encode_8x8_tile(_build_z2_earth_grid(z2, variant))


def _blit_nes_tile(
    canvas: list[list[tuple[int, int]]],
    ox: int,
    oy: int,
    nes_tile: list[list[int]],
    cmap: dict[int, tuple[int, int]],
    *,
    hflip: bool = False,
) -> None:
    """Blit an 8x8 NES tile onto a (pal_line, color_idx) canvas; None skips pixel."""
    h, w = len(canvas), len(canvas[0])
    for y in range(8):
        yy = oy + y
        if not (0 <= yy < h):
            continue
        for x in range(8):
            xx = ox + x
            if not (0 <= xx < w):
                continue
            sx = 7 - x if hflip else x
            val = cmap.get(nes_tile[y][sx])
            if val is not None and val[1] != 0:
                canvas[yy][xx] = val


def _build_z2_cave_wall_grid(z2: bytes, variant: int) -> list[list[int]]:
    """Build a dark recessed 8x8 Zelda II cave brick grid in Pal 2 shadow indices (1..4)."""
    src = _z2_tile(z2, 9, 0x64 if variant % 2 == 0 else 0x65)
    cave_map = {0: 2, 1: 1, 2: 3, 3: 4}
    return [[cave_map[src[y][x]] for x in range(8)] for y in range(8)]


def _build_z2_cave_wall_tile(z2: bytes, variant: int) -> bytes:
    return _encode_8x8_tile(_build_z2_cave_wall_grid(z2, variant))


def _decode_4bpp_tile(td: bytes) -> list[list[int]]:
    return [
        [(td[y * 4 + x // 2] >> 4) if x % 2 == 0 else (td[y * 4 + x // 2] & 0xF) for x in range(8)]
        for y in range(8)
    ]


def _build_z2_background_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build a clean, spacious 512x256 Zelda II Grass + Forest Encounter background.

    Each pixel stores (pal_line, color_idx), where (1, 0) is transparent sky (Z2_SKY_BGR).
    Uses Zelda II graphics selectively to define key features (clouds, barked tree trunks,
    and spaced boulders) while keeping canopies, distant hills, and the lower meadow
    clean and uncluttered so Sonic's foreground terrain reads clearly:
    - y =   0.. 47: Bright Zelda II sky + Zelda II clouds ($B3..$B8, Pal 1, slow scroll)
    - y =  48..127: Sculpted forest canopies over Zelda II tree trunks ($6C/$6D), smooth
                    distant rolling hills, and sparse Zelda II boulders ($BE..$C1) in Pal 2
    - y = 128..255: Calm, softly shaded distant meadow with subtle horizontal depth bands
    """
    w, h = 512, 256
    canvas: list[list[tuple[int, int]]] = [[(1, 0)] * w for _ in range(h)]

    def ztile(tid: int) -> list[list[int]]:
        return _z2_tile(z2, 9, tid)

    # 1. Zelda II Clouds (Bank 9 $B3..$B8) in Pal 1 (kept within y = 14..45)
    cloud_cmap = {0: (1, 0), 1: (1, 6), 2: (1, 7), 3: (1, 8)}

    def draw_z2_cloud(x0: int, y0: int, mid_cols: int, *, double_tier: bool = False) -> None:
        if double_tier and mid_cols >= 3:
            upper = [0xB3] + [0xB5] * (mid_cols - 2) + [0xB7]
            for i, tid in enumerate(upper):
                _blit_nes_tile(canvas, (x0 + 8 + i * 8) % w, y0 - 4, ztile(tid), cloud_cmap)
            for x in range(x0 + 13, x0 + 8 + (mid_cols - 1) * 8 + 1):
                for yy in range(y0 + 1, y0 + 5):
                    if 0 <= yy < h and canvas[yy][x % w] == (1, 0):
                        canvas[yy][x % w] = (1, 6)
        top_row = [0xB3] + [0xB5] * mid_cols + [0xB7]
        bot_row = [0xB4] + [0xB6] * mid_cols + [0xB8]
        for i, tid in enumerate(top_row):
            _blit_nes_tile(canvas, (x0 + i * 8) % w, y0, ztile(tid), cloud_cmap)
        for i, tid in enumerate(bot_row):
            _blit_nes_tile(canvas, (x0 + i * 8) % w, y0 + 8, ztile(tid), cloud_cmap)

    draw_z2_cloud(24, 24, 2)
    draw_z2_cloud(120, 14, 1)
    draw_z2_cloud(216, 22, 4, double_tier=True)
    draw_z2_cloud(336, 16, 2)
    draw_z2_cloud(432, 26, 3)

    # 2. Smooth Distant Rolling Hills (y = 104..127) across the full 512px loop
    #    Gentle, low-contrast silhouette so it recedes cleanly behind the foreground.
    import math

    for x in range(w):
        ridge_y = int(111 + 6 * math.sin(2 * math.pi * x / 256.0) + 3 * math.cos(2 * math.pi * x / 128.0))
        for y in range(ridge_y, 128):
            if y == ridge_y:
                canvas[y][x] = (2, 11)
            elif y <= ridge_y + 2:
                canvas[y][x] = (2, 10)
            else:
                canvas[y][x] = (2, 9)

    # 3. Zelda II Forest Groves: keep the crisp $6C/$6D tree trunks, topped with clean
    #    rounded foliage canopies (no noisy $A0..$A3 static tiling).
    t_6c, t_6d = ztile(0x6C), ztile(0x6D)
    trunk_cmap = {0: (2, 2), 1: (2, 1), 2: (2, 3), 3: (2, 5)}
    rock_cmap = {1: (2, 1), 2: (2, 3), 3: (2, 5)}

    forest_groves = (
        (2, 16, (4, 9, 13)),
        (34, 48, (36, 41, 45)),
    )

    def draw_canopy_pass(cx: int, cy: int, rx: int, ry: int, *, outline_only: bool) -> None:
        for dy in range(-ry, ry + 1):
            yy = cy + dy
            if not (48 <= yy < 128):
                continue
            for dx in range(-rx, rx + 1):
                xx = (cx + dx) % w
                scallop = 0.08 * math.sin(dx * 0.45)
                dist = (dx / rx) ** 2 + (dy / ry) ** 2 + scallop
                if dist <= 1.0:
                    if outline_only:
                        canvas[yy][xx] = (2, 11) if dy < -ry // 3 else (2, 8)
                    elif dist <= 0.84:
                        if dy < -ry // 3:
                            col = 12
                        elif dy > ry // 2:
                            col = 9
                        else:
                            col = 10
                        canvas[yy][xx] = (2, col)

    for g_start, g_end, trunk_xs in forest_groves:
        # Clean dark undergrowth cushion at the base of the grove (y = 116..127)
        x0_px, x1_px = g_start * 8, g_end * 8
        for x in range(x0_px, x1_px):
            edge_dist = min(x - x0_px, x1_px - 1 - x)
            top_y = 118 if edge_dist >= 8 else 122
            for y in range(top_y, 128):
                canvas[y][x] = (2, 8) if y == top_y else (2, 9)

        # Tall Zelda II Forest Encounter tree trunks ($6C/$6D)
        for tx in trunk_xs:
            for yy in range(72, 128, 8):
                _blit_nes_tile(canvas, tx * 8, yy, t_6c, trunk_cmap)
                _blit_nes_tile(canvas, (tx + 1) * 8, yy, t_6d, trunk_cmap)

        # Clean sculpted leafy domes over the grove (kept >= y=49 so tops aren't clipped)
        mid_x = (x0_px + x1_px) // 2
        domes = (
            (x0_px + 28, 69, 28, 15),
            (x1_px - 28, 69, 28, 15),
            (mid_x, 65, 36, 16),
        )
        for cx, cy, rx, ry in domes:
            draw_canopy_pass(cx, cy, rx, ry, outline_only=True)
        for cx, cy, rx, ry in domes:
            draw_canopy_pass(cx, cy, rx, ry, outline_only=False)

    # 4. Sparse Zelda II Boulders ($BE..$C1) as clean clearing landmarks
    for tx in (23, 55):
        _blit_nes_tile(canvas, (tx * 8) % w, 112, ztile(0xBE), rock_cmap)
        _blit_nes_tile(canvas, ((tx + 1) * 8) % w, 112, ztile(0xC0), rock_cmap)
        _blit_nes_tile(canvas, (tx * 8) % w, 120, ztile(0xBF), rock_cmap)
        _blit_nes_tile(canvas, ((tx + 1) * 8) % w, 120, ztile(0xC1), rock_cmap)

    # 5. Clean Horizon & Calm Distant Meadow (y = 128..255)
    #    Soft horizontal green bands so the background sits cleanly behind the foreground.
    for y in range(128, 256):
        if y == 128:
            col = 8
        elif y == 129:
            col = 9
        elif y < 164:
            col = 10
        elif y < 208:
            col = 11
        else:
            col = 12
        for x in range(w):
            canvas[y][x] = (2, col)

    # Very sparse, subtle 2px grass-blade accents in the meadow for parallax motion cues
    for ty in range(17, 31, 2):
        for tx in range(0, w // 8, 5):
            px_x = (tx * 8 + (ty * 19) % 32) % w
            px_y = ty * 8 + 3
            if px_y + 1 < h:
                canvas[px_y][px_x] = (2, 12)
                canvas[px_y + 1][px_x] = (2, 9)
                if px_x + 2 < w:
                    canvas[px_y + 1][px_x + 2] = (2, 12)

    return canvas


def _compile_bg_into_tiles_and_mappings(
    z2: bytes,
    raw_tiles: bytearray,
    bm16: bytearray,
    bm128: bytearray,
) -> None:
    """Pack the 512x256 Zelda II BG into tiles 0x24A..0x2F9 and update BM16/BM128."""
    canvas = _build_z2_background_canvas(z2)

    # Deduplicate 8x8 tiles (checking normal and H/V flip variants to stay comfortably in 176 slots)
    # Index 0 is reserved for empty transparent tile 0x000
    tile_lookup: dict[tuple[bytes, int], tuple[int, int, int]] = {}  # (raw32, pal_line) -> (tid, hflip, vflip)
    zero_tile = bytes(32)
    next_tid = BG_TILE_POOL_START

    # Pre-seed empty tile
    for pl in (1, 2, 3):
        tile_lookup[(zero_tile, pl)] = (0, 0, 0)

    def get_or_alloc_tile(grid8: list[list[int]], pal_line: int) -> tuple[int, int, int]:
        nonlocal next_tid
        enc = _encode_8x8_tile(grid8)
        if (enc, pal_line) in tile_lookup:
            return tile_lookup[(enc, pal_line)]
        if next_tid >= BG_TILE_POOL_END:
            raise ValueError("BG tile pool 0x24A..0x2F9 exhausted")
        tid = next_tid
        next_tid += 1
        raw_tiles[tid * 32 : (tid + 1) * 32] = enc
        for hf in (0, 1):
            for vf in (0, 1):
                g = _tile_hflip(grid8) if hf else grid8
                g = _tile_vflip(g) if vf else g
                key = (_encode_8x8_tile(g), pal_line)
                tile_lookup.setdefault(key, (tid, hf, vf))
        return tid, 0, 0

    # Clear unused BG slots initially
    for tid in range(BG_TILE_POOL_START, BG_TILE_POOL_END):
        raw_tiles[tid * 32 : (tid + 1) * 32] = zero_tile

    # Rebuild 16x16 blocks inside BG chunks 0xF8..0xFF using BG-only blocks 377..440
    # plus free Block_Table slots 500..752 (leaving FG blocks 304..368 strictly empty).
    orig_len = len(bm16) // 8
    max_blocks = 0x2F1  # APM_EHZ animated blocks start at $2F1 (753)
    if orig_len < max_blocks:
        bm16.extend(bytes((max_blocks - orig_len) * 8))
    bg_block_pool = list(range(377, 441)) + list(range(orig_len, max_blocks))
    block_cache: dict[bytes, int] = {}
    block_idx = 0

    for chunk_row in range(2):
        for chunk_col in range(4):
            cid = 0xF8 + chunk_row * 4 + chunk_col
            cdata = bytearray(128)
            for by in range(8):
                for bx in range(8):
                    px_x = chunk_col * 128 + bx * 16
                    px_y = chunk_row * 128 + by * 16
                    twords: list[int] = []
                    for ty in range(2):
                        for tx in range(2):
                            sub = [
                                canvas[px_y + ty * 8 + py][px_x + tx * 8 : px_x + tx * 8 + 8]
                                for py in range(8)
                            ]
                            # Determine dominant palette line among non-zero pixels
                            pls = {pl for row in sub for pl, col in row if col != 0}
                            pl = min(pls) if pls else 1
                            grid8 = [[col for _, col in row] for row in sub]
                            tid, hf, vf = get_or_alloc_tile(grid8, pl)
                            twords.append((pl << 13) | (vf << 12) | (hf << 11) | (tid & 0x7FF))
                    bbytes = struct.pack(">4H", *twords)
                    if bbytes == bytes(8):
                        bid = 0
                    elif bbytes in block_cache:
                        bid = block_cache[bbytes]
                    else:
                        if block_idx >= len(bg_block_pool):
                            raise ValueError("BG block pool (377..440) exhausted")
                        bid = bg_block_pool[block_idx]
                        block_idx += 1
                        bm16[bid * 8 : (bid + 1) * 8] = bbytes
                        block_cache[bbytes] = bid
                    struct.pack_into(">H", cdata, (by * 8 + bx) * 2, bid)
            bm128[cid * 128 : (cid + 1) * 128] = cdata


def _build_grass_level_assets(
    z2: bytes,
    ehz_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    col_pri: bytes,
) -> tuple[bytes, bytes, bytes]:
    """Compile GrassEncounter.kos, GrassBlocks16.kos, and GrassChunks128.kos."""
    raw_tiles = bytearray(decompress_kosinski(ehz_kos_path.read_bytes()))
    bm16 = bytearray(decompress_kosinski(bm16_path.read_bytes()))
    bm128 = bytearray(decompress_kosinski(bm128_path.read_bytes()))

    # 1. Retexture 4x4 checkerboard tiles (slopes/loops) to Zelda II rocky earth,
    #    keeping cave background checker tiles separate so cave walls look dark & recessed.
    cave_wall_grids = [_build_z2_cave_wall_grid(z2, 0), _build_z2_cave_wall_grid(z2, 1)]
    cave_wall_tiles = [_encode_8x8_tile(g) for g in cave_wall_grids]
    cave_checker_even = {0x0FC, 0x158, 0x15B, 0x169, 0x170, 0x1BC, 0x1C0, 0x1C4, 0x1D8, 0x1DC}
    cave_checker_odd = {0x0F9, 0x0FE, 0x10D, 0x159, 0x1BE, 0x1C2}
    cave_checker_tids = cave_checker_even | cave_checker_odd

    earth_tiles = [_build_z2_earth_tile(z2, i) for i in range(4)]
    for t in range(min(520, len(raw_tiles) // 32)):
        if t in cave_checker_tids:
            continue
        td = bytes(raw_tiles[t * 32 : (t + 1) * 32])
        if _is_checker_tile(td):
            raw_tiles[t * 32 : (t + 1) * 32] = earth_tiles[t % len(earth_tiles)]

    # Retexture non-solid cave background & ceiling-overhang shadow tiles (blocks 101, 102, 110, 151, 155, 157, 161, 162, 189, 190, 206..210, 224, 226)
    for t in cave_checker_even:
        raw_tiles[t * 32 : (t + 1) * 32] = cave_wall_tiles[0]
    for t in cave_checker_odd:
        raw_tiles[t * 32 : (t + 1) * 32] = cave_wall_tiles[1]

    # Blend the shadow/grass-tip transitions directly above the grass floor into dark cave bricks
    c0, c1 = cave_wall_grids[0], cave_wall_grids[1]
    for tid in (0x171, 0x1BD, 0x1BF):
        orig_g = _decode_4bpp_tile(bytes(raw_tiles[tid * 32 : (tid + 1) * 32]))
        blended = [[c1[y][x] if orig_g[y][x] == 3 else orig_g[y][x] for x in range(8)] for y in range(8)]
        raw_tiles[tid * 32 : (tid + 1) * 32] = _encode_8x8_tile(blended)

    # 0x10C (block 110 ceiling overhang shadow): deep black cast shadow beneath solid ceiling
    t_10c = [
        [1] * 8 if y < 4 else ([1 if x % 2 == 0 else min(2, c0[y][x]) for x in range(8)] if y < 6 else [min(2, c0[y][x]) for x in range(8)])
        for y in range(8)
    ]
    raw_tiles[0x10C * 32 : 0x10D * 32] = _encode_8x8_tile(t_10c)

    # 0x168 (block 157 top-right ceiling shadow transition)
    orig_168 = _decode_4bpp_tile(bytes(raw_tiles[0x168 * 32 : 0x169 * 32]))
    t_168 = [
        [1 if (y < 4 and orig_168[y][x] == 1) else c0[y][x] for x in range(8)]
        for y in range(8)
    ]
    raw_tiles[0x168 * 32 : 0x169 * 32] = _encode_8x8_tile(t_168)

    # 0x1C5 (block 209 bottom-left cave floor shadow)
    c1 = cave_wall_grids[1]
    t_1C5 = [
        [1] * 8 if y >= 4 else ([min(2, c1[y][x]) for x in range(8)] if y >= 2 else c1[y])
        for y in range(8)
    ]
    raw_tiles[0x1C5 * 32 : 0x1C6 * 32] = _encode_8x8_tile(t_1C5)

    # 0x15A (block 151 grass-to-cave corner)
    orig_15a = _decode_4bpp_tile(bytes(raw_tiles[0x15A * 32 : 0x15B * 32]))
    t_15a = [
        [c0[y][x] if orig_15a[y][x] == 3 else orig_15a[y][x] for x in range(8)]
        for y in range(8)
    ]
    raw_tiles[0x15A * 32 : 0x15B * 32] = _encode_8x8_tile(t_15a)

    # 2. Remove all palm trees (304..368) and Sonic lollipop bushes (173, 175, 184, 192)
    for bid in TREE_AND_BUSH_CLEAR_BLOCKS:
        bm16[bid * 8 : (bid + 1) * 8] = bytes(8)

    # Restore clean grass-top slope tiles where trees/bushes used to stand (matching block 30)
    clean_grass_slope = bm16[30 * 8 : 31 * 8]
    for bid in GRASS_BASE_REPLACE_BLOCKS:
        bm16[bid * 8 : (bid + 1) * 8] = clean_grass_slope

    # Replace static flower-topped flat grass blocks (93, 94) with clean flat grass (block 5)
    clean_flat_grass = bm16[5 * 8 : 6 * 8]
    for bid in FLOWER_GRASS_REPLACE_BLOCKS:
        bm16[bid * 8 : (bid + 1) * 8] = clean_flat_grass

    # Replace palm-trunk stump tiles (0x68/0x69 used in blocks 2, 152, 186) with clean flat grass (0x02/0x03)
    raw_tiles[0x68 * 32 : 0x69 * 32] = raw_tiles[0x02 * 32 : 0x03 * 32]
    raw_tiles[0x69 * 32 : 0x6A * 32] = raw_tiles[0x03 * 32 : 0x04 * 32]

    # 3. Build 4 Zelda II cobblestone/earth 16x16 blocks in freed tree slots (0x1F8..0x207)
    #    Only replace SOLID dirt blocks (col_pri[bid] != 0) so non-solid cave walls (110, 157, 189, 190, 209, 210)
    #    keep their recessed dark cave art, and preserve each tile's 0x8000 high-priority bit so retracting
    #    spikes stay hidden behind the underground blocks (e.g. block 269).
    def is_pure_dirt_tile(tid: int) -> bool:
        if 0x24A <= tid <= 0x2F9:
            return False
        td = raw_tiles[tid * 32 : (tid + 1) * 32]
        vals = {b >> 4 for b in td} | {b & 0xF for b in td}
        return vals <= {1, 2, 3, 4, 5, 6, 7} and 0 not in vals

    solid_dirt_blocks = []
    for bid in range(FG_DIRT_BLOCK_LIMIT):
        if bid < len(col_pri) and col_pri[bid] == 0:
            continue
        bdata = bm16[bid * 8 : (bid + 1) * 8]
        tids = [struct.unpack_from(">H", bdata, t * 2)[0] & 0x7FF for t in range(4)]
        if all(is_pure_dirt_tile(t) for t in tids):
            solid_dirt_blocks.append(bid)

    for idx in range(4):
        base_tid = FG_EARTH_TILE_START + idx * 4
        for sub in range(4):
            raw_tiles[(base_tid + sub) * 32 : (base_tid + sub + 1) * 32] = earth_tiles[sub]
    earth_block_defs = [
        (
            (2 << 13) | (FG_EARTH_TILE_START + idx * 4 + 0),
            (2 << 13) | (FG_EARTH_TILE_START + idx * 4 + 2),
            (2 << 13) | (FG_EARTH_TILE_START + idx * 4 + 1),
            (2 << 13) | (FG_EARTH_TILE_START + idx * 4 + 3),
        )
        for idx in range(4)
    ]
    for bid in solid_dirt_blocks:
        orig_words = struct.unpack_from(">4H", bm16, bid * 8)
        new_words = [
            (orig_w & 0x8000) | base_w
            for orig_w, base_w in zip(orig_words, earth_block_defs[bid % len(earth_block_defs)])
        ]
        bm16[bid * 8 : (bid + 1) * 8] = struct.pack(">4H", *new_words)

    # 3b. Retexture Sonic 2 EHZ FG grass and green hills into a 1.33x-scaled
    #     16x16 Zelda II Grass Encounter ground (Bank 9 $A0..$A3), keeping Sonic's
    #     exact ground contours and preserving non-green / cave / earth tiles.
    scaled16 = _scaled_z2_16x16(z2)
    z2_foliage = [
        [[scaled16[sy * 8 + y][sx * 8 + x] for x in range(8)] for y in range(8)]
        for sy in range(2)
        for sx in range(2)
    ]
    skip_retexture = (
        cave_checker_tids
        | set(range(FG_EARTH_TILE_START, FG_EARTH_TILE_START + 16))
        | {0x10C, 0x15A, 0x168, 0x171, 0x1BD, 0x1BF, 0x1C5}
    )

    orig_tiles = bytes(raw_tiles)
    protected_tids = set(skip_retexture)
    green_slots: list[tuple[int, int, int]] = []

    for bid in range(len(bm16) // 8):
        if bid in TREE_AND_BUSH_CLEAR_BLOCKS or (377 <= bid <= 440):
            continue
        for slot, w in enumerate(struct.unpack_from(">4H", bm16, bid * 8)):
            tid = w & 0x7FF
            if tid == 0 or (BG_TILE_POOL_START <= tid < BG_TILE_POOL_END):
                continue
            td = orig_tiles[tid * 32 : (tid + 1) * 32]
            if bid < FG_DIRT_BLOCK_LIMIT and tid not in skip_retexture and any((b >> 4) >= 8 or (b & 0xF) >= 8 for b in td):
                green_slots.append((bid, slot, w))
            else:
                protected_tids.add(tid)

    fg_tile_pool = [
        t
        for t in range(1, min(520, len(raw_tiles) // 32))
        if t not in protected_tids and not (BG_TILE_POOL_START <= t < BG_TILE_POOL_END)
    ]
    fg_pool_idx = 0
    fg_tile_cache: dict[bytes, int] = {}
    grass_fg_map = {0: 10, 1: 9, 2: 11, 3: 12}

    for bid, slot, w in green_slots:
        tid = w & 0x7FF
        hf, vf = (w >> 11) & 1, (w >> 12) & 1
        pal_bits = w & 0x6000
        pri_bit = w & 0x8000
        sx, sy = slot % 2, slot // 2

        grid = _decode_4bpp_tile(orig_tiles[tid * 32 : (tid + 1) * 32])
        if hf:
            grid = _tile_hflip(grid)
        if vf:
            grid = _tile_vflip(grid)

        src = z2_foliage[sy * 2 + sx]
        new_grid = [row[:] for row in grid]
        for y in range(8):
            for x in range(8):
                if grid[y][x] < 8:
                    continue
                if y == 0 or grid[y - 1][x] < 8:
                    new_grid[y][x] = 14 if src[y][x] >= 2 else 13
                else:
                    new_grid[y][x] = grass_fg_map[src[y][x]]

        enc = _encode_8x8_tile(new_grid)
        if enc in fg_tile_cache:
            new_tid = fg_tile_cache[enc]
        else:
            if fg_pool_idx >= len(fg_tile_pool):
                raise ValueError("FG grass tile pool exhausted")
            new_tid = fg_tile_pool[fg_pool_idx]
            fg_pool_idx += 1
            raw_tiles[new_tid * 32 : (new_tid + 1) * 32] = enc
            fg_tile_cache[enc] = new_tid

        # Store unflipped (hf=0, vf=0) so the 2x2 Zelda II grass pattern tiles seamlessly
        struct.pack_into(">H", bm16, bid * 8 + slot * 2, pri_bit | pal_bits | (new_tid & 0x7FF))

    # Ensure grass-top slope blocks >= FG_DIRT_BLOCK_LIMIT (e.g. block 369) match block 30's updated tiles
    clean_grass_slope = bm16[30 * 8 : 31 * 8]
    for bid in GRASS_BASE_REPLACE_BLOCKS:
        bm16[bid * 8 : (bid + 1) * 8] = clean_grass_slope

    # 4. Compile Zelda II sky, clouds, bushes, hills, and tall-grass meadow into BG
    _compile_bg_into_tiles_and_mappings(z2, raw_tiles, bm16, bm128)

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
    )


def _build_swaying_grass_and_pulse(z2: bytes) -> tuple[list[bytes], bytes]:
    """Clear EHZ animated flowers completely and provide static recessed cave wall tiles."""
    sway_frames = [bytes(128) for _ in range(4)]

    # Static recessed Zelda II cave bricks matching block 210 / ArtTile_ArtKos_Checkers (no pulsing/flicker)
    static_cave = _build_z2_cave_wall_tile(z2, 0) + _build_z2_cave_wall_tile(z2, 1)
    return sway_frames, static_cave * 4


def _build_grass_spikes(spikes_nem_path: Path) -> bytes:
    """Add a 2px dark-iron mounting bar to the base of ArtNem_Spikes for ceiling/ground anchoring."""
    raw = bytearray(decompress_nemesis(spikes_nem_path.read_bytes()))
    # Tile 3 (left base of 2x4 pair) and Tile 7 (right base of 2x4 pair)
    base_left = [
        [1, 8, 7, 6, 6, 7, 8, 8],
        [1, 9, 10, 8, 8, 10, 9, 10],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]
    base_right = [
        [8, 8, 7, 6, 6, 7, 8, 1],
        [10, 9, 10, 8, 8, 10, 9, 1],
        [1, 1, 1, 1, 1, 1, 1, 1],
    ]
    for tid, patch in ((3, base_left), (7, base_right)):
        grid = _decode_4bpp_tile(bytes(raw[tid * 32 : (tid + 1) * 32]))
        grid[5] = patch[0]
        grid[6] = patch[1]
        grid[7] = patch[2]
        raw[tid * 32 : (tid + 1) * 32] = _encode_8x8_tile(grid)
    return compress_nemesis(bytes(raw))


def _ground_moblin_objects(
    obj_path: Path,
    lay_path: Path,
    bm128_bytes: bytes,
    col_pri: bytes,
    col_v: bytes,
) -> bytes:
    """Lower all Obj9D (Moblin) placements down onto the solid ground directly below them."""
    data = bytearray(obj_path.read_bytes())
    lay = decompress_kosinski(lay_path.read_bytes())
    bm128 = decompress_kosinski(bm128_bytes)

    def find_ground_y(x: int, start_y: int) -> int | None:
        cx = x // 128
        bx = (x // 16) % 8
        px = x % 16
        for cy in range(start_y // 128, 16):
            cid = lay[cy * 256 + cx]
            if cid == 0:
                continue
            cdata = bm128[cid * 128 : (cid + 1) * 128]
            y_start = (start_y // 16) % 8 if cy == start_y // 128 else 0
            for by in range(y_start, 8):
                bw = struct.unpack_from(">H", cdata, (by * 8 + bx) * 2)[0]
                if ((bw >> 12) & 0x3) == 0:
                    continue
                bid = bw & 0x3FF
                bh = (bw >> 10) & 1
                cidx = col_pri[bid] if bid < len(col_pri) else 0
                if cidx == 0:
                    continue
                h = col_v[cidx * 16 + (15 - px if bh else px)]
                if h >= 0x80:
                    h = 256 - h
                if h > 0:
                    return cy * 128 + by * 16 + (16 - h)
        return None

    for off in range(0, len(data) - 6, 6):
        x, y_raw, oid, _ = struct.unpack_from(">HHBB", data, off)
        if x == 0xFFFF:
            break
        if oid == 0x9D:
            yy = y_raw & 0xFFF
            gy = find_ground_y(x, yy)
            if gy is not None:
                # Moblin sprite bottom is at y + 16; plant feet cleanly on ground_y
                new_y = max(0, min(0xFFF, gy - 16))
                struct.pack_into(">H", data, off + 2, (y_raw & 0xF000) | new_y)

    return bytes(data)


def _build_ache_badnik(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build Ache (Zelda II Bat) + Fireball for Obj4B (Buzzer replacement)."""
    w_up_nes = [r + r[::-1] for r in _z2_pair(z2, 2, 0x4E)]
    w_dn_nes = [r + r[::-1] for r in _z2_pair(z2, 2, 0x50)]
    w_mid_nes = w_up_nes[:8] + w_dn_nes[8:]

    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    f0 = _pad_canvas(_outline_and_map(_resize_grid(w_up_nes, 24, 16), cmap, shade_map=shade), 24, 16)
    f1 = _pad_canvas(_outline_and_map(_resize_grid(w_mid_nes, 24, 16), cmap, shade_map=shade), 24, 16)
    f2 = _pad_canvas(_outline_and_map(_resize_grid(w_dn_nes, 24, 16), cmap, shade_map=shade), 24, 16)

    fb0_nes = [
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 1, 1, 1, 0, 0, 0],
        [0, 1, 2, 3, 2, 1, 0, 0],
        [1, 2, 3, 3, 3, 2, 1, 0],
        [1, 2, 3, 3, 3, 2, 1, 0],
        [0, 1, 2, 3, 2, 1, 0, 0],
        [0, 0, 1, 1, 1, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    fb1_nes = [row[:] for row in fb0_nes]
    fb1_nes[4] = [0, 1, 3, 3, 2, 1, 0, 0]
    fb1_nes[7] = [0, 1, 3, 2, 2, 1, 0, 0]
    fb0 = _outline_and_map(fb0_nes, cmap)
    fb1 = _outline_and_map(fb1_nes, cmap)

    tiles = (
        _grid_to_col_tiles(f0)
        + _grid_to_col_tiles(f1)
        + _grid_to_col_tiles(f2)
        + _grid_to_col_tiles(fb0)
        + _grid_to_col_tiles(fb1)
    )
    asm = """Map_obj4B:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj4B_000E
\tmappingsTableEntry.w\tMap_obj4B_0020
\tmappingsTableEntry.w\tMap_obj4B_003A
\tmappingsTableEntry.w\tMap_obj4B_0054
\tmappingsTableEntry.w\tMap_obj4B_005E
\tmappingsTableEntry.w\tMap_obj4B_0068
\tmappingsTableEntry.w\tMap_obj4B_0072

Map_obj4B_000E:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 0, 0, 0, 0, 0
Map_obj4B_000E_End

Map_obj4B_0020:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 6, 0, 0, 0, 0
Map_obj4B_0020_End

Map_obj4B_003A:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, $C, 0, 0, 0, 0
Map_obj4B_003A_End

Map_obj4B_0054:\tspriteHeader
\tspritePiece\t-4, -8, 1, 2, $12, 0, 0, 0, 0
Map_obj4B_0054_End

Map_obj4B_005E:\tspriteHeader
\tspritePiece\t-4, -8, 1, 2, $14, 0, 0, 0, 0
Map_obj4B_005E_End

Map_obj4B_0068:\tspriteHeader
\tspritePiece\t-4, -8, 1, 2, $12, 0, 0, 0, 0
Map_obj4B_0068_End

Map_obj4B_0072:\tspriteHeader
\tspritePiece\t-4, -8, 1, 2, $14, 0, 0, 0, 0
Map_obj4B_0072_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def _build_bot_badnik(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build Bouncing Blue Bot slime for Obj5C (Masher replacement)."""
    slime_16 = [
        [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0],
        [0, 0, 0, 1, 1, 2, 2, 2, 2, 2, 1, 1, 1, 0, 0, 0],
        [0, 0, 1, 2, 2, 2, 2, 1, 1, 2, 2, 2, 1, 1, 0, 0],
        [0, 1, 2, 2, 1, 3, 3, 1, 1, 3, 3, 1, 2, 1, 1, 0],
        [0, 1, 2, 1, 3, 3, 3, 1, 1, 3, 3, 3, 1, 1, 1, 0],
        [1, 2, 2, 1, 3, 0, 3, 1, 1, 3, 0, 3, 1, 1, 1, 1],
        [1, 2, 1, 1, 3, 3, 3, 1, 1, 3, 3, 3, 1, 1, 1, 1],
        [1, 2, 1, 1, 1, 3, 1, 1, 1, 1, 3, 1, 1, 1, 1, 1],
        [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
        [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1],
        [0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0],
        [0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0],
    ]
    cmap = {1: P_BLUE_MID, 2: P_BLUE_BRIGHT, 3: P_WHITE}
    shade = {1: P_BLUE_DARK, 2: P_BLUE_MID}

    def render_bot(w: int, h: int, pad_w: int, pad_h: int) -> list[list[int]]:
        scaled = _resize_grid(slime_16, w, h)
        mapped = _outline_and_map(scaled, cmap, shade_map=shade)
        return _pad_canvas(mapped, pad_w, pad_h, anchor="bottom")

    squished = render_bot(22, 16, 24, 24)
    stretched = render_bot(18, 26, 24, 32)
    tiles = _grid_to_col_tiles(squished) + _grid_to_col_tiles(stretched)
    asm = """Map_obj5C:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj5C_0004
\tmappingsTableEntry.w\tMap_obj5C_001E

Map_obj5C_0004:\tspriteHeader
\tspritePiece\t-$C, -$C, 3, 3, 0, 0, 0, 0, 0
Map_obj5C_0004_End

Map_obj5C_001E:\tspriteHeader
\tspritePiece\t-$C, -$10, 3, 4, 9, 0, 0, 0, 0
Map_obj5C_001E_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, squished


def _build_moblin_badnik(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build Zelda II Moblin + Spear for Obj9D (Coconuts replacement)."""
    def moblin(tl: int, tr: int, bl: int, br: int) -> list[list[int]]:
        t = [a + b for a, b in zip(_z2_pair(z2, 3, tl), _z2_pair(z2, 3, tr))]
        b = [a + b for a, b in zip(_z2_pair(z2, 3, bl), _z2_pair(z2, 3, br))]
        return t + b

    m_idle = moblin(0x0E, 0x10, 0x12, 0x14)
    m_throw = moblin(0x1A, 0x1C, 0x1E, 0x20)

    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    # Keep literal 16x32 NES proportions (1px L/R pad -> 18x32 with outline) so Moblins
    # match Zelda II's tall ~1:1.8 aspect ratio instead of looking squished.
    def prep_moblin(grid: list[list[int]]) -> list[list[int]]:
        padded_nes = [[0] + row + [0] for row in grid]
        return _pad_canvas(_outline_and_map(padded_nes, cmap, shade_map=shade), 24, 32, anchor="bottom")

    f0 = prep_moblin(m_idle)
    f1 = prep_moblin(m_throw)

    spear_nes = [a + b for a, b in zip(_z2_tile(z2, 3, 0x25), _z2_tile(z2, 3, 0x27))]
    proj = _outline_and_map(spear_nes, cmap, shade_map=shade)

    tiles = (
        _grid_to_col_tiles(f0)
        + _grid_to_col_tiles(f1)
        + _grid_to_col_tiles(proj)
    )
    asm = """Map_obj9D:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj9D_0008
\tmappingsTableEntry.w\tMap_obj9D_002A
\tmappingsTableEntry.w\tMap_obj9D_004C
\tmappingsTableEntry.w\tMap_obj9D_006E

Map_obj9D_0008:\tspriteHeader
\tspritePiece\t-$C, -$10, 3, 4, 0, 0, 0, 0, 0
Map_obj9D_0008_End

Map_obj9D_002A:\tspriteHeader
\tspritePiece\t-$C, -$10, 3, 4, $C, 0, 0, 0, 0
Map_obj9D_002A_End

Map_obj9D_004C:\tspriteHeader
\tspritePiece\t-$C, -$10, 3, 4, 0, 0, 0, 0, 0
Map_obj9D_004C_End

Map_obj9D_006E:\tspriteHeader
\tspritePiece\t-8, -4, 2, 1, $18, 0, 0, 0, 0
Map_obj9D_006E_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def _build_barba_life_icon(z2: bytes) -> tuple[bytes, list[list[int]]]:
    """Build 12-tile HUD Life Counter icon: 16x16 Barba bust + 'BARBA' nameplate."""
    head_l = [
        "".join("".join(map(str, _z2_pair(z2, 25, t)[y])) for t in (0x14, 0x16, 0x18, 0x1A))
        for y in range(16)
    ]
    head_r = [[int(ch) for ch in row[::-1]] for row in head_l]
    head_16 = _resize_grid(head_r, 15, 11)
    card_nes = [[0] * 16 for _ in range(16)]
    for y in range(11):
        for x in range(15):
            if head_16[y][x]:
                card_nes[y + 2][x + 1] = head_16[y][x]
    for y in range(12, 16):
        for x in range(3, 10):
            card_nes[y][x] = 2 if (y % 2 == 0) else 3
        card_nes[y][2] = 1
        card_nes[y][10] = 1
    portrait = _outline_and_map(card_nes, {1: P_RED, 2: P_GOLD, 3: P_WHITE})
    for y in range(16):
        for x in range(16):
            if portrait[y][x] == P_TRANS:
                portrait[y][x] = 7 if (x in (0, 15) or y in (0, 15)) else P_BLACK
    portrait_tiles = _grid_to_col_tiles(portrait)

    font5x7 = {
        "B": ("11110", "10001", "10001", "11110", "10001", "10001", "11110"),
        "A": ("01110", "10001", "10001", "11111", "10001", "10001", "10001"),
        "R": ("11110", "10001", "10001", "11110", "10100", "10010", "10001"),
    }
    text_canvas = [[P_TRANS] * 32 for _ in range(16)]
    for idx, ch in enumerate("BARBA"):
        ox = 1 + idx * 6
        for y, row in enumerate(font5x7[ch]):
            for x, bit in enumerate(row):
                if bit == "1":
                    text_canvas[y + 2][ox + x + 1] = P_BLACK
    for idx, ch in enumerate("BARBA"):
        ox = 1 + idx * 6
        for y, row in enumerate(font5x7[ch]):
            for x, bit in enumerate(row):
                if bit == "1":
                    text_canvas[y + 1][ox + x] = P_WHITE if y == 0 else (12 if y < 4 else 13)

    text_tiles = _grid_to_col_tiles(text_canvas)
    return compress_nemesis(b"".join(portrait_tiles + text_tiles)), portrait


def _write_grass_preview(
    out_path: Path,
    pal_bytes: bytes,
    ache_grid: list[list[int]],
    bot_grid: list[list[int]],
    moblin_grid: list[list[int]],
    life_grid: list[list[int]],
) -> None:
    """Write a quick visual preview of Grass Encounter palette + enemies + life icon."""
    w, h = 160, 56
    img = [[(16, 18, 24, 255) for _ in range(w)] for _ in range(h)]
    words = struct.unpack(">48H", pal_bytes)
    for idx, pw in enumerate(words):
        r = ((pw & 0xE) >> 1) * 36
        g = (((pw >> 4) & 0xE) >> 1) * 36
        b = (((pw >> 8) & 0xE) >> 1) * 36
        line, col = divmod(idx, 16)
        for dy in range(4):
            for dx in range(8):
                img[2 + line * 5 + dy][4 + col * 9 + dx] = (r, g, b, 255)

    for ox, grid in ((8, ache_grid), (44, bot_grid), (80, moblin_grid), (118, life_grid)):
        oy = 20
        for y, row in enumerate(grid):
            for x, val in enumerate(row):
                if val != P_TRANS and oy + y < h and ox + x < w:
                    img[oy + y][ox + x] = GENESIS_PAL0_RGB[val]

    scale = 3
    raw = bytearray()
    for y in range(h):
        row = bytearray([0])
        for rgba in img[y]:
            row.extend(rgba * scale)
        for _ in range(scale):
            raw.extend(row)

    def chunk(tag: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + tag + d + struct.pack(">I", zlib.crc32(tag + d) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w * scale, h * scale, 8, 6, 0, 0, 0)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    )


def compile_grass_encounter(z2_path: Path, s2_dir: Path, preview_path: Path) -> None:
    """Compile all Grass Encounter assets into s2disasm/barba/ and badnik mappings."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_bytes, water_bytes = _build_palettes()
    (out_dir / "Pal_Grass.bin").write_bytes(pal_bytes)
    (out_dir / "Pal_GrassWater.bin").write_bytes(water_bytes)

    col_pri = decompress_kosinski(
        (s2_dir / "collision" / "EHZ and HTZ primary 16x16 collision index.kos").read_bytes()
    )
    grass_kos, bm16_kos, bm128_kos = _build_grass_level_assets(
        z2,
        s2_dir / "art" / "kosinski" / "EHZ_HTZ.kos",
        s2_dir / "mappings" / "16x16" / "EHZ.kos",
        s2_dir / "mappings" / "128x128" / "EHZ_HTZ.kos",
        col_pri,
    )
    (out_dir / "GrassEncounter.kos").write_bytes(grass_kos)
    (out_dir / "GrassBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "GrassChunks128.kos").write_bytes(bm128_kos)

    col_v = (s2_dir / "collision" / "Collision array - Vertical.bin").read_bytes()
    for act in (1, 2):
        grounded = _ground_moblin_objects(
            s2_dir / "level" / "objects" / f"EHZ_{act}.bin",
            s2_dir / "level" / "layout" / f"EHZ_{act}.kos",
            bm128_kos,
            col_pri,
            col_v,
        )
        (out_dir / f"Objects_Grass_{act}.bin").write_bytes(grounded)

    flowers, pulse = _build_swaying_grass_and_pulse(z2)
    for i, fdata in enumerate(flowers, start=1):
        (out_dir / f"GrassFlowers{i}.bin").write_bytes(fdata)
    (out_dir / "GrassPulseBall.bin").write_bytes(pulse)

    ache_nem, ache_map, ache_grid = _build_ache_badnik(z2)
    bot_nem, bot_map, bot_grid = _build_bot_badnik(z2)
    moblin_nem, moblin_map, moblin_grid = _build_moblin_badnik(z2)
    life_nem, life_grid = _build_barba_life_icon(z2)

    (out_dir / "ArtNem_Ache.nem").write_bytes(ache_nem)
    (out_dir / "ArtNem_Bot.nem").write_bytes(bot_nem)
    (out_dir / "ArtNem_Moblin.nem").write_bytes(moblin_nem)
    (out_dir / "ArtNem_BarbaLife.nem").write_bytes(life_nem)
    (out_dir / "ArtNem_GrassSpikes.nem").write_bytes(
        _build_grass_spikes(s2_dir / "art" / "nemesis" / "Spikes.nem")
    )

    (out_dir / "Map_Ache.asm").write_text(ache_map, encoding="ascii")
    (out_dir / "Map_Bot.asm").write_text(bot_map, encoding="ascii")
    (out_dir / "Map_Moblin.asm").write_text(moblin_map, encoding="ascii")

    _write_grass_preview(preview_path, pal_bytes, ache_grid, bot_grid, moblin_grid, life_grid)
