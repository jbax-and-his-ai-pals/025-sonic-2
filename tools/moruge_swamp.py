"""Compile Zone 3: MORUGE SWAMP (ARZ replacement) from literal Zelda II assets in roms/z2.nes."""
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
from sonic_codecs import compress_kosinski, compress_nemesis, decompress_kosinski
from z2_common import (
    blit_nes_tile,
    encode_8x8_tile,
    grid_to_col_tiles,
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

# Moody Zelda II dusk/twilight Moruge Swamp sky (distinct from Western Hyrule's bright $22)
MORUGE_SKY_BGR = 0x0422

# ARZ BG layout chunks (ARZ_1 + ARZ_2) mapped onto a 1024x896 (8x7 chunks) canvas
MORUGE_BG_CHUNKS: dict[tuple[int, int], int] = {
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
    """Build Moruge Swamp palette (96B), underwater swamp palette (128B), and water cycle (32B)."""
    # Line 1: HUD + murky swamp waterfall blues/teals
    pal1 = [
        MORUGE_SKY_BGR, 0x0000, 0x0462, 0x0684, 0x08A6, 0x0242, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x002E, 0x002A,
    ]
    # Line 2: FG weathered marsh stone & peat earth (2..6) + swamp water moss (7..10) + swamp grass (11..15)
    pal2 = [
        MORUGE_SKY_BGR, 0x0000, 0x0022, 0x0244, 0x0464, 0x0686, 0x08A8, 0x0484,
        0x0262, 0x0040, 0x0240, 0x0060, 0x0080, 0x02A2, 0x0040, 0x0020,
    ]
    # Line 3: BG overcast clouds, gnarled dead swamp trees (6..10), and marsh reeds/foliage (11..15)
    # Indices 2..5 also color ARZ FG deep-earth blocks mapped on palette line 3 -> keep muted moss/peat
    pal3 = [
        MORUGE_SKY_BGR, 0x0000, 0x0462, 0x0242, 0x0224, 0x0022, 0x0886, 0x0664,
        0x0444, 0x0222, 0x0442, 0x0060, 0x0040, 0x0280, 0x0020, 0x0400,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # Underwater (64 words = lines 0..3): murky olive-teal bog water tint
    u0 = [
        0x0240, 0x0000, 0x0462, 0x0684, 0x08A6, 0x0ACA, 0x0CEE, 0x08A8,
        0x0686, 0x0444, 0x08AA, 0x0466, 0x002C, 0x0028, 0x02AE, 0x028C,
    ]
    u1 = [
        0x0240, 0x0000, 0x0462, 0x0684, 0x08A6, 0x0242, 0x0CEE, 0x08AA,
        0x0688, 0x0444, 0x0666, 0x0244, 0x04CC, 0x0288, 0x006C, 0x0048,
    ]
    u2 = [
        0x0240, 0x0000, 0x0020, 0x0242, 0x0464, 0x0686, 0x08A8, 0x0484,
        0x0262, 0x0040, 0x0240, 0x0060, 0x0080, 0x02A2, 0x0040, 0x0020,
    ]
    u3 = [
        0x0240, 0x0000, 0x0462, 0x0242, 0x0224, 0x0022, 0x0686, 0x0464,
        0x0244, 0x0022, 0x0242, 0x0060, 0x0040, 0x0280, 0x0020, 0x0220,
    ]
    pal_under = struct.pack(">64H", *(u0 + u1 + u2 + u3))

    # Swamp water palette cycle (16 words = 4 frames x 4 colors, matching CyclingPal_EHZ_ARZ_Water)
    water_cycle = [
        0x0462, 0x0684, 0x08A6, 0x0ACA,
        0x0ACA, 0x0462, 0x0684, 0x08A6,
        0x08A6, 0x0ACA, 0x0462, 0x0684,
        0x0684, 0x08A6, 0x0ACA, 0x0462,
    ]
    return pal_main, pal_under, struct.pack(">16H", *water_cycle)


def _build_moruge_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 1024x896 Moruge Swamp BG from literal Zelda II Bank 13, Bank 11, and Bank 9 tiles."""
    w, h = 1024, 896
    canvas: list[list[tuple[int, int]]] = [[(3, 0)] * w for _ in range(h)]

    def b9(tid: int) -> list[list[int]]:
        return z2_tile(z2, 9, tid)

    def b11(tid: int) -> list[list[int]]:
        return z2_tile(z2, 11, tid)

    def b13(tid: int) -> list[list[int]]:
        return z2_tile(z2, 13, tid)

    cloud_cm = {0: (3, 0), 1: (3, 6), 2: (3, 7), 3: (3, 8)}
    hill_cm = {0: (3, 0), 1: (3, 1), 2: (3, 14), 3: (3, 12)}
    hill_solid_cm = {0: (3, 14), 1: (3, 1), 2: (3, 12), 3: (3, 11)}
    bark_cm = {0: (3, 0), 1: (3, 1), 2: (3, 8), 3: (3, 7)}
    dead_branch_cm = {0: (3, 0), 1: (3, 1), 2: (3, 7), 3: (3, 6)}
    reed_cm = {0: (3, 14), 1: (3, 1), 2: (3, 11), 3: (3, 3)}
    swamp_floor_cm = {0: (3, 14), 1: (3, 12), 2: (3, 11), 3: (3, 13)}
    ruin_cm = {0: (3, 0), 1: (3, 1), 2: (3, 8), 3: (3, 6)}
    fence_cm = {0: (3, 0), 1: (3, 1), 2: (3, 9), 3: (3, 7)}
    deep_stone_cm = {0: (3, 9), 1: (3, 1), 2: (3, 8), 3: (3, 7)}

    # Row 0 (y = 0..127): Chunk 0xF0 (128x128 repeating sky + overcast Zelda II clouds)
    for cx in range(0, w, 128):
        # Soft overcast cloud bank at y = 32 and y = 80
        for dx, tid in ((16, 0xB3), (24, 0xB5), (32, 0xB5), (40, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 32, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((16, 0xB4), (24, 0xB6), (32, 0xB6), (40, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 40, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((72, 0xB3), (80, 0xB5), (88, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 80, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((72, 0xB4), (80, 0xB6), (88, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 88, b9(tid), cloud_cm, wrap_x=False)

    # Rows 1..2 (y = 128..383): Distant misty swamp hills, gnarled dead trees, & boulders across 1024px
    # Distant wooded hills at y = 240..383
    for tx in range(w // 8):
        # Rolling silhouette height using simple deterministic hill curve
        crest = 248 + ((tx * 3 + (tx // 5) * 7) % 3) * 8
        blit_nes_tile(canvas, tx * 8, crest, b9(0xA5), hill_cm, wrap_x=False)
        for yy in range(crest + 8, 384, 8):
            src = b9(0xB2) if ((tx + yy // 8) % 2 == 0) else b9(0xA0)
            blit_nes_tile(canvas, tx * 8, yy, src, hill_solid_cm, wrap_x=False)

    # Gnarled dead Zelda II swamp trees (Bank 13 $9E/$9F/$AE/$AF + $74/$75 trunks) along the horizon
    for tree_x in (40, 184, 312, 472, 600, 744, 888, 968):
        blit_nes_tile(canvas, tree_x - 8, 200, b13(0x9E), dead_branch_cm, wrap_x=False)
        blit_nes_tile(canvas, tree_x + 16, 200, b13(0x9F), dead_branch_cm, wrap_x=False)
        blit_nes_tile(canvas, tree_x, 200, b13(0x74), bark_cm, wrap_x=False)
        blit_nes_tile(canvas, tree_x + 8, 200, b13(0x75), bark_cm, wrap_x=False)
        for yy in range(208, 256, 8):
            blit_nes_tile(canvas, tree_x, yy, b13(0x74), bark_cm, wrap_x=False)
            blit_nes_tile(canvas, tree_x + 8, yy, b13(0x75), bark_cm, wrap_x=False)

    # Distant Zelda II swamp bushes along the marsh edge (y = 232..247)
    bush_cm = {0: (3, 0), 1: (3, 1), 2: (3, 12), 3: (3, 13)}
    for bx in (72, 128, 232, 352, 416, 520, 648, 792, 840):
        for dx, tid in ((0, 0x88), (8, 0x8A), (16, 0x72), (24, 0x88)):
            blit_nes_tile(canvas, bx + dx, 232, b9(tid), bush_cm, hflip=(dx == 24), wrap_x=False)
        for dx, tid in ((0, 0xA8), (8, 0x70), (16, 0xA8), (24, 0xA8)):
            blit_nes_tile(canvas, bx + dx, 240, b9(tid), bush_cm, hflip=(dx == 24), wrap_x=False)

    # Craggy boulders & sunken swamp monuments along y = 264..320
    for rx in (88, 240, 392, 536, 680, 816, 920):
        blit_nes_tile(canvas, rx, 272, b9(0xBE), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, rx + 8, 272, b9(0xC0), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, rx, 280, b9(0xBF), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, rx + 8, 280, b9(0xC1), ruin_cm, wrap_x=False)

    # Rows 3..5 (y = 384..767): Midground Moruge Swamp marsh, dead groves, boardwalks, & ruin pillars
    # Fill y = 384..431 with dark marsh canopy so row 3 connects seamlessly beneath row 2
    for tx in range(64):
        for yy in range(384, 432, 8):
            src = b9(0xA0) if ((tx + yy // 8) % 2 == 0) else b9(0xA1)
            blit_nes_tile(canvas, tx * 8, yy, src, hill_solid_cm, wrap_x=False)
    for tx in range(64):
        blit_nes_tile(canvas, tx * 8, 432, b9(0xA5), reed_cm, wrap_x=False)
        blit_nes_tile(canvas, tx * 8, 440, b9(0xA6), reed_cm, wrap_x=False)
        for yy in range(448, 768, 8):
            src = b9(0xA0) if ((tx + yy // 8) % 2 == 0) else b9(0xA1)
            blit_nes_tile(canvas, tx * 8, yy, src, swamp_floor_cm, wrap_x=False)
            if ((tx * 19 + yy * 7) % 13) == 0:
                blit_nes_tile(canvas, tx * 8, yy, b13(0x70), swamp_floor_cm, wrap_x=False)

    # Wooden swamp boardwalk/fence posts (Bank 13 $6A/$6B/$6C/$6D) & stone ruin pillars
    for fx in range(16, 512, 64):
        for dx in range(0, 32, 8):
            blit_nes_tile(canvas, fx + dx, 424, b13(0x6A), fence_cm, wrap_x=False)
            blit_nes_tile(canvas, fx + dx, 432, b13(0x6C), fence_cm, wrap_x=False)
    for px in (64, 192, 320, 448):
        blit_nes_tile(canvas, px, 408, b9(0x92), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, px, 416, b9(0x93), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, px, 424, b9(0x7E), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 8, 424, b9(0x7E), ruin_cm, wrap_x=False)
        # Gnarled dead tree behind ruins
        blit_nes_tile(canvas, px + 24, 384, b13(0x9E), dead_branch_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 32, 384, b13(0x9F), dead_branch_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 24, 392, b13(0x74), bark_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 32, 392, b13(0x75), bark_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 24, 400, b13(0x74), bark_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 32, 400, b13(0x75), bark_cm, wrap_x=False)

    # Columns 4..6 in rows 4..5 (x = 512..895, y = 512..767): Swamp pillars & sunken cascade columns (0xE2, 0xF1, 0xEF, 0xF2, 0xFF, 0x12)
    t_stone_a, t_stone_b = b13(0x64), b13(0x65)
    t_pil = b11(0x64)
    for cx in range(512, 896, 128):
        for ty in range(64, 96):
            for tx in range(cx // 8, cx // 8 + 16):
                if tx % 4 == 0:
                    blit_nes_tile(canvas, tx * 8, ty * 8, t_pil, deep_stone_cm, wrap_x=False)
                else:
                    src = t_stone_a if (tx + ty) % 2 == 0 else t_stone_b
                    blit_nes_tile(canvas, tx * 8, ty * 8, src, deep_stone_cm, wrap_x=False)

    # Row 6 col 0 (x = 0..127, y = 768..895): Chunk 0xCD (repeating underwater/deep swamp stone)
    for ty in range(96, 112):
        for tx in range(16):
            src = b11(0x64) if tx in (2, 3, 10, 11) else (t_stone_a if (tx + ty) % 2 == 0 else t_stone_b)
            blit_nes_tile(canvas, tx * 8, ty * 8, src, deep_stone_cm, wrap_x=False)

    return canvas


def _build_moruge_level_assets(
    z2: bytes,
    arz_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    l1_path: Path,
    l2_path: Path,
) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_MorugeSwamp, BM16_Moruge, and BM128_Moruge."""
    raw_tiles = bytearray(decompress_kosinski(arz_kos_path.read_bytes()))
    bm16 = bytearray(decompress_kosinski(bm16_path.read_bytes()))
    bm128 = bytearray(decompress_kosinski(bm128_path.read_bytes()))
    l1 = decompress_kosinski(l1_path.read_bytes())
    l2 = decompress_kosinski(l2_path.read_bytes())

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

    # Retexture ARZ solid dirt/stone interior tiles (0x015..0x037) with literal Zelda II Bank 9/13/11 swamp rock & earth
    earth_a = map_nes_tile_4bpp(z2_tile(z2, 9, 0x64), {0: 4, 1: 2, 2: 5, 3: 6})
    earth_b = map_nes_tile_4bpp(z2_tile(z2, 9, 0x65), {0: 4, 1: 2, 2: 3, 3: 5})
    earth_c = map_nes_tile_4bpp(z2_tile(z2, 9, 0x98), {0: 4, 1: 2, 2: 5, 3: 6})
    earth_d = map_nes_tile_4bpp(z2_tile(z2, 13, 0x64), {0: 4, 1: 2, 2: 3, 3: 5})
    swamp_earth = (earth_a, earth_b, earth_c, earth_d)
    for tid in range(0x015, 0x038):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = swamp_earth[tid % 4]

    # Retexture ARZ ruin brick wall blocks (0x1AD..0x1B4) with literal Zelda II Bank 9 $7E / Bank 13 $65 masonry
    ruin_a = map_nes_tile_4bpp(z2_tile(z2, 9, 0x7E), {0: 3, 1: 1, 2: 4, 3: 5})
    ruin_b = map_nes_tile_4bpp(z2_tile(z2, 13, 0x65), {0: 3, 1: 1, 2: 4, 3: 6})
    for tid in range(0x1AD, 0x1B5):
        raw_tiles[tid * 32 : (tid + 1) * 32] = ruin_a if tid % 2 == 0 else ruin_b

    # Pack literal Zelda II Moruge Swamp BG into free/BG-only tile & block slots
    ntiles = len(raw_tiles) // 32
    tile_pool = sorted(set(range(1, ntiles)) - fg_tiles)
    block_pool = sorted(set(range(1, n16)) - fg_blocks)
    bg_canvas = _build_moruge_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, MORUGE_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_bagobago_chopchop(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Bago-Bago chomper (Bank 10 $C0/$C2) for Obj91 (ChopChop)."""
    # Bank 10 $C0 (left) + $C2 (right) is the leaping/chomping swamp fish-skull; build open/closed jaw frames
    b0 = z2_sprite_2x1(z2, 10, 0xC0, 0xC2)
    # Frame 1: subtle jaw snap (copy lower rows 1px up)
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
    # Wing-down frame from shifting upper wing pixels 1px down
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
        top = z2_sprite_2x1(z2, 10, top_l, top_r)
        bot = z2_sprite_2x1(z2, 10, bot_l, bot_r)
        return top + bot

    s_stand = compose_stalfos(0xF0, 0xF2, 0xF4, 0xF6)
    s_walk1 = compose_stalfos(0xF0, 0xF2, 0xF8, 0xFA)
    s_walk2 = compose_stalfos(0xFC, 0xFE, 0xF4, 0xF6)

    cmap = {1: P_RED, 2: P_CREAM, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_TAN}

    f0 = pad_canvas(outline_and_map(resize_nearest(s_stand, 26, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f1 = pad_canvas(outline_and_map(resize_nearest(s_walk1, 26, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f2 = pad_canvas(outline_and_map(resize_nearest(s_walk2, 26, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")

    # Small Zelda II swamp rock debris (2x2 + 1x1 + 1x1) from Bank 9 $BE
    rock16_nes = resize_nearest(z2_tile(z2, 9, 0xBE), 16, 16)
    rock16 = outline_and_map(rock16_nes, {1: P_DARK_RED, 2: P_TAN, 3: P_CREAM})
    peb8 = outline_and_map(z2_tile(z2, 9, 0xC2), {1: P_DARK_RED, 2: P_TAN, 3: P_CREAM})

    # 0..19: f0 (4x5 = 20 tiles), 20..39: f1 (20t), 40..59: f2 (20t), 60..63: rock16 (4t), 64: peb8 (1t)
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


def compile_moruge_swamp(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 3 (MORUGE SWAMP) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, pal_under, water_cyc = _build_palettes()
    (out_dir / "Pal_Moruge.bin").write_bytes(pal_main)
    (out_dir / "Pal_MorugeWater.bin").write_bytes(pal_under)
    (out_dir / "Pal_MorugeWaterCycle.bin").write_bytes(water_cyc)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_moruge_level_assets(
        z2,
        s2_dir / "art" / "kosinski" / "ARZ.kos",
        s2_dir / "mappings" / "16x16" / "ARZ.kos",
        s2_dir / "mappings" / "128x128" / "ARZ.kos",
        s2_dir / "level" / "layout" / "ARZ_1.kos",
        s2_dir / "level" / "layout" / "ARZ_2.kos",
    )
    (out_dir / "MorugeSwamp.kos").write_bytes(art_kos)
    (out_dir / "MorugeBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "MorugeChunks128.kos").write_bytes(bm128_kos)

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
        # Crop rows 1..4 of Moruge BG (y=128..512) to showcase hills, dead trees, ruins, and reeds
        bg_canvas = _build_moruge_bg_canvas(z2)[192:456]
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
