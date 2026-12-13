"""Compile Zone 8: THREE EYE ROCK (MTZ Acts 1-3 replacement) from literal Zelda II assets."""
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

# Deep volcanic Three-Eye Rock Palace dark crimson void
THREE_EYE_SKY_BGR = 0x0002

# MTZ repeating 5x4 core BG backdrop (640x512) + outer fortress chunks mapped to matching rows
THREE_EYE_CORE_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0x60, (0, 1): 0x61, (0, 2): 0x62, (0, 3): 0x63, (0, 4): 0x64,
    (1, 0): 0x70, (1, 1): 0x71, (1, 2): 0x72, (1, 3): 0x73, (1, 4): 0x74,
    (2, 0): 0xE0, (2, 1): 0xE1, (2, 2): 0xE2, (2, 3): 0xE3, (2, 4): 0xE4,
    (3, 0): 0xF0, (3, 1): 0xF1, (3, 2): 0xF2, (3, 3): 0xF3, (3, 4): 0xF4,
}
# Outer chunks in MTZ_1..3 mapped to matching 128x128 rows of the palace canvas
THREE_EYE_EXTRA_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xFF, (0, 1): 0xFE, (0, 2): 0xFD,
    (1, 0): 0xFC, (1, 1): 0xDE, (1, 2): 0xCF,
    (2, 0): 0xC5, (2, 1): 0xC4, (2, 2): 0xBA,
    (3, 0): 0xB5, (3, 1): 0xA5, (3, 2): 0x93,
}


def _build_palettes() -> tuple[bytes, bytes, bytes, bytes]:
    """Build Three-Eye Rock palette (96B) and 3 magma/forge palette cycles."""
    # Line 1: HUD whites/greys + molten brass & lava highlights
    pal1 = [
        THREE_EYE_SKY_BGR, 0x0000, 0x0026, 0x004A, 0x008E, 0x0224, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00AE, 0x004E,
    ]
    # Line 2: Note CyclingPal_MTZ2 writes indices 1..3, MTZ1 writes index 5, MTZ3 writes index 15!
    # Keep index 4 as deep charcoal-black for BG outlines so index 1 cycle never flickers outlines.
    pal2 = [
        THREE_EYE_SKY_BGR, 0x0026, 0x004A, 0x008E, 0x0000, 0x004E, 0x0224, 0x0426,
        0x0648, 0x086A, 0x0048, 0x006C, 0x00AE, 0x02CE, 0x0202, 0x008E,
    ]
    # Line 3: FG Three-Eye Rock heavy charcoal/crimson palace stone (2..8) + forged iron & lava glow (9..15)
    pal3 = [
        THREE_EYE_SKY_BGR, 0x0000, 0x0224, 0x0426, 0x0648, 0x086A, 0x0222, 0x0444,
        0x0666, 0x0028, 0x004C, 0x008E, 0x00AE, 0x02CE, 0x0004, 0x004E,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_MTZ1 (12B): Line 2 index 5 glowing furnace ember
    cyc1 = struct.pack(">6H", 0x0028, 0x004C, 0x006E, 0x008E, 0x006E, 0x004C)
    # CyclingPal_MTZ2 (12B): Line 2 indices 1..3 subtle forge shimmer
    cyc2 = struct.pack(">6H", 0x0026, 0x004A, 0x008E, 0x0026, 0x004A, 0x008E)
    # CyclingPal_MTZ3 (20B): Line 2 index 15 pulsing magma torch
    cyc3 = struct.pack(">10H", 0x004A, 0x006C, 0x008E, 0x00AE, 0x02CE, 0x00AE, 0x008E, 0x006C, 0x004A, 0x0028)
    return pal_main, cyc1, cyc2, cyc3


def _build_three_eye_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 640x512 Three-Eye Rock Palace BG from literal Zelda II Bank 21 & Bank 7 tiles."""
    w, h = 640, 512
    canvas: list[list[tuple[int, int]]] = [[(2, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b21(tid: int) -> list[list[int]]:
        return z2_tile(z2, 21, tid)

    # Note: in Line 2, index 4 is 0x0000 black, indices 6..9 are crimson-slate masonry, 10..13 are gold/lava!
    wall_cm = {0: (2, 6), 1: (2, 4), 2: (2, 7), 3: (2, 8)}
    dark_cm = {0: (2, 14), 1: (2, 4), 2: (2, 6), 3: (2, 7)}
    pillar_cm = {0: (2, 6), 1: (2, 4), 2: (2, 8), 3: (2, 9)}
    frieze_cm = {0: (2, 6), 1: (2, 4), 2: (2, 11), 3: (2, 13)}
    lava_win_cm = {0: (2, 4), 1: (2, 4), 2: (2, 5), 3: (2, 15)}

    t_b21_64, t_b21_65 = b21(0x64), b21(0x65)
    t_b7_42, t_b7_43 = b7(0x42), b7(0x43)
    t_pil, t_cap = b7(0x68), b7(0x69)
    t_win_l, t_win_r, t_win_b = b7(0x6C), b7(0x6D), b7(0x6B)
    t_frieze = b7(0x75)
    t_truss = b7(0x45)

    for ty in range(64):
        src = (t_b21_64 if ty % 2 == 0 else t_b21_65) if (ty // 16) % 2 == 0 else (t_b7_42 if ty % 2 == 0 else t_b7_43)
        cm = wall_cm if (ty // 16) % 2 == 0 else dark_cm
        for tx in range(w // 8):
            blit_nes_tile(canvas, tx * 8, ty * 8, src, cm, wrap_x=False)

    # Heavy bronze/iron friezes at each 128px tier
    for yy in (0, 120, 248, 376, 504):
        for tx in range(w // 8):
            blit_nes_tile(canvas, tx * 8, yy, t_frieze, frieze_cm, wrap_x=False)

    # Massive Three-Eye Rock columns every 64px
    for px in range(8, w, 64):
        for yy in range(8, h, 8):
            if yy % 128 in (0, 120):
                continue
            src = t_cap if (yy % 128 in (8, 112)) else t_pil
            blit_nes_tile(canvas, px, yy, src, pillar_cm, wrap_x=False)
            blit_nes_tile(canvas, px + 8, yy, src, pillar_cm, hflip=True, wrap_x=False)

    # Glowing magma windows, iron latticework, & gargoyle reliefs in every bay
    for bx in range(24, w, 64):
        for tier_y in (40, 168, 296, 424):
            blit_nes_tile(canvas, bx + 12, tier_y, t_win_l, lava_win_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 20, tier_y, t_win_r, lava_win_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 12, tier_y + 8, t_win_b, lava_win_cm, wrap_x=False)
            blit_nes_tile(canvas, bx + 20, tier_y + 8, t_win_b, lava_win_cm, hflip=True, wrap_x=False)
            for dx in range(4, 36, 8):
                blit_nes_tile(canvas, bx + dx, tier_y + 32, t_truss, pillar_cm, wrap_x=False)

    return canvas


def _build_three_eye_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_ThreeEyeRock, BM16_ThreeEyeRock, and BM128_ThreeEyeRock."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "MTZ.kos",
        s2_dir / "mappings" / "16x16" / "MTZ.kos",
        s2_dir / "mappings" / "128x128" / "MTZ.kos",
        [
            s2_dir / "level" / "layout" / "MTZ_1.kos",
            s2_dir / "level" / "layout" / "MTZ_2.kos",
            s2_dir / "level" / "layout" / "MTZ_3.kos",
        ],
        max_tiles=0x319,
    )

    # Retexture MTZ FG solid industrial wall & plate tiles with heavy Three-Eye Rock masonry
    brick_a = map_nes_tile_4bpp(z2_tile(z2, 21, 0x64), {0: 2, 1: 1, 2: 3, 3: 5})
    brick_b = map_nes_tile_4bpp(z2_tile(z2, 21, 0x65), {0: 2, 1: 1, 2: 3, 3: 4})
    brick_c = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 2, 1: 1, 2: 7, 3: 8})
    brick_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x45), {0: 2, 1: 1, 2: 6, 3: 8})
    bricks = (brick_a, brick_b, brick_c, brick_d)
    fg_retex = (
        [0x004, 0x06B, 0x06C, 0x06D, 0x088, 0x08B, 0x093, 0x09B, 0x0A4, 0x0A6, 0x0B5]
        + list(range(0x201, 0x210))
    )
    for tid in fg_retex:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = bricks[tid % 4]

    bg_canvas = _build_three_eye_bg_canvas(z2)
    combined_grid = dict(THREE_EYE_CORE_CHUNKS)
    # Also pack the extra fortress chunks from the same canvas!
    for (r, c), cid in THREE_EYE_EXTRA_CHUNKS.items():
        combined_grid[(r, c)] = cid
    # Pack core first, then extra chunks using a single pass on extended grid
    t1, b1 = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, THREE_EYE_CORE_CHUNKS, tile_pool, block_pool
    )
    # Copy core chunk mappings into extra chunks so they share tiles/blocks cleanly without duplicating pools
    for (r, c), extra_cid in THREE_EYE_EXTRA_CHUNKS.items():
        src_cid = THREE_EYE_CORE_CHUNKS[(r, c)]
        bm128[extra_cid * 128 : (extra_cid + 1) * 128] = bm128[src_cid * 128 : (src_cid + 1) * 128]

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t1, b1),
    )


def _build_three_eye_enemies(z2: bytes) -> tuple[bytes, str, bytes, str, bytes, str, list[list[int]], list[list[int]], list[list[int]]]:
    """Build Three-Eye Rock enemies: Red Iron Knuckle (Obj9F), Fokka (ObjA1), Spiked Bubble (ObjA4)."""
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    # 1. Shellcracker (Obj9F) -> Red Iron Knuckle (Bank 18 $F0..$FE, 2 frames 32x32 + sword wave 8x8)
    ik0 = z2_sprite_2x1(z2, 18, 0xF0, 0xF2) + z2_sprite_2x1(z2, 18, 0xF4, 0xF6)
    ik1 = z2_sprite_2x1(z2, 18, 0xFC, 0xFE) + z2_sprite_2x1(z2, 18, 0xF8, 0xFA)
    sf0 = pad_canvas(outline_and_map(resize_nearest(ik0, 26, 30), cmap, shade_map=shade), 32, 32, anchor="bottom")
    sf1 = pad_canvas(outline_and_map(resize_nearest(ik1, 26, 30), cmap, shade_map=shade), 32, 32, anchor="bottom")
    puff = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            puff[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_GOLD
    # 0..15: sf0 (4x4), 16..31: sf1 (4x4), 32: puff (1x1) -> 33 tiles (<= 36)
    sc_tiles = grid_to_col_tiles(sf0) + grid_to_col_tiles(sf1) + [encode_8x8_tile(puff)]
    sc_asm = """Map_objA0:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj9F_F0
\tmappingsTableEntry.w\tMap_obj9F_F1
\tmappingsTableEntry.w\tMap_obj9F_F0
\tmappingsTableEntry.w\tMap_obj9F_F1
\tmappingsTableEntry.w\tMap_obj9F_Puff
\tmappingsTableEntry.w\tMap_obj9F_F1

Map_obj9F_F0:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, 0, 0, 0, 0, 0
Map_obj9F_F0_End

Map_obj9F_F1:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, $10, 0, 0, 0, 0
Map_obj9F_F1_End

Map_obj9F_Puff:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $20, 0, 0, 0, 0
Map_obj9F_Puff_End

\teven
"""

    # 2. MtzMantis (ObjA1 Slicer) -> Zelda II Fokka Bird Knight (Bank 22 $D0/$D2 + $D4/$D6)
    fk0 = z2_sprite_2x1(z2, 22, 0xD0, 0xD2) + z2_sprite_2x1(z2, 22, 0xD4, 0xD6)
    fk1 = z2_sprite_2x1(z2, 22, 0xD8, 0xDA) + z2_sprite_2x1(z2, 22, 0xDC, 0xDE)
    ff0 = pad_canvas(outline_and_map(resize_nearest(fk0, 26, 30), cmap, shade_map=shade), 32, 32, anchor="bottom")
    ff1 = pad_canvas(outline_and_map(resize_nearest(fk1, 26, 30), cmap, shade_map=shade), 32, 32, anchor="bottom")
    # 0..15: ff0 (4x4), 16..31: ff1 (4x4) -> 32 tiles (<= 32)
    sl_tiles = grid_to_col_tiles(ff0) + grid_to_col_tiles(ff1)
    sl_asm = """Map_objA2:\tmappingsTable
\tmappingsTableEntry.w\tMap_objA1_F0
\tmappingsTableEntry.w\tMap_objA1_F1
\tmappingsTableEntry.w\tMap_objA1_F0
\tmappingsTableEntry.w\tMap_objA1_F1
\tmappingsTableEntry.w\tMap_objA1_F0
\tmappingsTableEntry.w\tMap_objA1_S0
\tmappingsTableEntry.w\tMap_objA1_S0
\tmappingsTableEntry.w\tMap_objA1_S0
\tmappingsTableEntry.w\tMap_objA1_S0

Map_objA1_F0:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, 0, 0, 0, 0, 0
Map_objA1_F0_End

Map_objA1_F1:\tspriteHeader
\tspritePiece\t-$10, -$10, 4, 4, $10, 0, 0, 0, 0
Map_objA1_F1_End

Map_objA1_S0:\tspriteHeader
\tspritePiece\t-8, -8, 2, 2, 0, 0, 0, 0, 0
Map_objA1_S0_End

\teven
"""

    # 3. MtzSupernova (ObjA4 Asteron) -> Zelda II Palace Bubble (Bank 18 $C0/$C2) + spark (13 tiles <= 15)
    bub_nes = z2_sprite_2x1(z2, 18, 0xC0, 0xC2)
    bf0 = pad_canvas(outline_and_map(resize_nearest(bub_nes, 20, 20), cmap, shade_map=shade), 24, 24)
    spike8 = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            spike8[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED
    ast_tiles = grid_to_col_tiles(bf0) + [encode_8x8_tile(spike8)]
    ast_asm = """Map_objA4:\tmappingsTable
\tmappingsTableEntry.w\tMap_objA4_F0
\tmappingsTableEntry.w\tMap_objA4_F0
\tmappingsTableEntry.w\tMap_objA4_Spike
\tmappingsTableEntry.w\tMap_objA4_Spike
\tmappingsTableEntry.w\tMap_objA4_Spike

Map_objA4_F0:\tspriteHeader
\tspritePiece\t-$C, -$C, 3, 3, 0, 0, 0, 0, 0
Map_objA4_F0_End

Map_objA4_Spike:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, 9, 0, 0, 0, 0
Map_objA4_Spike_End

\teven
"""
    return (
        compress_nemesis(b"".join(sc_tiles)), sc_asm,
        compress_nemesis(b"".join(sl_tiles)), sl_asm,
        compress_nemesis(b"".join(ast_tiles)), ast_asm,
        sf0, ff0, bf0,
    )


def compile_three_eye_rock(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 8 (THREE EYE ROCK) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, cyc1, cyc2, cyc3 = _build_palettes()
    (out_dir / "Pal_ThreeEyeRock.bin").write_bytes(pal_main)
    (out_dir / "ThreeEyeCycle1.bin").write_bytes(cyc1)
    (out_dir / "ThreeEyeCycle2.bin").write_bytes(cyc2)
    (out_dir / "ThreeEyeCycle3.bin").write_bytes(cyc3)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_three_eye_level_assets(z2, s2_dir)
    (out_dir / "ThreeEyeRock.kos").write_bytes(art_kos)
    (out_dir / "ThreeEyeBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "ThreeEyeChunks128.kos").write_bytes(bm128_kos)

    sc_nem, sc_asm, sl_nem, sl_asm, ast_nem, ast_asm, sf0, ff0, bf0 = _build_three_eye_enemies(z2)
    (out_dir / "ArtNem_ThreeEyeKnuckle.nem").write_bytes(sc_nem)
    (out_dir / "Map_ThreeEyeKnuckle.asm").write_text(sc_asm, encoding="ascii")
    (out_dir / "ArtNem_ThreeEyeFokka.nem").write_bytes(sl_nem)
    (out_dir / "Map_ThreeEyeFokka.asm").write_text(sl_asm, encoding="ascii")
    (out_dir / "ArtNem_ThreeEyeBubble.nem").write_bytes(ast_nem)
    (out_dir / "Map_ThreeEyeBubble.asm").write_text(ast_asm, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_three_eye_bg_canvas(z2)
        write_zone_preview(preview_path, pal_main, bg_canvas, [sf0, ff0, bf0], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
    }
