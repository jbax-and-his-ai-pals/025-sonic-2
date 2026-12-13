"""Compile Zone 7: PARAPA DESERT (OOZ replacement) from literal Zelda II assets in roms/z2.nes."""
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
    z2_pair,
    z2_sprite_2x1,
    z2_tile,
)

# Sunlit golden Parapa Desert sky
PARAPA_DESERT_SKY_BGR = 0x04AE

# OOZ BG chunks (rows 1..3 of OOZ_1/OOZ_2; note 0x02 appears at both col 0 and col 2 of row 0)
DESERT_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0x02, (0, 1): 0x4F, (0, 3): 0x1F,
    (1, 0): 0x49, (1, 1): 0x4A, (1, 2): 0x4B, (1, 3): 0x23, (1, 4): 0x54, (1, 5): 0x6C,
    (2, 0): 0x4C, (2, 1): 0x4D, (2, 2): 0x4E, (2, 3): 0x32, (2, 4): 0x5A, (2, 5): 0x74,
}


def _build_palettes() -> tuple[bytes, bytes, bytes]:
    """Build Parapa Desert palette (96B), quicksand/tar cycle (16B), and boss palette (32B)."""
    # Line 1: HUD whites/greys + desert sun & warm sandstone accents
    pal1 = [
        PARAPA_DESERT_SKY_BGR, 0x0000, 0x004A, 0x026C, 0x04AE, 0x0026, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00CE, 0x002A,
    ]
    # Line 2: FG Parapa Desert golden sand & sun-baked adobe masonry (2..8) + cactus/scrub green & shadow (9..15)
    pal2 = [
        PARAPA_DESERT_SKY_BGR, 0x0000, 0x0046, 0x0268, 0x048A, 0x06AC, 0x08CE, 0x0024,
        0x0246, 0x0060, 0x0282, 0x04A4, 0x0048, 0x006A, 0x0224, 0x0004,
    ]
    # Line 3: BG desert sun/clouds (2..5), golden sand dunes & mesas (6..9), quicksand/tar cycle (10..13), ruins (14..15)
    pal3 = [
        PARAPA_DESERT_SKY_BGR, 0x0000, 0x04CE, 0x06EE, 0x08EE, 0x0EEE, 0x026A, 0x048C,
        0x06AE, 0x08CE, 0x0024, 0x0246, 0x0468, 0x0224, 0x0048, 0x0244,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_Oil (16B = 8 words -> Line 3 indices 10..13 swirling dark quicksand/tar)
    oil_cycle = struct.pack(">8H", 0x0024, 0x0246, 0x0468, 0x0224, 0x0024, 0x0246, 0x0468, 0x0224)

    # Pal_OOZ_B (32B, Line 1 during boss fight)
    pal_boss = struct.pack(
        ">16H",
        PARAPA_DESERT_SKY_BGR, 0x0000, 0x004A, 0x026C, 0x04AE, 0x0026, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00CE, 0x002A,
    )
    return pal_main, oil_cycle, pal_boss


def _build_desert_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 768x384 Parapa Desert BG panorama from literal Zelda II Bank 9 & Bank 7 tiles."""
    w, h = 768, 384
    canvas: list[list[tuple[int, int]]] = [[(3, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b9(tid: int) -> list[list[int]]:
        return z2_tile(z2, 9, tid)

    cloud_cm = {0: (3, 0), 1: (3, 7), 2: (3, 4), 3: (3, 5)}
    dune_cm = {0: (3, 0), 1: (3, 14), 2: (3, 7), 3: (3, 9)}
    sand_solid_cm = {0: (3, 7), 1: (3, 14), 2: (3, 8), 3: (3, 9)}
    mesa_cm = {0: (3, 0), 1: (3, 1), 2: (3, 6), 3: (3, 8)}
    ruin_cm = {0: (3, 7), 1: (3, 1), 2: (3, 6), 3: (3, 8)}

    # Row 0 (y = 0..127): Desert sun & sunlit clouds
    # Keep col 0 (0x02) clean repeating desert clouds so col 2 (also 0x02) matches seamlessly!
    for cx in (0, 128, 384):
        for dx, tid in ((16, 0xB3), (24, 0xB5), (32, 0xB5), (40, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 40, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((16, 0xB4), (24, 0xB6), (32, 0xB6), (40, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 48, b9(tid), cloud_cm, wrap_x=False)
    # Blazing desert sun in chunk 0x4F (col 1: x = 128..255)
    for dy in range(2):
        for dx in range(2):
            for py in range(8):
                for px in range(8):
                    dist2 = (dx * 8 + px - 7.5) ** 2 + (dy * 8 + py - 7.5) ** 2
                    if dist2 <= 49:
                        canvas[24 + dy * 8 + py][192 + dx * 8 + px] = (3, 5 if dist2 <= 25 else 3)

    # Rows 1..2 (y = 128..383): Rolling Parapa Desert dunes, sandstone mesas, & Parapa Palace entrance ruins
    t_sand_a, t_sand_b = b9(0xA0), b9(0xA1)
    t_dune_crest = b9(0xA0)
    t_rock_a, t_rock_b = b9(0x64), b9(0x65)

    for tx in range(w // 8):
        crest = 152 + ((tx // 4 + (tx % 5)) % 4) * 8
        blit_nes_tile(canvas, tx * 8, crest, t_dune_crest, sand_solid_cm, wrap_x=False)
        for yy in range(crest + 8, 256, 8):
            src = t_sand_a if (tx + yy // 8) % 2 == 0 else t_sand_b
            blit_nes_tile(canvas, tx * 8, yy, src, sand_solid_cm, wrap_x=False)
        for yy in range(256, 384, 8):
            src = t_rock_a if (tx + yy // 8) % 2 == 0 else t_rock_b
            blit_nes_tile(canvas, tx * 8, yy, src, ruin_cm, wrap_x=False)

    # Sandstone desert mesas & Parapa ruins along y = 136..247
    for mx in (48, 288, 544):
        for dx in range(0, 64, 8):
            blit_nes_tile(canvas, mx + dx, 136, b7(0x54), mesa_cm, wrap_x=False)
            for yy in range(144, 184, 8):
                src = b7(0x42) if ((dx // 8 + yy // 8) % 2 == 0) else b7(0x43)
                blit_nes_tile(canvas, mx + dx, yy, src, mesa_cm, wrap_x=False)

    # Half-buried sandstone pillars in lower row (y = 264..328)
    for px in (88, 240, 408, 616):
        blit_nes_tile(canvas, px, 264, b7(0x69), ruin_cm, wrap_x=False)
        blit_nes_tile(canvas, px + 8, 264, b7(0x69), ruin_cm, hflip=True, wrap_x=False)
        for yy in range(272, 328, 8):
            blit_nes_tile(canvas, px, yy, b7(0x68), ruin_cm, wrap_x=False)
            blit_nes_tile(canvas, px + 8, yy, b7(0x68), ruin_cm, hflip=True, wrap_x=False)

    return canvas


def _build_desert_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_ParapaDesert, BM16_ParapaDesert, and BM128_ParapaDesert."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "OOZ.kos",
        s2_dir / "mappings" / "16x16" / "OOZ.kos",
        s2_dir / "mappings" / "128x128" / "OOZ.kos",
        [s2_dir / "level" / "layout" / "OOZ_1.kos", s2_dir / "level" / "layout" / "OOZ_2.kos"],
    )

    # Retexture OOZ FG solid industrial tiles into carved Parapa Desert sandstone & adobe bricks
    sand_a = map_nes_tile_4bpp(z2_tile(z2, 9, 0x64), {0: 3, 1: 1, 2: 4, 3: 6})
    sand_b = map_nes_tile_4bpp(z2_tile(z2, 9, 0x65), {0: 3, 1: 1, 2: 4, 3: 5})
    sand_c = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 3, 1: 1, 2: 4, 3: 6})
    sand_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 3, 1: 1, 2: 3, 3: 5})
    sands = (sand_a, sand_b, sand_c, sand_d)
    for tid in [0x001, 0x002, 0x003, 0x004, 0x039, 0x06E, 0x071, 0x072, 0x087]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = sands[tid % 4]

    # Pal 3 solid sandstone blocks (0x05C, 0x05D, 0x12E, 0x1F7, 0x1FC, 0x206, 0x0E9, 0x0EB, 0x047, 0x1B1)
    ruin_a = map_nes_tile_4bpp(z2_tile(z2, 9, 0x98), {0: 7, 1: 1, 2: 8, 3: 9})
    ruin_b = map_nes_tile_4bpp(z2_tile(z2, 9, 0x7E), {0: 7, 1: 1, 2: 8, 3: 9})
    for tid in [0x05C, 0x05D, 0x12E, 0x1F7, 0x1FC, 0x206, 0x0E9, 0x0EB, 0x047, 0x1B1]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = ruin_a if tid % 2 == 0 else ruin_b

    bg_canvas = _build_desert_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, DESERT_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_desert_enemies(z2: bytes) -> tuple[bytes, str, bytes, str, list[list[int]], list[list[int]]]:
    """Build Desert Octorok (Obj4A) & Desert Winged Ache / Leever (Obj50)."""
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    # 1. Octorok (Bank 4 0xCA mirrored 16x16 -> scaled 24x24) + rock shot 16x16
    oct_half = z2_pair(z2, 4, 0xCA)
    oct_nes = [r + r[::-1] for r in oct_half]
    oct_nes_b = [oct_nes[0]] + oct_nes[:15]
    of0 = outline_and_map(resize_nearest(oct_nes, 24, 24), cmap, shade_map=shade)
    of1 = outline_and_map(resize_nearest(oct_nes_b, 24, 24), cmap, shade_map=shade)
    rock = outline_and_map(resize_nearest(z2_tile(z2, 9, 0xBE), 16, 16), {1: P_DARK_RED, 2: P_TAN, 3: P_CREAM})
    # 0..8: of0 (3x3), 9..17: of1 (3x3), 18..21: rock (2x2) -> 22 tiles (<= 58)
    oct_tiles = grid_to_col_tiles(of0) + grid_to_col_tiles(of1) + grid_to_col_tiles(rock)
    oct_asm = """Map_obj4A:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj4A_F0
\tmappingsTableEntry.w\tMap_obj4A_F1
\tmappingsTableEntry.w\tMap_obj4A_F0
\tmappingsTableEntry.w\tMap_obj4A_F1
\tmappingsTableEntry.w\tMap_obj4A_F0
\tmappingsTableEntry.w\tMap_obj4A_Shot
\tmappingsTableEntry.w\tMap_obj4A_Shot

Map_obj4A_F0:\tspriteHeader
\tspritePiece\t-$C, -$C, 3, 3, 0, 0, 0, 0, 0
Map_obj4A_F0_End

Map_obj4A_F1:\tspriteHeader
\tspritePiece\t-$C, -$C, 3, 3, 9, 0, 0, 0, 0
Map_obj4A_F1_End

Map_obj4A_Shot:\tspriteHeader
\tspritePiece\t-8, -8, 2, 2, $12, 0, 0, 0, 0
Map_obj4A_Shot_End

\teven
"""

    # 2. Aquis -> Desert Winged Leever / Ache (Bank 4 0xC0/0xC2 & Bank 10 0xCA/0xCC)
    a0 = z2_sprite_2x1(z2, 10, 0xCA, 0xCC)
    a1 = [a0[0]] + a0[:15]
    af0 = pad_canvas(outline_and_map(resize_nearest(a0, 24, 20), cmap, shade_map=shade), 24, 24)
    af1 = pad_canvas(outline_and_map(resize_nearest(a1, 24, 20), cmap, shade_map=shade), 24, 24)
    shot8 = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            shot8[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED
    # 0..8: af0 (3x3), 9..17: af1 (3x3), 18: shot8 (1x1) -> 19 tiles (<= 56)
    aq_tiles = grid_to_col_tiles(af0) + grid_to_col_tiles(af1) + [encode_8x8_tile(shot8)]
    aq_asm = """Map_obj50:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj50_F0
\tmappingsTableEntry.w\tMap_obj50_Shot
\tmappingsTableEntry.w\tMap_obj50_Shot
\tmappingsTableEntry.w\tMap_obj50_F1
\tmappingsTableEntry.w\tMap_obj50_F0
\tmappingsTableEntry.w\tMap_obj50_Shot
\tmappingsTableEntry.w\tMap_obj50_Shot
\tmappingsTableEntry.w\tMap_obj50_Shot
\tmappingsTableEntry.w\tMap_obj50_F1

Map_obj50_F0:\tspriteHeader
\tspritePiece\t-$C, -$C, 3, 3, 0, 0, 0, 0, 0
Map_obj50_F0_End

Map_obj50_F1:\tspriteHeader
\tspritePiece\t-$C, -$C, 3, 3, 9, 0, 0, 0, 0
Map_obj50_F1_End

Map_obj50_Shot:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $12, 0, 0, 0, 0
Map_obj50_Shot_End

\teven
"""
    return (
        compress_nemesis(b"".join(oct_tiles)),
        oct_asm,
        compress_nemesis(b"".join(aq_tiles)),
        aq_asm,
        of0,
        af0,
    )


def compile_parapa_desert(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 7 (PARAPA DESERT) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, oil_cyc, pal_boss = _build_palettes()
    (out_dir / "Pal_ParapaDesert.bin").write_bytes(pal_main)
    (out_dir / "ParapaDesertOil.bin").write_bytes(oil_cyc)
    (out_dir / "Pal_ParapaDesertBoss.bin").write_bytes(pal_boss)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_desert_level_assets(z2, s2_dir)
    (out_dir / "ParapaDesert.kos").write_bytes(art_kos)
    (out_dir / "ParapaDesertBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "ParapaDesertChunks128.kos").write_bytes(bm128_kos)

    oct_nem, oct_asm, aq_nem, aq_asm, of0, af0 = _build_desert_enemies(z2)
    (out_dir / "ArtNem_DesertOctorok.nem").write_bytes(oct_nem)
    (out_dir / "Map_DesertOctorok.asm").write_text(oct_asm, encoding="ascii")
    (out_dir / "ArtNem_DesertAche.nem").write_bytes(aq_nem)
    (out_dir / "Map_DesertAche.asm").write_text(aq_asm, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_desert_bg_canvas(z2)[128:384]
        write_zone_preview(preview_path, pal_main, bg_canvas, [of0, af0], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
    }
