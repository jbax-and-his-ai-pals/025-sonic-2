"""Compile Zone 3: EASTERN HYRULE (ARZ replacement) from literal Zelda II assets in roms/z2.nes."""
from __future__ import annotations

import struct
from pathlib import Path

from barba_art import (
    P_AMBER,
    P_BLACK,
    P_CREAM,
    P_DARK_RED,
    P_GOLD,
    P_RED,
    P_TAN,
    P_TRANS,
    P_WHITE,
    load_z2_rom,
)
from sonic_codecs import compress_kosinski, compress_nemesis
from z2_common import (
    analyze_level_pools,
    blit_nes_tile,
    encode_8x8_tile,
    grid_to_col_tiles,
    map_nes_tile_4bpp,
    outline_and_map,
    pack_bg_canvas_to_chunks,
    pad_canvas,
    resize_nearest,
    write_zone_preview,
    z2_sprite_2x1,
    z2_tile,
)

# Sunlit Eastern Hyrule coastal afternoon sky (cerulean-azure)
EASTERN_SKY_BGR = 0x0EA6

# ARZ BG layout chunks (ARZ_1 + ARZ_2) mapped onto a 1024x896 (8x7 chunks) canvas
EASTERN_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xF0,
    (1, 0): 0xE3, (1, 1): 0xE4, (1, 2): 0xE5, (1, 3): 0xE6,
    (1, 4): 0xE7, (1, 5): 0xE8, (1, 6): 0xE9, (1, 7): 0xEA,
    (2, 0): 0xF3, (2, 1): 0xF4, (2, 2): 0xF5, (2, 3): 0xF6,
    (2, 4): 0xF7, (2, 5): 0xF8, (2, 6): 0xF9, (2, 7): 0xFA,
    (3, 0): 0xDD, (3, 1): 0xDE, (3, 2): 0xDF, (3, 3): 0xE0,
    (4, 0): 0xEB, (4, 1): 0xEC, (4, 2): 0xED, (4, 3): 0xEE,
    (4, 4): 0xE2, (4, 5): 0xF1, (4, 6): 0xEF,
    (5, 0): 0xFB, (5, 1): 0xFC, (5, 2): 0xFD, (5, 3): 0xFE,
    (5, 4): 0xF2, (5, 5): 0xFF, (5, 6): 0x12,
    (6, 0): 0xCD,
}


def _build_palettes() -> tuple[bytes, bytes, bytes]:
    """Build Eastern Hyrule palette (96B), coastal underwater (128B), and surf cycle (32B)."""
    # Line 1: HUD whites/greys + sparkling coastal waterfall blues + gold accents
    pal1 = [
        EASTERN_SKY_BGR, 0x0000, 0x0C60, 0x0E82, 0x0EA4, 0x0620, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x002E, 0x004A,
    ]
    # Line 2: FG sunlit coastal earth & sandstone ruins (2..6) + lush coastal moss/grass (7..15)
    pal2 = [
        EASTERN_SKY_BGR, 0x0000, 0x0246, 0x0468, 0x068A, 0x08AC, 0x0ACE, 0x04A2,
        0x0280, 0x0060, 0x0040, 0x0080, 0x02A2, 0x04C4, 0x0040, 0x0020,
    ]
    # Line 3: BG sunlit clouds (6..8), coastal limestone ruins & Island Palace (2..5, 6..10), ivy/foliage (11..15)
    pal3 = [
        EASTERN_SKY_BGR, 0x0000, 0x0CA6, 0x0A84, 0x0862, 0x0640, 0x0EEE, 0x0ACE,
        0x08AC, 0x068A, 0x0468, 0x0080, 0x0060, 0x02A2, 0x0040, 0x0840,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # Underwater (64 words = lines 0..3): clear turquoise-cobalt coastal water
    u0 = [
        0x0840, 0x0000, 0x0C62, 0x0E84, 0x0EA6, 0x0ECC, 0x0CEE, 0x0A88,
        0x0866, 0x0444, 0x0ACC, 0x0668, 0x024C, 0x0228, 0x04AE, 0x048C,
    ]
    u1 = [
        0x0840, 0x0000, 0x0C60, 0x0E82, 0x0EA4, 0x0620, 0x0CEE, 0x08AA,
        0x0688, 0x0444, 0x0666, 0x0246, 0x04CC, 0x0288, 0x026C, 0x0248,
    ]
    u2 = [
        0x0840, 0x0000, 0x0442, 0x0664, 0x0886, 0x0AA8, 0x0CCA, 0x0684,
        0x0462, 0x0240, 0x0240, 0x0262, 0x0484, 0x06A6, 0x0240, 0x0020,
    ]
    u3 = [
        0x0840, 0x0000, 0x0C84, 0x0A62, 0x0840, 0x0620, 0x0ACC, 0x08AA,
        0x0688, 0x0466, 0x0444, 0x0262, 0x0240, 0x0484, 0x0020, 0x0620,
    ]
    pal_under = struct.pack(">64H", *(u0 + u1 + u2 + u3))

    # Sparkling turquoise coastal waterfall/surf cycle (4 frames x 4 words)
    water_cycle = [
        0x0CA6, 0x0EC8, 0x0EEA, 0x0EEE,
        0x0EEE, 0x0CA6, 0x0EC8, 0x0EEA,
        0x0EEA, 0x0EEE, 0x0CA6, 0x0EC8,
        0x0EC8, 0x0EEA, 0x0EEE, 0x0CA6,
    ]
    return pal_main, pal_under, struct.pack(">16H", *water_cycle)


def _build_eastern_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 1024x896 Eastern Hyrule coastal ruins BG from literal Zelda II Bank 9, 13, 7, 3 tiles."""
    w, h = 1024, 896
    canvas: list[list[tuple[int, int]]] = [[(3, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b9(tid: int) -> list[list[int]]:
        return z2_tile(z2, 9, tid)

    def b13(tid: int) -> list[list[int]]:
        return z2_tile(z2, 13, tid)

    cloud_cm = {0: (3, 0), 1: (3, 15), 2: (3, 7), 3: (3, 6)}
    sea_cm = {0: (3, 15), 1: (3, 15), 2: (3, 7), 3: (3, 6)}
    cliff_cm = {0: (3, 0), 1: (3, 1), 2: (3, 10), 3: (3, 8)}
    cliff_solid_cm = {0: (3, 10), 1: (3, 1), 2: (3, 9), 3: (3, 8)}
    grass_ridge_cm = {0: (3, 15), 1: (3, 1), 2: (3, 12), 3: (3, 13)}
    bush_cm = {0: (3, 0), 1: (3, 1), 2: (3, 11), 3: (3, 13)}
    tomb_cm = {0: (3, 0), 1: (3, 1), 2: (3, 9), 3: (3, 7)}
    palace_cm = {0: (3, 0), 1: (3, 9), 2: (3, 8), 3: (3, 6)}
    pillar_cm = {0: (3, 14), 1: (3, 1), 2: (3, 9), 3: (3, 7)}
    wood_cm = {0: (3, 0), 1: (3, 1), 2: (3, 10), 3: (3, 8)}
    moss_floor_cm = {0: (3, 14), 1: (3, 12), 2: (3, 11), 3: (3, 13)}
    deep_ruin_cm = {0: (3, 10), 1: (3, 1), 2: (3, 9), 3: (3, 7)}

    # Row 0 (y = 0..127): Chunk 0xF0 repeating sunny coastal sky + Zelda II clouds
    for cx in range(0, w, 128):
        for dx, tid in ((12, 0xB3), (20, 0xB5), (28, 0xB5), (36, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 24, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((12, 0xB4), (20, 0xB6), (28, 0xB6), (36, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 32, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((72, 0xB3), (80, 0xB5), (88, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 72, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((72, 0xB4), (80, 0xB6), (88, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 80, b9(tid), cloud_cm, wrap_x=False)

    # Rows 1..2 (y = 128..383): Eastern Hyrule coastal cliffs, distant Island Palace across bay, & King's Tomb
    # Distant Island Palace silhouette on the sea horizon at x = 200..312 and x = 712..824 (y = 184..247)
    for px in (208, 720):
        for dx in range(0, 96, 8):
            blit_nes_tile(canvas, px + dx, 200, b7(0x54), palace_cm, wrap_x=False)
            for yy in range(208, 248, 8):
                src = b7(0x42) if ((dx // 8 + yy // 8) % 2 == 0) else b7(0x43)
                blit_nes_tile(canvas, px + dx, yy, src, palace_cm, wrap_x=False)
        # Central Island Palace spire + arched window
        for dx in range(24, 72, 8):
            blit_nes_tile(canvas, px + dx, 184, b7(0x55), palace_cm, wrap_x=False)
            blit_nes_tile(canvas, px + dx, 192, b7(0x42), palace_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 40, 216, b7(0x6C), palace_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 48, 216, b7(0x6D), palace_cm, wrap_x=False)

    # Coastal sea band along y = 240..255
    for tx in range(w // 8):
        blit_nes_tile(canvas, tx * 8, 240, b9(0xB5), sea_cm, wrap_x=False)
        blit_nes_tile(canvas, tx * 8, 248, b9(0xA0), moss_floor_cm, wrap_x=False)

    # Coastal limestone cliffs & grassy terraces (y = 256..383)
    for tx in range(w // 8):
        for yy in range(256, 272, 8):
            blit_nes_tile(canvas, tx * 8, yy, b9(0xA0), moss_floor_cm, wrap_x=False)
        for yy in range(272, 384, 8):
            src = b9(0x64) if ((tx + yy // 8) % 2 == 0) else b9(0x65)
            blit_nes_tile(canvas, tx * 8, yy, src, cliff_solid_cm, wrap_x=False)

    # King's Tomb monuments & overgrown broken pillars along the coastal ridge (y = 216..312)
    for bx in (48, 136, 368, 456, 568, 656, 864, 952):
        # Coastal Zelda II bushes
        for dx, tid in ((0, 0x88), (8, 0x8A), (16, 0x72), (24, 0x88)):
            blit_nes_tile(canvas, bx + dx, 232, b9(tid), bush_cm, hflip=(dx == 24), wrap_x=False)
    for kx in (80, 320, 496, 624, 880):
        # King's Tomb stone marker / weathered ruin pillar
        blit_nes_tile(canvas, kx, 264, b9(0xBE), tomb_cm, wrap_x=False)
        blit_nes_tile(canvas, kx + 8, 264, b9(0xC0), tomb_cm, wrap_x=False)
        blit_nes_tile(canvas, kx, 272, b9(0xBF), tomb_cm, wrap_x=False)
        blit_nes_tile(canvas, kx + 8, 272, b9(0xC1), tomb_cm, wrap_x=False)
        blit_nes_tile(canvas, kx + 32, 248, b7(0x69), cliff_cm, wrap_x=False)
        blit_nes_tile(canvas, kx + 40, 248, b7(0x69), cliff_cm, hflip=True, wrap_x=False)
        for yy in range(256, 288, 8):
            blit_nes_tile(canvas, kx + 32, yy, b7(0x68), cliff_cm, wrap_x=False)
            blit_nes_tile(canvas, kx + 40, yy, b7(0x68), cliff_cm, hflip=True, wrap_x=False)

    # Rows 3..5 (y = 384..767): Overgrown coastal ruins, colonnades, & waterfront docks
    for tx in range(64):
        for yy in range(384, 432, 8):
            src = b9(0xA0) if ((tx + yy // 8) % 2 == 0) else b9(0xA1)
            blit_nes_tile(canvas, tx * 8, yy, src, moss_floor_cm, wrap_x=False)
        blit_nes_tile(canvas, tx * 8, 432, b9(0xA5), grass_ridge_cm, wrap_x=False)
        for yy in range(440, 768, 8):
            src = b9(0x64) if ((tx + yy // 8) % 2 == 0) else b9(0x65)
            blit_nes_tile(canvas, tx * 8, yy, src, cliff_solid_cm, wrap_x=False)
            if ((tx * 11 + yy * 5) % 17) == 0:
                blit_nes_tile(canvas, tx * 8, yy, b9(0x7E), cliff_solid_cm, wrap_x=False)

    # Waterfront wooden piers & overgrown ruin pillars across cols 0..3
    for fx in range(16, 512, 64):
        for dx in range(0, 32, 8):
            blit_nes_tile(canvas, fx + dx, 424, b13(0x6A), wood_cm, wrap_x=False)
            blit_nes_tile(canvas, fx + dx, 432, b13(0x6C), wood_cm, wrap_x=False)
    for px in (56, 184, 312, 440):
        blit_nes_tile(canvas, px, 392, b7(0x69), pillar_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 8, 392, b7(0x69), pillar_cm, hflip=True, wrap_x=False)
        for yy in range(400, 440, 8):
            blit_nes_tile(canvas, px, yy, b7(0x68), pillar_cm, wrap_x=False)
            blit_nes_tile(canvas, px + 8, yy, b7(0x68), pillar_cm, hflip=True, wrap_x=False)
        # Overgrown vine/bush beside column
        blit_nes_tile(canvas, px + 24, 416, b9(0x88), bush_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 32, 416, b9(0x8A), bush_cm, wrap_x=False)

    # Cols 4..6 in rows 4..5 (x = 512..895, y = 512..767): Sunken temple colonnade & masonry
    t_stone_a, t_stone_b = b7(0x42), b7(0x43)
    t_pil = b7(0x68)
    for cx in range(512, 896, 128):
        for ty in range(64, 96):
            for tx in range(cx // 8, cx // 8 + 16):
                if tx % 4 == 0:
                    blit_nes_tile(canvas, tx * 8, ty * 8, t_pil, deep_ruin_cm, wrap_x=False)
                else:
                    src = t_stone_a if (tx + ty) % 2 == 0 else t_stone_b
                    blit_nes_tile(canvas, tx * 8, ty * 8, src, deep_ruin_cm, wrap_x=False)

    # Row 6 col 0 (x = 0..127, y = 768..895): Chunk 0xCD (deep underwater ruins)
    for ty in range(96, 112):
        for tx in range(16):
            src = t_pil if tx in (2, 3, 10, 11) else (t_stone_a if (tx + ty) % 2 == 0 else t_stone_b)
            blit_nes_tile(canvas, tx * 8, ty * 8, src, deep_ruin_cm, wrap_x=False)

    return canvas


def _build_eastern_level_assets(
    z2: bytes,
    arz_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    l1_path: Path,
    l2_path: Path,
) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_EasternHyrule, BM16_EasternHyrule, and BM128_EasternHyrule."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        arz_kos_path, bm16_path, bm128_path, [l1_path, l2_path]
    )

    # Retexture ARZ solid dirt/stone interior tiles (0x015..0x037) with literal Zelda II Bank 9/7 coastal limestone
    earth_a = map_nes_tile_4bpp(z2_tile(z2, 9, 0x64), {0: 4, 1: 2, 2: 5, 3: 6})
    earth_b = map_nes_tile_4bpp(z2_tile(z2, 9, 0x65), {0: 4, 1: 2, 2: 3, 3: 5})
    earth_c = map_nes_tile_4bpp(z2_tile(z2, 9, 0x98), {0: 4, 1: 2, 2: 5, 3: 6})
    earth_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 4, 1: 2, 2: 3, 3: 5})
    coastal_earth = (earth_a, earth_b, earth_c, earth_d)
    for tid in range(0x015, 0x038):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = coastal_earth[tid % 4]

    # Retexture ARZ ruin brick wall blocks (0x1AD..0x1B4) with literal Zelda II Bank 9 $7E / Bank 7 $43 masonry
    ruin_a = map_nes_tile_4bpp(z2_tile(z2, 9, 0x7E), {0: 3, 1: 1, 2: 4, 3: 5})
    ruin_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 3, 1: 1, 2: 4, 3: 6})
    for tid in range(0x1AD, 0x1B5):
        raw_tiles[tid * 32 : (tid + 1) * 32] = ruin_a if tid % 2 == 0 else ruin_b

    bg_canvas = _build_eastern_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, EASTERN_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_bagobago_chopchop(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Bago-Bago chomper (Bank 10 $C0/$C2) for Obj91 (ChopChop)."""
    b0 = z2_sprite_2x1(z2, 10, 0xC0, 0xC2)
    b1 = b0[:9] + b0[10:15] + [b0[14], b0[15]]
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    f0 = pad_canvas(outline_and_map(resize_nearest(b0, 26, 20), cmap, shade_map=shade), 32, 24)
    f1 = pad_canvas(outline_and_map(resize_nearest(b1, 26, 20), cmap, shade_map=shade), 32, 24)
    tiles = grid_to_col_tiles(f0) + grid_to_col_tiles(f1)
    asm = """Map_obj91:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj91_F0
\tmappingsTableEntry.w\tMap_obj91_F1

Map_obj91_F0:\tspriteHeader
\tspritePiece\t-$10, -$C, 4, 3, 0, 0, 0, 0, 0
Map_obj91_F0_End

Map_obj91_F1:\tspriteHeader
\tspritePiece\t-$10, -$C, 4, 3, $C, 0, 0, 0, 0
Map_obj91_F1_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def _build_acheman_whisp(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Acheman (Bank 10 $CA/$CC) for Obj8C (Whisp)."""
    a0 = z2_sprite_2x1(z2, 10, 0xCA, 0xCC)
    a1 = [a0[0]] + a0[:15]
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    f0 = pad_canvas(outline_and_map(resize_nearest(a0, 22, 16), cmap, shade_map=shade), 24, 16)
    f1 = pad_canvas(outline_and_map(resize_nearest(a1, 22, 16), cmap, shade_map=shade), 24, 16)
    tiles = grid_to_col_tiles(f0) + grid_to_col_tiles(f1)
    asm = """Map_obj8C:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj8C_F0
\tmappingsTableEntry.w\tMap_obj8C_F1

Map_obj8C_F0:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 0, 0, 0, 0, 0
Map_obj8C_F0_End

Map_obj8C_F1:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 6, 0, 0, 0, 0
Map_obj8C_F1_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def _build_stalfos_grounder(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Stalfos (Bank 10 $F0..$FE) for Obj8D (Grounder) + Obj90 rock debris."""
    def compose_stalfos(top_l: int, top_r: int, bot_l: int, bot_r: int) -> list[list[int]]:
        return z2_sprite_2x1(z2, 10, top_l, top_r) + z2_sprite_2x1(z2, 10, bot_l, bot_r)

    s_stand = compose_stalfos(0xF0, 0xF2, 0xF4, 0xF6)
    s_walk1 = compose_stalfos(0xF0, 0xF2, 0xF8, 0xFA)
    s_walk2 = compose_stalfos(0xFC, 0xFE, 0xF4, 0xF6)

    cmap = {1: P_RED, 2: P_CREAM, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_TAN}

    f0 = pad_canvas(outline_and_map(resize_nearest(s_stand, 26, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f1 = pad_canvas(outline_and_map(resize_nearest(s_walk1, 26, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f2 = pad_canvas(outline_and_map(resize_nearest(s_walk2, 26, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")

    rock16_nes = resize_nearest(z2_tile(z2, 9, 0xBE), 16, 16)
    rock16 = outline_and_map(rock16_nes, {1: P_DARK_RED, 2: P_TAN, 3: P_CREAM})
    peb8 = outline_and_map(z2_tile(z2, 9, 0xC2), {1: P_DARK_RED, 2: P_TAN, 3: P_CREAM})

    tiles = (
        grid_to_col_tiles(f0)
        + grid_to_col_tiles(f1)
        + grid_to_col_tiles(f2)
        + grid_to_col_tiles(rock16)
        + [encode_8x8_tile(peb8)]
    )
    asm = """Obj8D_MapUnc_36CF0:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj8D_F0
\tmappingsTableEntry.w\tMap_obj8D_F1
\tmappingsTableEntry.w\tMap_obj8D_F0
\tmappingsTableEntry.w\tMap_obj8D_F1
\tmappingsTableEntry.w\tMap_obj8D_F2

Obj90_MapUnc_36CFA:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj90_R16
\tmappingsTableEntry.w\tMap_obj90_Peb
\tmappingsTableEntry.w\tMap_obj90_Peb

Map_obj8D_F0:\tspriteHeader
\tspritePiece\t-$10, -$14, 4, 4, 0, 0, 0, 0, 0
\tspritePiece\t-$10, $C, 4, 1, $10, 0, 0, 0, 0
Map_obj8D_F0_End

Map_obj8D_F1:\tspriteHeader
\tspritePiece\t-$10, -$14, 4, 4, $14, 0, 0, 0, 0
\tspritePiece\t-$10, $C, 4, 1, $24, 0, 0, 0, 0
Map_obj8D_F1_End

Map_obj8D_F2:\tspriteHeader
\tspritePiece\t-$10, -$14, 4, 4, $28, 0, 0, 0, 0
\tspritePiece\t-$10, $C, 4, 1, $38, 0, 0, 0, 0
Map_obj8D_F2_End

Map_obj90_R16:\tspriteHeader
\tspritePiece\t-8, -8, 2, 2, $3C, 0, 0, 0, 0
Map_obj90_R16_End

Map_obj90_Peb:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $40, 0, 0, 0, 0
Map_obj90_Peb_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def compile_eastern_hyrule(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 3 (EASTERN HYRULE) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, pal_under, water_cyc = _build_palettes()
    (out_dir / "Pal_EasternHyrule.bin").write_bytes(pal_main)
    (out_dir / "Pal_EasternHyruleWater.bin").write_bytes(pal_under)
    (out_dir / "Pal_EasternHyruleWaterCycle.bin").write_bytes(water_cyc)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_eastern_level_assets(
        z2,
        s2_dir / "art" / "kosinski" / "ARZ.kos",
        s2_dir / "mappings" / "16x16" / "ARZ.kos",
        s2_dir / "mappings" / "128x128" / "ARZ.kos",
        s2_dir / "level" / "layout" / "ARZ_1.kos",
        s2_dir / "level" / "layout" / "ARZ_2.kos",
    )
    (out_dir / "EasternHyrule.kos").write_bytes(art_kos)
    (out_dir / "EasternBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "EasternChunks128.kos").write_bytes(bm128_kos)

    chop_nem, chop_map, chop_grid = _build_bagobago_chopchop(z2)
    whisp_nem, whisp_map, whisp_grid = _build_acheman_whisp(z2)
    stalfos_nem, stalfos_map, stalfos_grid = _build_stalfos_grounder(z2)
    (out_dir / "ArtNem_BagoBago.nem").write_bytes(chop_nem)
    (out_dir / "ArtNem_Acheman.nem").write_bytes(whisp_nem)
    (out_dir / "ArtNem_Stalfos.nem").write_bytes(stalfos_nem)
    (out_dir / "Map_BagoBago.asm").write_text(chop_map, encoding="ascii")
    (out_dir / "Map_Acheman.asm").write_text(whisp_map, encoding="ascii")
    (out_dir / "Map_Stalfos.asm").write_text(stalfos_map, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_eastern_bg_canvas(z2)[176:440]
        write_zone_preview(preview_path, pal_main, bg_canvas, [chop_grid, whisp_grid, stalfos_grid], bg_crop_h=240)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
        "bagobago_nem_bytes": len(chop_nem),
        "acheman_nem_bytes": len(whisp_nem),
        "stalfos_nem_bytes": len(stalfos_nem),
    }
