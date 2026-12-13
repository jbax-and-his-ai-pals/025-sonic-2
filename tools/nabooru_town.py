"""Compile Zone 4: NABOORU TOWN (CNZ replacement) from literal Zelda II assets in roms/z2.nes."""
from __future__ import annotations

import struct
from pathlib import Path

from barba_art import load_z2_rom
from sonic_codecs import compress_kosinski, compress_nemesis, decompress_nemesis
from z2_common import (
    analyze_level_pools,
    blit_nes_tile,
    decode_4bpp_tile,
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

P_BLUE_DARK = 2
P_BLUE_MID = 3
P_BLUE_BRIGHT = 4
P_GOLD = 14
P_AMBER = 15
P_WHITE = 6

# Starry Hyrulean night sky over Nabooru Town
NABOORU_SKY_BGR = 0x0400

# CNZ BG layout is a clean 4x2 repeating 512x256 backdrop (0xB1..0xB8)
NABOORU_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xB1, (0, 1): 0xB2, (0, 2): 0xB3, (0, 3): 0xB4,
    (1, 0): 0xB5, (1, 1): 0xB6, (1, 2): 0xB7, (1, 3): 0xB8,
}


def _build_palettes() -> dict[str, bytes]:
    """Build Nabooru Town main palette (96B), 3 level cycles, and boss palette + 3 boss cycles."""
    # Line 1: HUD whites/greys + warm sandstone & cobalt fountain trim
    pal1 = [
        NABOORU_SKY_BGR, 0x0000, 0x0248, 0x046A, 0x068E, 0x0024, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00CE, 0x002A,
    ]
    # Line 2: BG Nabooru Town night masonry & tiled roofs (2..4, 8..10, 14..15) + lantern amber & fountain blue (5..7, 11..13)
    pal2 = [
        NABOORU_SKY_BGR, 0x0000, 0x0226, 0x0448, 0x066A, 0x006C, 0x008E, 0x02CE,
        0x0422, 0x0644, 0x0866, 0x0C62, 0x0E84, 0x0ECA, 0x0842, 0x00AE,
    ]
    # Line 3: FG warm Nabooru Town terracotta/sandstone brick (2..8) + glowing lantern gold (9..13) + dark trim (14..15)
    pal3 = [
        NABOORU_SKY_BGR, 0x0000, 0x0246, 0x0468, 0x068A, 0x0224, 0x0446, 0x0668,
        0x088A, 0x006A, 0x008E, 0x02CE, 0x00AE, 0x00EE, 0x0222, 0x002A,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_CNZ1 (18 words): glowing street lanterns (Line 2 idx 5..7) & fountain water shimmer (idx 11..13)
    cyc1 = struct.pack(
        ">18H",
        0x006A, 0x008E, 0x02CE, 0x008C, 0x00AE, 0x04EE,
        0x006A, 0x008E, 0x02CE, 0x0C62, 0x0E84, 0x0ECA,
        0x0E84, 0x0ECA, 0x0EEE, 0x0C62, 0x0E84, 0x0ECA,
    )
    # CyclingPal_CNZ3 (9 words): warm brick lantern-lit pulse on Line 3 indices 2..4
    cyc3 = struct.pack(
        ">9H",
        0x0246, 0x0468, 0x068A,
        0x0248, 0x046A, 0x068C,
        0x0246, 0x0468, 0x068A,
    )
    # CyclingPal_CNZ4 (20 words): torch/lantern flame pulse on Line 3 indices 9..11
    cyc4_frames = [
        0x0048, 0x006A, 0x008E, 0x00AE, 0x02CE, 0x04EE, 0x02CE, 0x00AE,
        0x008E, 0x006A, 0x0048, 0x006A, 0x008E, 0x00AE, 0x02CE, 0x00AE,
        0x008E, 0x006A, 0x0048, 0x006A,
    ]
    cyc4 = struct.pack(">20H", *cyc4_frames)

    # Boss arena palette (32B, Line 1) + 3 boss cycles matching CNZ_SkipToBossPalCycle
    pal_boss = struct.pack(
        ">16H",
        NABOORU_SKY_BGR, 0x0000, 0x0248, 0x046A, 0x068E, 0x0024, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00CE, 0x02AE,
    )
    boss_cyc1 = struct.pack(
        ">9H",
        0x0248, 0x046A, 0x068E,
        0x046A, 0x068E, 0x08AE,
        0x0248, 0x046A, 0x068E,
    )
    boss_cyc2 = struct.pack(
        ">10H",
        0x008C, 0x00AE, 0x00CE, 0x02EE, 0x00CE,
        0x00AE, 0x008C, 0x00AE, 0x00CE, 0x02EE,
    )
    boss_cyc3 = struct.pack(">8H", 0x0C62, 0x0E84, 0x0ECA, 0x0EEE, 0x0ECA, 0x0E84, 0x0C62, 0x0A40)

    return {
        "Pal_Nabooru.bin": pal_main,
        "NabooruCycle1.bin": cyc1,
        "NabooruCycle3.bin": cyc3,
        "NabooruCycle4.bin": cyc4,
        "Pal_NabooruBoss.bin": pal_boss,
        "NabooruBossCycle1.bin": boss_cyc1,
        "NabooruBossCycle2.bin": boss_cyc2,
        "NabooruBossCycle3.bin": boss_cyc3,
    }


def _build_nabooru_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 512x256 Nabooru Town night BG from literal Zelda II Bank 5 Town tiles."""
    w, h = 512, 256
    canvas: list[list[tuple[int, int]]] = [[(2, 0)] * w for _ in range(h)]

    def b5(tid: int) -> list[list[int]]:
        return z2_tile(z2, 5, tid)

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    roof_cm = {0: (2, 0), 1: (2, 1), 2: (2, 8), 3: (2, 10)}
    facade_cm = {0: (2, 2), 1: (2, 1), 2: (2, 3), 3: (2, 4)}
    dark_wall_cm = {0: (2, 8), 1: (2, 1), 2: (2, 2), 3: (2, 3)}
    win_glow_cm = {0: (2, 1), 1: (2, 1), 2: (2, 5), 3: (2, 7)}
    fountain_cm = {0: (2, 2), 1: (2, 1), 2: (2, 11), 3: (2, 13)}
    trim_cm = {0: (2, 2), 1: (2, 1), 2: (2, 6), 3: (2, 7)}

    # Starry night sky in top 32px (y = 0..31): sparse twinkling stars on empty sky
    for sx, sy in ((20, 10), (76, 20), (140, 8), (204, 22), (268, 12), (332, 18), (396, 8), (460, 20)):
        canvas[sy][sx] = (2, 7)

    # Row of Nabooru Town gabled roofs & battlements across 512px (y = 32..63)
    t_roof_a, t_roof_b = b5(0x46), b5(0x47)
    t_wall_a, t_wall_b = b5(0x7E), b7(0x42)
    t_brick_a, t_brick_b = b7(0x42), b7(0x43)
    t_win_a, t_win_b = b7(0x6C), b7(0x6D)
    t_win_bot = b7(0x6B)
    t_arch_l, t_arch_r = b7(0x69), b7(0x68)
    t_fountain = b19_fountain = b7(0x6C)
    t_frieze = b7(0x75)

    for tx in range(64):
        # Gabled town house silhouettes along y = 32..47 (dip down between town buildings every 16 tiles)
        in_gable = (tx % 16) in range(2, 14)
        if in_gable:
            blit_nes_tile(canvas, tx * 8, 32, t_roof_a if tx % 2 == 0 else t_roof_b, roof_cm, wrap_x=False)
            blit_nes_tile(canvas, tx * 8, 40, t_roof_b if tx % 2 == 0 else t_roof_a, roof_cm, wrap_x=False)
        else:
            blit_nes_tile(canvas, tx * 8, 40, t_frieze, roof_cm, wrap_x=False)

    # Upper town building facades (y = 48..127)
    for ty in range(6, 16):
        src = t_wall_a if ty % 2 == 0 else t_wall_b
        for tx in range(64):
            blit_nes_tile(canvas, tx * 8, ty * 8, src, facade_cm, wrap_x=False)

    # Lower town plaza & fountain courtyard (y = 128..255)
    for ty in range(16, 32):
        src = t_brick_a if ty % 2 == 0 else t_brick_b
        for tx in range(64):
            blit_nes_tile(canvas, tx * 8, ty * 8, src, dark_wall_cm, wrap_x=False)

    # Ornate town cornices at y = 120 and y = 248
    for yy in (120, 248):
        for tx in range(64):
            blit_nes_tile(canvas, tx * 8, yy, t_frieze, trim_cm, wrap_x=False)

    # Glowing upper-story town windows, lanterns, & plaza fountains every 64px
    for hx in range(0, w, 64):
        # Upper glowing arched town windows (y = 64..79)
        blit_nes_tile(canvas, hx + 24, 64, t_win_a, win_glow_cm, wrap_x=False)
        blit_nes_tile(canvas, hx + 32, 64, t_win_b, win_glow_cm, wrap_x=False)
        blit_nes_tile(canvas, hx + 24, 72, t_win_bot, win_glow_cm, wrap_x=False)
        blit_nes_tile(canvas, hx + 32, 72, t_win_bot, win_glow_cm, hflip=True, wrap_x=False)
        # Hanging lantern post at y = 96..111
        blit_nes_tile(canvas, hx + 4, 96, t_win_a, win_glow_cm, wrap_x=False)
        blit_nes_tile(canvas, hx + 4, 104, t_arch_r, trim_cm, wrap_x=False)

        # Lower plaza: alternating town fountain bay & lit tavern window every 128px
        if (hx // 64) % 2 == 0:
            # Town fountain arch & shimmering water basin (y = 152..183)
            blit_nes_tile(canvas, hx + 16, 152, t_arch_l, fountain_cm, wrap_x=False)
            blit_nes_tile(canvas, hx + 24, 152, t_win_a, fountain_cm, wrap_x=False)
            blit_nes_tile(canvas, hx + 32, 152, t_win_b, fountain_cm, wrap_x=False)
            blit_nes_tile(canvas, hx + 40, 152, t_arch_l, fountain_cm, hflip=True, wrap_x=False)
            for dx in (16, 24, 32, 40):
                blit_nes_tile(canvas, hx + dx, 160, t_arch_r, fountain_cm, wrap_x=False)
                blit_nes_tile(canvas, hx + dx, 168, t_frieze, fountain_cm, wrap_x=False)
        else:
            # Warmly lit ground-floor tavern/inn arched window
            blit_nes_tile(canvas, hx + 24, 152, t_win_a, win_glow_cm, wrap_x=False)
            blit_nes_tile(canvas, hx + 32, 152, t_win_b, win_glow_cm, wrap_x=False)
            blit_nes_tile(canvas, hx + 24, 160, t_win_bot, win_glow_cm, wrap_x=False)
            blit_nes_tile(canvas, hx + 32, 160, t_win_bot, win_glow_cm, hflip=True, wrap_x=False)

    return canvas


def _build_nabooru_level_assets(
    z2: bytes,
    cnz_kos_path: Path,
    bm16_path: Path,
    bm128_path: Path,
    l1_path: Path,
    l2_path: Path,
) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile ArtKos_NabooruTown, BM16_Nabooru, and BM128_Nabooru."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        cnz_kos_path, bm16_path, bm128_path, [l1_path, l2_path]
    )

    # 1. Retexture CNZ's most common wall backing (0x268/0x269) to Nabooru Town night brick
    back_a = map_nes_tile_4bpp(z2_tile(z2, 5, 0x7E), {0: 5, 1: 1, 2: 6, 3: 7})
    back_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 5, 1: 1, 2: 6, 3: 7})
    raw_tiles[0x268 * 32 : 0x269 * 32] = back_a
    raw_tiles[0x269 * 32 : 0x26A * 32] = back_b

    # 2. Retexture CNZ solid square blocks with literal Zelda II Bank 5/7 Town stonework & brick facades
    brick_a = map_nes_tile_4bpp(z2_tile(z2, 5, 0x7E), {0: 2, 1: 1, 2: 3, 3: 4})
    brick_b = map_nes_tile_4bpp(z2_tile(z2, 5, 0x46), {0: 2, 1: 1, 2: 3, 3: 8})
    brick_c = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 2, 1: 1, 2: 3, 3: 4})
    brick_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 2, 1: 1, 2: 6, 3: 8})
    t_bricks = (brick_a, brick_b, brick_c, brick_d)
    for tid in list(range(0x010, 0x018)) + list(range(0x030, 0x03A)) + list(range(0x0A0, 0x0C0)) + [0x14E, 0x14F]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = t_bricks[tid % 4]

    # 3. Clear "Casino" neon marquee (0x292..0x29B, 0x2B0..0x2BB) so Nabooru night sky shows through,
    #    and retexture solid trim 0x27B..0x27F with warm town frieze & brickwork
    frieze = map_nes_tile_4bpp(z2_tile(z2, 7, 0x75), {0: 2, 1: 1, 2: 10, 3: 12})
    truss = map_nes_tile_4bpp(z2_tile(z2, 5, 0x2C), {0: 2, 1: 1, 2: 6, 3: 8})
    for tid in range(0x27B, 0x280):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = frieze if (tid % 2 == 0) else truss
    for tid in list(range(0x292, 0x29C)) + list(range(0x2B0, 0x2BC)):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = b"\x00" * 32

    bg_canvas = _build_nabooru_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, NABOORU_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _reskin_bumper_tiles(orig_nem: Path, z2_tile_a: list[list[int]], remap: dict[int, int]) -> bytes:
    """Reskin CNZ bumpers into glowing Hyrulean town lanterns / medallions keeping exact tile count."""
    raw = bytearray(decompress_nemesis(orig_nem.read_bytes()))
    ntiles = len(raw) // 32
    for tid in range(ntiles):
        g = decode_4bpp_tile(bytes(raw[tid * 32 : (tid + 1) * 32]))
        out = [[0] * 8 for _ in range(8)]
        for y in range(8):
            for x in range(8):
                v = g[y][x]
                if v == 0:
                    continue
                if v == 1:
                    out[y][x] = 1
                else:
                    nv = z2_tile_a[y][x]
                    out[y][x] = remap.get(nv, remap[3])
        raw[tid * 32 : (tid + 1) * 32] = encode_8x8_tile(out)
    return compress_nemesis(bytes(raw))


def _build_iron_knuckle_crawl(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build literal Zelda II Town Guard / Iron Knuckle (Bank 18 $F0..$FE) for ObjC8 (Crawl)."""
    def compose(tl: int, tr: int, bl: int, br: int) -> list[list[int]]:
        return z2_sprite_2x1(z2, 18, tl, tr) + z2_sprite_2x1(z2, 18, bl, br)

    ik_idle = compose(0xF0, 0xF2, 0xF4, 0xF6)
    ik_walk = compose(0xF0, 0xF2, 0xF8, 0xFA)
    ik_attack = compose(0xFC, 0xFE, 0xF4, 0xF6)

    cmap = {1: P_BLUE_MID, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_BLUE_DARK, 2: P_AMBER}

    f0 = pad_canvas(outline_and_map(resize_nearest(ik_idle, 28, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f1 = pad_canvas(outline_and_map(resize_nearest(ik_walk, 28, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")
    f2 = pad_canvas(outline_and_map(resize_nearest(ik_attack, 28, 36), cmap, shade_map=shade), 32, 40, anchor="bottom")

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


def compile_nabooru_town(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 4 (NABOORU TOWN) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pals = _build_palettes()
    for fname, blob in pals.items():
        (out_dir / fname).write_bytes(blob)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_nabooru_level_assets(
        z2,
        s2_dir / "art" / "kosinski" / "CNZ.kos",
        s2_dir / "mappings" / "16x16" / "CNZ.kos",
        s2_dir / "mappings" / "128x128" / "CNZ.kos",
        s2_dir / "level" / "layout" / "CNZ_1.kos",
        s2_dir / "level" / "layout" / "CNZ_2.kos",
    )
    (out_dir / "NabooruTown.kos").write_bytes(art_kos)
    (out_dir / "NabooruBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "NabooruChunks128.kos").write_bytes(bm128_kos)

    # Reskin CNZ bumpers into warm Nabooru lantern/medallion bumpers
    lantern_tile = z2_tile(z2, 5, 0x32)
    medallion_tile = z2_tile(z2, 5, 0x3E)
    (out_dir / "ArtNem_NabooruRoundBumper.nem").write_bytes(
        _reskin_bumper_tiles(s2_dir / "art" / "nemesis" / "Round bumper from CNZ.nem", lantern_tile, {0: 10, 1: 1, 2: 11, 3: 13})
    )
    (out_dir / "ArtNem_NabooruHexBumper.nem").write_bytes(
        _reskin_bumper_tiles(s2_dir / "art" / "nemesis" / "Hexagonal bumper from CNZ.nem", medallion_tile, {0: 9, 1: 1, 2: 11, 3: 13})
    )
    (out_dir / "ArtNem_NabooruMiniBumper.nem").write_bytes(
        _reskin_bumper_tiles(s2_dir / "art" / "nemesis" / "Drop target from CNZ.nem", lantern_tile, {0: 10, 1: 1, 2: 12, 3: 13})
    )

    ik_nem, ik_map, ik_grid = _build_iron_knuckle_crawl(z2)
    (out_dir / "ArtNem_IronKnuckle.nem").write_bytes(ik_nem)
    (out_dir / "Map_IronKnuckle.asm").write_text(ik_map, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_nabooru_bg_canvas(z2)
        write_zone_preview(preview_path, pals["Pal_Nabooru.bin"], bg_canvas, [ik_grid], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
        "iron_knuckle_nem_bytes": len(ik_nem),
    }
