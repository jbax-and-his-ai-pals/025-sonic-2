"""Compile Zone 2: PARAPA PALACE (CPZ replacement) from literal Zelda II assets in roms/z2.nes."""
from __future__ import annotations

import struct
from pathlib import Path

from barba_art import (
    P_AMBER,
    P_BLACK,
    P_DARK_RED,
    P_GOLD,
    P_RED,
    P_TRANS,
    P_WHITE,
    load_z2_rom,
)
from sonic_codecs import compress_kosinski, compress_nemesis, decompress_kosinski
from z2_common import (
    blit_nes_tile,
    encode_8x8_tile,
    grid_to_col_tiles,
    is_opaque_tile,
    map_nes_tile_4bpp,
    outline_and_map,
    pack_bg_canvas_to_chunks,
    pad_canvas,
    resize_nearest,
    write_zone_preview,
    z2_pair,
    z2_sprite_2x1,
    z2_tile,
)

# Classic Zelda II Parapa Palace black dungeon void behind crisp white/gray stone
PARAPA_SKY_BGR = 0x0000

# CPZ BG layout uses 6-column x 5-row repeating chunks (rows 5 & 6 repeat 0xE0..0xE5)
PARAPA_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xA0, (0, 1): 0xA1, (0, 2): 0xA2, (0, 4): 0xA4, (0, 5): 0xA5,
    (1, 0): 0xB0, (1, 1): 0xB1, (1, 2): 0xB2, (1, 3): 0xB3, (1, 4): 0xB4, (1, 5): 0xB5,
    (2, 0): 0xC0, (2, 1): 0xC1, (2, 2): 0xC2, (2, 3): 0xC3, (2, 4): 0xC4, (2, 5): 0xC5,
    (3, 0): 0xD0, (3, 1): 0xD1, (3, 2): 0xD2, (3, 3): 0xD3, (3, 4): 0xD4, (3, 5): 0xD5,
    (4, 0): 0xE0, (4, 1): 0xE1, (4, 2): 0xE2, (4, 3): 0xE3, (4, 4): 0xE4, (4, 5): 0xE5,
}


def _build_palettes() -> tuple[bytes, bytes, bytes, bytes, bytes]:
    """Build Parapa Palace main palette (96B), underwater (128B), and 3 torch/stone cycles."""
    # Line 1: HUD whites/greys + warm torch gold/bronze accents + recessed stone greys
    pal1 = [
        PARAPA_SKY_BGR, 0x0000, 0x0026, 0x006A, 0x00AE, 0x0444, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0000, 0x00EE, 0x0088, 0x0AAA, 0x0000,
    ]
    # Line 2: BG Parapa Palace white/gray stone (2..7) + warm torch gold trim (8..15)
    pal2 = [
        PARAPA_SKY_BGR, 0x0000, 0x0222, 0x0444, 0x0666, 0x0888, 0x0AAA, 0x0CCC,
        0x004A, 0x006C, 0x008E, 0x00AE, 0x02CE, 0x0444, 0x0222, 0x02AE,
    ]
    # Line 3: FG Parapa Palace white/gray masonry (2..6) + charcoal recess (7..9) + gold cornice (10..11)
    pal3 = [
        PARAPA_SKY_BGR, 0x0000, 0x0222, 0x0444, 0x0666, 0x0AAA, 0x0EEE, 0x0666,
        0x0444, 0x0222, 0x00AE, 0x006A, 0x00CE, 0x00AE, 0x008C, 0x0CCC,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # Underwater (64 words = lines 0..3): cool stone-gray moat tint instead of heavy blue/indigo
    u0 = [
        0x0220, 0x0000, 0x0442, 0x0664, 0x0886, 0x0AA8, 0x0CCA, 0x0888,
        0x0666, 0x0444, 0x0886, 0x0444, 0x0246, 0x0224, 0x0466, 0x0444,
    ]
    u1 = [
        0x0220, 0x0000, 0x0222, 0x0444, 0x0666, 0x0444, 0x0CEE, 0x08AA,
        0x0688, 0x0444, 0x0666, 0x0222, 0x04CC, 0x0266, 0x0AAA, 0x0222,
    ]
    u2 = [
        0x0220, 0x0000, 0x0222, 0x0442, 0x0664, 0x0886, 0x0AA8, 0x0CCA,
        0x0468, 0x048A, 0x06AC, 0x06CE, 0x08EE, 0x0442, 0x0222, 0x048A,
    ]
    u3 = [
        0x0220, 0x0000, 0x0222, 0x0442, 0x0664, 0x0886, 0x0CCA, 0x0664,
        0x0442, 0x0222, 0x048A, 0x0268, 0x06CE, 0x04AC, 0x028A, 0x0AAA,
    ]
    pal_under = struct.pack(">64H", *(u0 + u1 + u2 + u3))

    # Cycle 1: 9 triplets (27 words) -> subtle torchlight/crystal pulse on Line 3 indices 12..14
    cyc1_triplets = [
        (0x00AE, 0x008C, 0x006A),
        (0x00CE, 0x00AE, 0x008C),
        (0x02CE, 0x00CE, 0x00AE),
        (0x04EE, 0x02CE, 0x00CE),
        (0x02CE, 0x00CE, 0x00AE),
        (0x00CE, 0x00AE, 0x008C),
        (0x00AE, 0x008C, 0x006A),
        (0x008C, 0x006A, 0x0048),
        (0x00AE, 0x008C, 0x006A),
    ]
    cyc1 = struct.pack(">27H", *[w for tri in cyc1_triplets for w in tri])
    # Cycle 2: 21 words -> Line 3 index 15 cool marble/stone-white shimmer
    cyc2_vals = [
        0x0CCC, 0x0AAA, 0x0888, 0x0666, 0x0888, 0x0AAA, 0x0CCC,
        0x0EEE, 0x0CCC, 0x0AAA, 0x0888, 0x0666, 0x0888, 0x0AAA,
        0x0CCC, 0x0CCC, 0x0AAA, 0x0888, 0x0AAA, 0x0CCC, 0x0EEE,
    ]
    cyc2 = struct.pack(">21H", *cyc2_vals)
    # Cycle 3: 16 words -> Line 2 index 15 flickering palace torchlight
    cyc3_vals = [
        0x006A, 0x008C, 0x00AE, 0x00CE, 0x02EE, 0x00CE, 0x00AE, 0x008C,
        0x006A, 0x008C, 0x00AE, 0x00CE, 0x00AE, 0x008C, 0x006A, 0x0048,
    ]
    cyc3 = struct.pack(">16H", *cyc3_vals)
    return pal_main, pal_under, cyc1, cyc2, cyc3


def _build_parapa_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 768x640 Parapa Palace BG panorama from literal Zelda II Bank 7 & Bank 19 tiles."""
    w, h = 768, 640
    canvas: list[list[tuple[int, int]]] = [[(2, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b19(tid: int) -> list[list[int]]:
        return z2_tile(z2, 19, tid)

    stone_wall = {0: (2, 2), 1: (2, 1), 2: (2, 4), 3: (2, 6)}
    dark_wall = {0: (2, 2), 1: (2, 1), 2: (2, 3), 3: (2, 5)}
    pillar_cm = {0: (2, 2), 1: (2, 1), 2: (2, 5), 3: (2, 7)}
    gold_trim = {0: (2, 2), 1: (2, 1), 2: (2, 10), 3: (2, 12)}
    torch_win = {0: (2, 1), 1: (2, 1), 2: (2, 10), 3: (2, 12)}
    statue_cm = {0: (2, 2), 1: (2, 1), 2: (2, 5), 3: (2, 7)}
    sky_battlement = {0: (2, 0), 1: (2, 1), 2: (2, 4), 3: (2, 6)}

    # Row 0 (y = 0..127): Palace roof silhouette & battlements (cols 0..2 left keep, col 3 open sky, cols 4..5 right tower)
    # Remember chunk (0, 3) is 0x00 in CPZ layout so x = 384..511 MUST remain empty sky for y < 128!
    t_b42, t_b43 = b7(0x42), b7(0x43)
    t_b54, t_b55 = b7(0x54), b7(0x55)
    t_b68, t_b69 = b7(0x68), b7(0x69)
    t_b45 = b7(0x45)
    t_b75 = b7(0x75)
    t_b6b, t_b6c, t_b6d = b7(0x6B), b7(0x6C), b7(0x6D)

    def fill_brick_rect(x0: int, y0: int, cols: int, rows: int, tile_a: list[list[int]], tile_b: list[list[int]], cm: dict[int, tuple[int, int]]) -> None:
        for ry in range(rows):
            src = tile_a if ry % 2 == 0 else tile_b
            for rx in range(cols):
                blit_nes_tile(canvas, x0 + rx * 8, y0 + ry * 8, src, cm, wrap_x=False)

    # Left keep parapet (x = 0..383, y = 40..127)
    fill_brick_rect(0, 48, 48, 10, t_b42, t_b43, dark_wall)
    for tx in range(0, 48, 2):
        # Crenellated Zelda II battlements
        blit_nes_tile(canvas, tx * 8, 40, t_b54, sky_battlement, wrap_x=False)
        blit_nes_tile(canvas, tx * 8, 48, t_b75, gold_trim, wrap_x=False)
    # Central high spire on left keep (x = 96..256, y = 16..48)
    fill_brick_rect(112, 24, 16, 4, t_b54, t_b42, stone_wall)
    for tx in range(14, 30, 2):
        blit_nes_tile(canvas, tx * 8, 16, t_b55, sky_battlement, wrap_x=False)
    # High stained-glass windows inside left keep
    for wx in (40, 160, 296):
        blit_nes_tile(canvas, wx, 72, t_b6c, torch_win, wrap_x=False)
        blit_nes_tile(canvas, wx + 8, 72, t_b6d, torch_win, wrap_x=False)
        blit_nes_tile(canvas, wx, 80, t_b6b, torch_win, wrap_x=False)
        blit_nes_tile(canvas, wx + 8, 80, t_b6b, torch_win, hflip=True, wrap_x=False)

    # Right tower (x = 512..767, y = 32..127)
    fill_brick_rect(512, 40, 32, 11, t_b42, t_b43, dark_wall)
    for tx in range(64, 96, 2):
        blit_nes_tile(canvas, tx * 8, 32, t_b54, sky_battlement, wrap_x=False)
        blit_nes_tile(canvas, tx * 8, 40, t_b75, gold_trim, wrap_x=False)
    for wx in (560, 688):
        blit_nes_tile(canvas, wx, 64, t_b6c, torch_win, wrap_x=False)
        blit_nes_tile(canvas, wx + 8, 64, t_b6d, torch_win, wrap_x=False)
        blit_nes_tile(canvas, wx, 72, t_b6b, torch_win, wrap_x=False)
        blit_nes_tile(canvas, wx + 8, 72, t_b6b, torch_win, hflip=True, wrap_x=False)

    # Rows 1..4 (y = 128..639): Full-width Parapa Palace walls, colonnades, statues, & stained glass
    t_19_64, t_19_65 = b19(0x64), b19(0x65)
    t_19_68, t_19_69 = b19(0x68), b19(0x69)
    fill_brick_rect(0, 128, 96, 16, t_19_64, t_19_65, dark_wall)
    fill_brick_rect(0, 256, 96, 16, t_b42, t_b43, dark_wall)
    fill_brick_rect(0, 384, 96, 16, t_19_64, t_19_65, dark_wall)
    fill_brick_rect(0, 512, 96, 16, t_b42, t_b43, dark_wall)

    # Horizontal ornate palace cornices separating tiers
    for y_band in (128, 248, 384, 512):
        for tx in range(96):
            blit_nes_tile(canvas, tx * 8, y_band, t_b75, gold_trim, wrap_x=False)

    # Fluted Zelda II Palace Columns every 96px across all 4 lower tiers
    for cx in range(24, w, 96):
        # Capital & base
        blit_nes_tile(canvas, cx, 136, t_b69, pillar_cm, wrap_x=False)
        blit_nes_tile(canvas, cx + 8, 136, t_b69, pillar_cm, hflip=True, wrap_x=False)
        for yy in range(144, 640, 8):
            src = t_b69 if yy in (240, 376, 504, 632) else t_b68
            blit_nes_tile(canvas, cx, yy, src, pillar_cm, wrap_x=False)
            blit_nes_tile(canvas, cx + 8, yy, src, pillar_cm, hflip=True, wrap_x=False)

    # Carved Zelda II palace arches, X-truss galleries, & glowing stained glass between columns
    for bay_x in range(48, w, 96):
        # Upper gallery (y = 160..224): arched window + cross-braced stone lattice
        for dx in range(0, 48, 8):
            blit_nes_tile(canvas, bay_x + dx, 160, t_b45, stone_wall, wrap_x=False)
            blit_nes_tile(canvas, bay_x + dx, 224, t_b45, stone_wall, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 16, 176, t_b6c, torch_win, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 24, 176, t_b6d, torch_win, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 16, 184, t_19_68, torch_win, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 24, 184, t_19_69, torch_win, wrap_x=False)

        # Mid gallery (y = 280..360): carved gargoyle crest + flanked torches
        blit_nes_tile(canvas, bay_x + 16, 288, b7(0x64), statue_cm, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 24, 288, b7(0x64), statue_cm, hflip=True, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 16, 296, b7(0x65), statue_cm, wrap_x=False)
        blit_nes_tile(canvas, bay_x + 24, 296, b7(0x65), statue_cm, hflip=True, wrap_x=False)

        # Lower gallery (y = 416..480 and y = 544..608 so rows 4/5/6 loop cleanly)
        for yy in (416, 544):
            for dx in range(0, 48, 8):
                blit_nes_tile(canvas, bay_x + dx, yy, t_b45, stone_wall, wrap_x=False)
            blit_nes_tile(canvas, bay_x + 16, yy + 16, t_b6c, torch_win, wrap_x=False)
            blit_nes_tile(canvas, bay_x + 24, yy + 16, t_b6d, torch_win, wrap_x=False)
            blit_nes_tile(canvas, bay_x + 16, yy + 24, t_b6b, torch_win, wrap_x=False)
            blit_nes_tile(canvas, bay_x + 24, yy + 24, t_b6b, torch_win, hflip=True, wrap_x=False)

    return canvas


def _build_parapa_level_assets(
    z2: bytes,
    cpz_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    l1_path: Path,
    l2_path: Path,
) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_Parapa, BM16_Parapa, and BM128_Parapa."""
    raw_tiles = bytearray(decompress_kosinski(cpz_kos_path.read_bytes()))
    bm16 = bytearray(decompress_kosinski(bm16_path.read_bytes()))
    bm128 = bytearray(decompress_kosinski(bm128_path.read_bytes()))
    l1 = decompress_kosinski(l1_path.read_bytes())
    l2 = decompress_kosinski(l2_path.read_bytes())

    # Identify FG vs BG chunks/blocks/tiles in CPZ
    fg_chunks, bg_chunks = set(), set()
    for l in (l1, l2):
        for r in range(16):
            fg_chunks.update(l[r * 256 : r * 256 + 128])
            bg_chunks.update(l[r * 256 + 128 : r * 256 + 256])
    bg_only_chunks = bg_chunks - fg_chunks

    fg_blocks, bg_blocks = set(), set()
    for cid in fg_chunks:
        cd = bm128[cid * 128 : (cid + 1) * 128]
        for i in range(64):
            fg_blocks.add(struct.unpack_from(">H", cd, i * 2)[0] & 0x3FF)
    for cid in bg_only_chunks:
        cd = bm128[cid * 128 : (cid + 1) * 128]
        for i in range(64):
            bg_blocks.add(struct.unpack_from(">H", cd, i * 2)[0] & 0x3FF)

    n16 = len(bm16) // 8
    fg_tiles: set[int] = set()
    for bid in fg_blocks:
        if bid < n16:
            for i in range(4):
                fg_tiles.add(struct.unpack_from(">H", bm16, bid * 8 + i * 2)[0] & 0x7FF)

    # Retexture key CPZ FG architectural tiles with literal Zelda II Bank 7 & Bank 19 Palace tiles:
    # 1. X-braced cross-truss (0x0AF..0x0B2) -> Bank 7 $45 diagonal palace truss
    truss_tile = map_nes_tile_4bpp(z2_tile(z2, 7, 0x45), {0: 2, 1: 1, 2: 4, 3: 6})
    for tid in (0x0AF, 0x0B0, 0x0B1, 0x0B2):
        raw_tiles[tid * 32 : (tid + 1) * 32] = truss_tile

    # 2. Fluted vertical metal column (0x0DE) -> Bank 7 $68 fluted palace pillar
    col_tile = map_nes_tile_4bpp(z2_tile(z2, 7, 0x68), {0: 2, 1: 1, 2: 4, 3: 6})
    raw_tiles[0x0DE * 32 : 0x0DF * 32] = col_tile

    # 3. Palace ashlar bricks for flat riveted metal panels & solid backing walls
    brick_a = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 2, 1: 1, 2: 4, 3: 5})
    brick_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 2, 1: 1, 2: 3, 3: 5})
    brick_c = map_nes_tile_4bpp(z2_tile(z2, 19, 0x64), {0: 2, 1: 1, 2: 4, 3: 6})
    brick_d = map_nes_tile_4bpp(z2_tile(z2, 19, 0x65), {0: 2, 1: 1, 2: 3, 3: 5})
    bricks = (brick_a, brick_b, brick_c, brick_d)
    for tid in (0x070, 0x071, 0x079, 0x07A, 0x07B, 0x07C, 0x07D, 0x07E, 0x0A7, 0x0A8, 0x0B8, 0x0B9, 0x0BA, 0x0BB, 0x0C6, 0x0C7):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = bricks[tid % 4]

    # 4. Pal-1 solid blue wall plates (0x058, 0x05A, 0x0F4, 0x0F5) -> dark recessed palace brick (Pal 1 indices 1,2,5,8)
    recess_a = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 9, 1: 1, 2: 8, 3: 7})
    recess_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x75), {0: 9, 1: 1, 2: 3, 3: 4})
    for tid in (0x058, 0x05A):
        raw_tiles[tid * 32 : (tid + 1) * 32] = recess_a
    for tid in (0x0F4, 0x0F5):
        raw_tiles[tid * 32 : (tid + 1) * 32] = recess_b

    # Pack literal Zelda II Parapa Palace BG into free/BG-only tile & block slots
    ntiles = len(raw_tiles) // 32
    tile_pool = sorted(set(range(1, ntiles)) - fg_tiles)
    block_pool = sorted(set(range(1, n16)) - fg_blocks)
    bg_canvas = _build_parapa_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, PARAPA_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_parapa_anim_tiles(z2: bytes) -> bytes:
    """Build 16x16 animated palace torchlight / crystal shimmer tiles (8 frames = 16 tiles)."""
    frames: list[bytes] = []
    t_win = z2_tile(z2, 7, 0x6C)
    for fi in range(8):
        glow = 15 if (fi % 4 in (1, 2)) else 13
        top_l = map_nes_tile_4bpp(t_win, {0: 2, 1: 1, 2: 4, 3: glow})
        top_r = map_nes_tile_4bpp([r[::-1] for r in t_win], {0: 2, 1: 1, 2: 4, 3: glow})
        frames.append(top_l + top_r)
    return b"".join(frames)


def _build_tektite_grabber(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Palace Tektite (Bank 18 $BA/$BC) for ObjA7 (Grabber)."""
    # Bank 18 $BA/$BC is a crisp 16x16 literal Tektite!
    t0 = z2_sprite_2x1(z2, 18, 0xBA, 0xBC)
    # Second frame: slightly crouched (shift upper body down 1px while keeping legs planted)
    t1 = [t0[0]] + t0[:11] + t0[12:]
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    f0 = pad_canvas(outline_and_map(resize_nearest(t0, 22, 16), cmap, shade_map=shade), 32, 16)
    f1 = pad_canvas(outline_and_map(resize_nearest(t1, 22, 16), cmap, shade_map=shade), 32, 16)

    # 8x8 thread segment + 8x8 spark
    thread = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(8):
        thread[y][3] = P_BLACK
        thread[y][4] = P_WHITE if y % 2 == 0 else P_GOLD
    spark = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            spark[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED

    # Layout:
    #   0..7:   f0 (4x2 = 8 tiles)
    #   8..15:  f1 (4x2 = 8 tiles)
    #   16..19: thread 1x4 (4 tiles)
    #   20:     spark 1x1
    tiles = (
        grid_to_col_tiles(f0)
        + grid_to_col_tiles(f1)
        + [encode_8x8_tile(thread)] * 4
        + [encode_8x8_tile(spark)]
    )

    asm = """Map_objA7:\tmappingsTable
\tmappingsTableEntry.w\tMap_objA7_F0
\tmappingsTableEntry.w\tMap_objA7_F1
\tmappingsTableEntry.w\tMap_objA7_F2
\tmappingsTableEntry.w\tMap_objA7_Empty
\tmappingsTableEntry.w\tMap_objA7_Empty
\tmappingsTableEntry.w\tMap_objA7_F2
\tmappingsTableEntry.w\tMap_objA7_F2

ObjAA_MapUnc_39228:\tmappingsTable
\tmappingsTableEntry.w\tMap_objAA_0
\tmappingsTableEntry.w\tMap_objAA_1
\tmappingsTableEntry.w\tMap_objAA_2
\tmappingsTableEntry.w\tMap_objAA_3
\tmappingsTableEntry.w\tMap_objAA_4
\tmappingsTableEntry.w\tMap_objAA_5
\tmappingsTableEntry.w\tMap_objAA_5
\tmappingsTableEntry.w\tMap_objAA_5
\tmappingsTableEntry.w\tMap_objAA_5

Map_objA7_Empty:\tdc.w\t0

Map_objA7_F0:\tspriteHeader
\tspritePiece\t-$10, -8, 4, 2, 0, 0, 0, 0, 0
Map_objA7_F0_End

Map_objA7_F1:\tspriteHeader
\tspritePiece\t-$10, -8, 4, 2, 8, 0, 0, 0, 0
Map_objA7_F1_End

Map_objA7_F2:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $14, 0, 0, 0, 0
Map_objA7_F2_End

Map_objAA_0:\tspriteHeader
\tspritePiece\t-4, 0, 1, 2, $10, 0, 0, 0, 0
Map_objAA_0_End

Map_objAA_1:\tspriteHeader
\tspritePiece\t-4, 0, 1, 4, $10, 0, 0, 0, 0
Map_objAA_1_End

Map_objAA_2:\tspriteHeader
\tspritePiece\t-4, 0, 1, 2, $10, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 4, $10, 0, 0, 0, 0
Map_objAA_2_End

Map_objAA_3:\tspriteHeader
\tspritePiece\t-4, 0, 1, 4, $10, 0, 0, 0, 0
\tspritePiece\t-4, $20, 1, 4, $10, 0, 0, 0, 0
Map_objAA_3_End

Map_objAA_4:\tspriteHeader
\tspritePiece\t-4, 0, 1, 2, $10, 0, 0, 0, 0
\tspritePiece\t-4, $10, 1, 4, $10, 0, 0, 0, 0
\tspritePiece\t-4, $30, 1, 4, $10, 0, 0, 0, 0
Map_objAA_4_End

Map_objAA_5:\tspriteHeader
\tspritePiece\t-4, 0, 1, 4, $10, 0, 0, 0, 0
\tspritePiece\t-4, $20, 1, 4, $10, 0, 0, 0, 0
\tspritePiece\t-4, $40, 1, 4, $10, 0, 0, 0, 0
Map_objAA_5_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def _build_moa_spiny(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Palace Moa (Bank 18 $B6/$B8) for ObjA5/ObjA6 (Spiny)."""
    # Bank 18 $B6 (left body+eye) + $B8 (right wing/trail) is a 16x16 floating Zelda II Moa!
    m0 = z2_sprite_2x1(z2, 18, 0xB6, 0xB8)
    # Frame 1: subtle wing/tail flutter (shift right column 1px up)
    m1 = [m0[y][:8] + (m0[(y + 1) % 16][8:]) for y in range(16)]
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    f0 = pad_canvas(outline_and_map(resize_nearest(m0, 22, 16), cmap, shade_map=shade), 24, 16)
    f1 = pad_canvas(outline_and_map(resize_nearest(m1, 22, 16), cmap, shade_map=shade), 24, 16)
    # Rotated 90deg CCW for wall-crawling Spiny frames 3..5
    wall0 = [[f0[15 - x][y] if 0 <= 15 - x < 16 and 0 <= y < 24 else P_TRANS for x in range(16)] for y in range(24)]
    wall1 = [[f1[15 - x][y] if 0 <= 15 - x < 16 and 0 <= y < 24 else P_TRANS for x in range(16)] for y in range(24)]

    # Rock/energy shot (8x8)
    shot = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            shot[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED
    for x, y in ((1, 3), (1, 4), (6, 3), (6, 4), (3, 1), (4, 1), (3, 6), (4, 6)):
        shot[y][x] = P_BLACK

    # 0..5: f0 (3x2), 6..11: f1 (3x2), 12..17: wall0 (2x3), 18..23: wall1 (2x3), 24: shot (1x1)
    tiles = (
        grid_to_col_tiles(f0)
        + grid_to_col_tiles(f1)
        + grid_to_col_tiles(wall0)
        + grid_to_col_tiles(wall1)
        + [encode_8x8_tile(shot)]
    )
    asm = """Map_objA6:\tmappingsTable
\tmappingsTableEntry.w\tMap_objA6_F0
\tmappingsTableEntry.w\tMap_objA6_F1
\tmappingsTableEntry.w\tMap_objA6_F0
\tmappingsTableEntry.w\tMap_objA6_W0
\tmappingsTableEntry.w\tMap_objA6_W1
\tmappingsTableEntry.w\tMap_objA6_W0
\tmappingsTableEntry.w\tMap_objA6_Shot
\tmappingsTableEntry.w\tMap_objA6_Shot

Map_objA6_F0:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 0, 0, 0, 0, 0
Map_objA6_F0_End

Map_objA6_F1:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 6, 0, 0, 0, 0
Map_objA6_F1_End

Map_objA6_W0:\tspriteHeader
\tspritePiece\t-8, -$C, 2, 3, $C, 0, 0, 0, 0
Map_objA6_W0_End

Map_objA6_W1:\tspriteHeader
\tspritePiece\t-8, -$C, 2, 3, $12, 0, 0, 0, 0
Map_objA6_W1_End

Map_objA6_Shot:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $18, 0, 0, 0, 0
Map_objA6_Shot_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def compile_parapa_palace(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 2 (PARAPA PALACE) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, pal_under, cyc1, cyc2, cyc3 = _build_palettes()
    (out_dir / "Pal_Parapa.bin").write_bytes(pal_main)
    (out_dir / "Pal_ParapaWater.bin").write_bytes(pal_under)
    (out_dir / "ParapaCycle1.bin").write_bytes(cyc1)
    (out_dir / "ParapaCycle2.bin").write_bytes(cyc2)
    (out_dir / "ParapaCycle3.bin").write_bytes(cyc3)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_parapa_level_assets(
        z2,
        s2_dir / "art" / "kosinski" / "CPZ_DEZ.kos",
        s2_dir / "mappings" / "16x16" / "CPZ_DEZ.kos",
        s2_dir / "mappings" / "128x128" / "CPZ_DEZ.kos",
        s2_dir / "level" / "layout" / "CPZ_1.kos",
        s2_dir / "level" / "layout" / "CPZ_2.kos",
    )
    (out_dir / "ParapaPalace.kos").write_bytes(art_kos)
    (out_dir / "ParapaBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "ParapaChunks128.kos").write_bytes(bm128_kos)
    (out_dir / "ParapaAnimBack.bin").write_bytes(_build_parapa_anim_tiles(z2))

    grabber_nem, grabber_map, tektite_grid = _build_tektite_grabber(z2)
    spiny_nem, spiny_map, moa_grid = _build_moa_spiny(z2)
    (out_dir / "ArtNem_Tektite.nem").write_bytes(grabber_nem)
    (out_dir / "ArtNem_Octorok.nem").write_bytes(spiny_nem)
    (out_dir / "Map_Tektite.asm").write_text(grabber_map, encoding="ascii")
    (out_dir / "Map_Octorok.asm").write_text(spiny_map, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_parapa_bg_canvas(z2)
        write_zone_preview(preview_path, pal_main, bg_canvas, [tektite_grid, moa_grid], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
        "tektite_nem_bytes": len(grabber_nem),
        "octorok_nem_bytes": len(spiny_nem),
    }
