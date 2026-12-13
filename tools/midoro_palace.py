"""Compile Zone 4: MIDORO PALACE (CNZ replacement) from literal Zelda II assets in roms/z2.nes."""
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
    P_TRANS,
    P_WHITE,
    load_z2_rom,
)
from sonic_codecs import compress_kosinski, compress_nemesis, decompress_kosinski

P_BLUE_DARK = 2
P_BLUE_MID = 3
P_BLUE_BRIGHT = 4
from z2_common import (
    blit_nes_tile,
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

# Deep Zelda II Midoro Palace swamp-emerald void
MIDORO_SKY_BGR = 0x0220

# CNZ BG layout is a clean 4x2 repeating 512x256 backdrop (0xB1..0xB8)
MIDORO_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xB1, (0, 1): 0xB2, (0, 2): 0xB3, (0, 3): 0xB4,
    (1, 0): 0xB5, (1, 1): 0xB6, (1, 2): 0xB7, (1, 3): 0xB8,
}


def _build_palettes() -> tuple[bytes, bytes, bytes, bytes]:
    """Build Midoro Palace palette (96B) and 3 gentle torch/emerald cycles."""
    # Line 1: HUD whites/greys + emerald/gold palace trim
    pal1 = [
        MIDORO_SKY_BGR, 0x0000, 0x0062, 0x0084, 0x02A6, 0x0042, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00CE, 0x002A,
    ]
    # Line 2: Midoro Palace emerald-teal stone (2..4, 11..13) + bronze/torch gold (5..7, 14)
    pal2 = [
        MIDORO_SKY_BGR, 0x0000, 0x0042, 0x0264, 0x0486, 0x006A, 0x008C, 0x00AE,
        0x0022, 0x0242, 0x0464, 0x04A6, 0x0284, 0x0062, 0x00CE, 0x0046,
    ]
    # Line 3: Midoro deep jade-emerald masonry (2..8) + glowing amber/ruby crystal accents (9..15)
    pal3 = [
        MIDORO_SKY_BGR, 0x0000, 0x0242, 0x0464, 0x0686, 0x0244, 0x0486, 0x06A8,
        0x08CA, 0x004A, 0x006C, 0x008E, 0x00AE, 0x00CE, 0x0022, 0x002A,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_CNZ1 replacement (18 words = 36 bytes): subtle torch-gold & emerald shimmer
    cyc1 = struct.pack(
        ">18H",
        0x006A, 0x008C, 0x00AE, 0x008C, 0x00AE, 0x00CE,
        0x006A, 0x008C, 0x00AE, 0x04A6, 0x0284, 0x0062,
        0x06C8, 0x04A6, 0x0284, 0x04A6, 0x0284, 0x0062,
    )
    # CyclingPal_CNZ3 replacement (9 words): subtle jade stone sheen
    cyc3 = struct.pack(
        ">9H",
        0x0242, 0x0464, 0x0686,
        0x0464, 0x0686, 0x08A8,
        0x0242, 0x0464, 0x0686,
    )
    # CyclingPal_CNZ4 replacement (20 words): torch flame pulse on Line 3 indices 9..11
    cyc4_frames = [
        0x0048, 0x006A, 0x008C, 0x00AE, 0x00CE, 0x02EE, 0x00CE, 0x00AE,
        0x008C, 0x006A, 0x0048, 0x006A, 0x008C, 0x00AE, 0x00CE, 0x00AE,
        0x008C, 0x006A, 0x0048, 0x006A,
    ]
    cyc4 = struct.pack(">20H", *cyc4_frames)
    return pal_main, cyc1, cyc3, cyc4


def _build_midoro_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 512x256 Midoro Palace BG from literal Zelda II Bank 7, Bank 19, and Bank 21 tiles."""
    w, h = 512, 256
    canvas: list[list[tuple[int, int]]] = [[(3, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b19(tid: int) -> list[list[int]]:
        return z2_tile(z2, 19, tid)

    def b21(tid: int) -> list[list[int]]:
        return z2_tile(z2, 21, tid)

    wall_cm = {0: (3, 2), 1: (3, 1), 2: (3, 3), 3: (3, 4)}
    dark_wall_cm = {0: (3, 14), 1: (3, 1), 2: (3, 2), 3: (3, 3)}
    pillar_cm = {0: (3, 2), 1: (3, 1), 2: (3, 4), 3: (3, 8)}
    gold_trim_cm = {0: (3, 2), 1: (3, 1), 2: (3, 10), 3: (3, 12)}
    win_cm = {0: (3, 1), 1: (3, 1), 2: (3, 10), 3: (3, 12)}
    statue_cm = {0: (3, 2), 1: (3, 1), 2: (3, 4), 3: (3, 7)}

    # Fill emerald-teal Midoro Palace interior brickwork
    t_b7_42, t_b7_43 = b7(0x42), b7(0x43)
    t_b21_64, t_b21_65 = b21(0x64), b21(0x65)
    t_b7_75 = b7(0x75)
    t_b7_68, t_b7_69 = b7(0x68), b7(0x69)
    t_b7_45 = b7(0x45)
    t_b7_6b, t_b7_6c, t_b7_6d = b7(0x6B), b7(0x6C), b7(0x6D)

    for ty in range(32):
        if ty < 3:
            # Dark vaulted ceiling above frieze
            src = t_b7_42 if ty % 2 == 0 else t_b7_43
            cm = dark_wall_cm
        elif ty < 16:
            src = t_b21_64 if ty % 2 == 0 else t_b21_65
            cm = wall_cm
        else:
            src = t_b7_42 if ty % 2 == 0 else t_b7_43
            cm = dark_wall_cm
        for tx in range(64):
            blit_nes_tile(canvas, tx * 8, ty * 8, src, cm, wrap_x=False)

    # Ornate bronze/gold palace friezes at y = 24, 120, and 248
    for yy in (24, 120, 248):
        for tx in range(64):
            blit_nes_tile(canvas, tx * 8, yy, t_b7_75, gold_trim_cm, wrap_x=False)

    # Fluted Zelda II Palace Columns every 64px across the 512px hall
    for cx in range(16, w, 64):
        for yy in range(32, 248, 8):
            src = t_b7_69 if yy in (32, 112, 128, 240) else t_b7_68
            blit_nes_tile(canvas, cx, yy, src, pillar_cm, wrap_x=False)
            blit_nes_tile(canvas, cx + 8, yy, src, pillar_cm, hflip=True, wrap_x=False)

    # Between columns: stained-glass arched windows (upper tier) & carved gargoyle crests + lattice (lower tier)
    for bx in range(32, w, 64):
        # Upper arched window
        blit_nes_tile(canvas, bx + 16, 48, t_b7_6c, win_cm, wrap_x=False)
        blit_nes_tile(canvas, bx + 24, 48, t_b7_6d, win_cm, wrap_x=False)
        blit_nes_tile(canvas, bx + 16, 56, t_b7_6b, win_cm, wrap_x=False)
        blit_nes_tile(canvas, bx + 24, 56, t_b7_6b, win_cm, hflip=True, wrap_x=False)
        for dx in range(8, 40, 8):
            blit_nes_tile(canvas, bx + dx, 88, t_b7_45, wall_cm, wrap_x=False)

        # Lower tier: Midoro dragon/gargoyle relief + torch lattice
        blit_nes_tile(canvas, bx + 16, 152, b7(0x64), statue_cm, wrap_x=False)
        blit_nes_tile(canvas, bx + 24, 152, b7(0x64), statue_cm, hflip=True, wrap_x=False)
        blit_nes_tile(canvas, bx + 16, 160, b7(0x65), statue_cm, wrap_x=False)
        blit_nes_tile(canvas, bx + 24, 160, b7(0x65), statue_cm, hflip=True, wrap_x=False)
        for dx in range(8, 40, 8):
            blit_nes_tile(canvas, bx + dx, 200, b19(0x68 if (dx // 8) % 2 == 0 else 0x69), win_cm, wrap_x=False)

    return canvas


def _build_midoro_level_assets(
    z2: bytes,
    cnz_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    l1_path: Path,
    l2_path: Path,
) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_MidoroPalace, BM16_Midoro, and BM128_Midoro."""
    raw_tiles = bytearray(decompress_kosinski(cnz_kos_path.read_bytes()))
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

    n16 = len(bm16) // 8
    fg_tiles: set[int] = set()
    for bid in fg_blocks:
        if bid < n16:
            for i in range(4):
                fg_tiles.add(struct.unpack_from(">H", bm16, bid * 8 + i * 2)[0] & 0x7FF)

    # 1. Retexture CNZ's most common wall backing (0x268/0x269 used 1408x) to literal Zelda II dark palace brick
    back_a = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 14, 1: 1, 2: 2, 3: 3})
    back_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 14, 1: 1, 2: 2, 3: 3})
    raw_tiles[0x268 * 32 : 0x269 * 32] = back_a
    raw_tiles[0x269 * 32 : 0x26A * 32] = back_b

    # 2. Retexture CNZ solid square blocks (0x010..0x017, 0x030..0x039, 0x0A0..0x0BF, 0x14E..0x14F)
    #    with literal Zelda II Bank 21 & Bank 7 Midoro Palace masonry and fluted columns
    brick_a = map_nes_tile_4bpp(z2_tile(z2, 21, 0x64), {0: 2, 1: 1, 2: 3, 3: 4})
    brick_b = map_nes_tile_4bpp(z2_tile(z2, 21, 0x65), {0: 2, 1: 1, 2: 3, 3: 7})
    brick_c = map_nes_tile_4bpp(z2_tile(z2, 7, 0x54), {0: 2, 1: 1, 2: 3, 3: 4})
    brick_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x45), {0: 2, 1: 1, 2: 6, 3: 8})
    m_bricks = (brick_a, brick_b, brick_c, brick_d)
    for tid in list(range(0x010, 0x018)) + list(range(0x030, 0x03A)) + list(range(0x0A0, 0x0C0)) + [0x14E, 0x14F]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = m_bricks[tid % 4]

    # 3. Replace "Casino" cursive marquee & neon arch (0x292..0x29B, 0x2B0..0x2BB) with transparent
    #    tiles so Midoro Palace BG stonework & fluted columns show behind Barba; retexture solid 0x27B..0x27F
    #    while keeping CNZ slope triangles intact.
    frieze = map_nes_tile_4bpp(z2_tile(z2, 7, 0x75), {0: 2, 1: 1, 2: 10, 3: 12})
    truss = map_nes_tile_4bpp(z2_tile(z2, 7, 0x45), {0: 2, 1: 1, 2: 6, 3: 8})
    for tid in range(0x27B, 0x280):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = frieze if (tid % 2 == 0) else truss
    for tid in list(range(0x292, 0x29C)) + list(range(0x2B0, 0x2BC)):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = b"\x00" * 32

    # Pack literal Zelda II Midoro Palace 512x256 BG into free/BG-only tile & block slots
    ntiles = len(raw_tiles) // 32
    tile_pool = sorted(set(range(1, ntiles)) - fg_tiles)
    block_pool = sorted(set(range(1, n16)) - fg_blocks)
    bg_canvas = _build_midoro_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, MIDORO_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_iron_knuckle_crawl(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Iron Knuckle (Bank 18 $F0..$FE) for ObjC8 (Crawl)."""
    # Bank 18 $F0/$F2 (upper helm+shield+sword), $F4/$F6 (legs 1), $F8/$FA (legs 2), $FC/$FE (thrust)
    def compose(tl: int, tr: int, bl: int, br: int) -> list[list[int]]:
        return z2_sprite_2x1(z2, 18, tl, tr) + z2_sprite_2x1(z2, 18, bl, br)

    # Note Bank 18 Iron Knuckle faces LEFT (matches ObjC8 facing left by default!)
    ik_idle = compose(0xF0, 0xF2, 0xF4, 0xF6)
    ik_walk = compose(0xF0, 0xF2, 0xF8, 0xFA)
    ik_attack = compose(0xFC, 0xFE, 0xF4, 0xF6)

    # Blue/Silver armored Iron Knuckle in Pal 0 (Barba's blue ramp 2..4 + white 6 + gold trim 14)
    cmap = {1: P_BLUE_MID, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_BLUE_DARK, 2: P_AMBER}

    f0 = pad_canvas(outline_and_map(resize_nearest(ik_idle, 28, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f1 = pad_canvas(outline_and_map(resize_nearest(ik_walk, 28, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f2 = pad_canvas(outline_and_map(resize_nearest(ik_attack, 28, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")

    # 0..19: f0 (4x5), 20..39: f1 (4x5), 40..59: f2 (4x5)
    tiles = grid_to_col_tiles(f0) + grid_to_col_tiles(f1) + grid_to_col_tiles(f2)
    asm = """Map_objC8:\tmappingsTable
\tmappingsTableEntry.w\tMap_objC8_F0
\tmappingsTableEntry.w\tMap_objC8_F1
\tmappingsTableEntry.w\tMap_objC8_F2
\tmappingsTableEntry.w\tMap_objC8_F0

Map_objC8_F0:\tspriteHeader
\tspritePiece\t-$10, -$18, 4, 4, 0, 0, 0, 0, 0
\tspritePiece\t-$10, 8, 4, 1, $10, 0, 0, 0, 0
Map_objC8_F0_End

Map_objC8_F1:\tspriteHeader
\tspritePiece\t-$10, -$18, 4, 4, $14, 0, 0, 0, 0
\tspritePiece\t-$10, 8, 4, 1, $24, 0, 0, 0, 0
Map_objC8_F1_End

Map_objC8_F2:\tspriteHeader
\tspritePiece\t-$10, -$18, 4, 4, $28, 0, 0, 0, 0
\tspritePiece\t-$10, 8, 4, 1, $38, 0, 0, 0, 0
Map_objC8_F2_End

\teven
"""
    return compress_nemesis(b"".join(tiles)), asm, f0


def compile_midoro_palace(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 4 (MIDORO PALACE) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, cyc1, cyc3, cyc4 = _build_palettes()
    (out_dir / "Pal_Midoro.bin").write_bytes(pal_main)
    (out_dir / "MidoroCycle1.bin").write_bytes(cyc1)
    (out_dir / "MidoroCycle3.bin").write_bytes(cyc3)
    (out_dir / "MidoroCycle4.bin").write_bytes(cyc4)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_midoro_level_assets(
        z2,
        s2_dir / "art" / "kosinski" / "CNZ.kos",
        s2_dir / "mappings" / "16x16" / "CNZ.kos",
        s2_dir / "mappings" / "128x128" / "CNZ.kos",
        s2_dir / "level" / "layout" / "CNZ_1.kos",
        s2_dir / "level" / "layout" / "CNZ_2.kos",
    )
    (out_dir / "MidoroPalace.kos").write_bytes(art_kos)
    (out_dir / "MidoroBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "MidoroChunks128.kos").write_bytes(bm128_kos)

    ik_nem, ik_map, ik_grid = _build_iron_knuckle_crawl(z2)
    (out_dir / "ArtNem_IronKnuckle.nem").write_bytes(ik_nem)
    (out_dir / "Map_IronKnuckle.asm").write_text(ik_map, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_midoro_bg_canvas(z2)
        write_zone_preview(preview_path, pal_main, bg_canvas, [ik_grid], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
        "iron_knuckle_nem_bytes": len(ik_nem),
    }
