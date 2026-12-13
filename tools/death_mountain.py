"""Compile Zone 5: DEATH MOUNTAIN (HTZ replacement) from literal Zelda II assets in roms/z2.nes."""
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

# Deep volcanic Death Mountain dusk sky
DEATH_MOUNTAIN_SKY_BGR = 0x0024

# HTZ BG layout: Row 0 = 0xD6, 0xDF, 0xEA, 0xEC (+ HTZ_2 peaks 0xA4, 0xA5, 0xC0, 0xC1)
# Row 1 = 0xF7 repeating (+ HTZ_2 0xD5, 0xC7, 0xBB, 0xCC)
# Note: 0x0F, 0x82, 0x95, 0x96, 0xA1, 0xBE, 0xF1, 0xF4 are shared FG/BG cave wall chunks
# and automatically get retextured via FG rock/earth tile replacements.
DEATH_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xD6, (0, 1): 0xDF, (0, 2): 0xEA, (0, 3): 0xEC,
    (0, 4): 0xA4, (0, 5): 0xA5, (0, 6): 0xC0, (0, 7): 0xC1,
    (1, 0): 0xF7, (1, 1): 0xD5, (1, 2): 0xC7, (1, 3): 0xBB,
    (1, 4): 0xCC, (1, 5): 0xCA,
}


def _build_palettes() -> tuple[bytes, bytes]:
    """Build Death Mountain palette (96B) and rising lava cycle (128B, 16 frames x 8B)."""
    # Line 1: HUD + molten lava colors (indices 3..4 & 14..15 cycled by PalCycle_HTZ)
    pal1 = [
        DEATH_MOUNTAIN_SKY_BGR, 0x0000, 0x0028, 0x006E, 0x02AE, 0x0004, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x004A, 0x00EE, 0x0088, 0x004E, 0x00AE,
    ]
    # Line 2: FG Death Mountain dark volcanic basalt & craggy rock (2..8) + scorched earth/moss (9..15)
    pal2 = [
        DEATH_MOUNTAIN_SKY_BGR, 0x0000, 0x0224, 0x0246, 0x0468, 0x068A, 0x08AC, 0x0026,
        0x0248, 0x0446, 0x0022, 0x0244, 0x0466, 0x0688, 0x0004, 0x004E,
    ]
    # Line 3: BG distant volcanic peaks (2..6), smoky caldera clouds (7..9), fiery horizon glow (10..15)
    pal3 = [
        DEATH_MOUNTAIN_SKY_BGR, 0x0000, 0x0026, 0x0248, 0x046A, 0x068C, 0x08AE, 0x0426,
        0x0648, 0x086A, 0x004C, 0x006E, 0x00AE, 0x02CE, 0x0224, 0x0006,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_Lava: 16 frames x 4 words (Line 1 idx 3..4, Line 1 idx 14..15)
    lava_frames = [
        (0x004E, 0x00AE, 0x002C, 0x008E),
        (0x006E, 0x02CE, 0x004E, 0x00AE),
        (0x008E, 0x04EE, 0x006E, 0x02CE),
        (0x00AE, 0x06EE, 0x008E, 0x04EE),
        (0x008E, 0x04EE, 0x00AE, 0x06EE),
        (0x006E, 0x02CE, 0x008E, 0x04EE),
        (0x004E, 0x00AE, 0x006E, 0x02CE),
        (0x002C, 0x008E, 0x004E, 0x00AE),
        (0x004E, 0x00AE, 0x002C, 0x008E),
        (0x006E, 0x02CE, 0x004E, 0x00AE),
        (0x008E, 0x04EE, 0x006E, 0x02CE),
        (0x006E, 0x02CE, 0x008E, 0x04EE),
        (0x004E, 0x00AE, 0x006E, 0x02CE),
        (0x002C, 0x008E, 0x004E, 0x00AE),
        (0x002A, 0x006C, 0x002C, 0x008E),
        (0x004E, 0x008E, 0x002A, 0x006C),
    ]
    lava_bytes = struct.pack(">64H", *[w for f in lava_frames for w in f])
    return pal_main, lava_bytes


def _build_death_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 1024x256 Death Mountain BG panorama from literal Zelda II Bank 11 & Bank 9 tiles."""
    w, h = 1024, 256
    canvas: list[list[tuple[int, int]]] = [[(3, 0)] * w for _ in range(h)]

    def b9(tid: int) -> list[list[int]]:
        return z2_tile(z2, 9, tid)

    def b11(tid: int) -> list[list[int]]:
        return z2_tile(z2, 11, tid)

    smoke_cm = {0: (3, 0), 1: (3, 7), 2: (3, 8), 3: (3, 9)}
    peak_cm = {0: (3, 0), 1: (3, 14), 2: (3, 3), 3: (3, 5)}
    rock_solid_cm = {0: (3, 14), 1: (3, 1), 2: (3, 3), 3: (3, 4)}
    lava_glow_cm = {0: (3, 15), 1: (3, 10), 2: (3, 11), 3: (3, 12)}
    ridge_cm = {0: (3, 0), 1: (3, 1), 2: (3, 2), 3: (3, 4)}

    t_rock_a, t_rock_b = b11(0x64), b11(0x65)
    t_crag = b9(0xBE)
    t_crag_r = b9(0xC0)

    # Row 0 (y = 0..127): Ash clouds & towering jagged Death Mountain caldera peaks
    for cx in range(0, w, 128):
        for dx, tid in ((16, 0xB3), (24, 0xB5), (32, 0xB5), (40, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 16, b9(tid), smoke_cm, wrap_x=False)
        for dx, tid in ((16, 0xB4), (24, 0xB6), (32, 0xB6), (40, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 24, b9(tid), smoke_cm, wrap_x=False)

    # Jagged volcanic peaks across row 0 (y = 48..127)
    for tx in range(w // 8):
        phase = tx % 16
        # Triangular mountain peak silhouette
        dist = abs(phase - 8)
        top_y = 48 + dist * 8
        if top_y < 120:
            blit_nes_tile(canvas, tx * 8, top_y, t_crag if phase < 8 else t_crag_r, peak_cm, wrap_x=False)
            for yy in range(top_y + 8, 128, 8):
                src = t_rock_a if (tx + yy // 8) % 2 == 0 else t_rock_b
                blit_nes_tile(canvas, tx * 8, yy, src, rock_solid_cm, wrap_x=False)
        else:
            blit_nes_tile(canvas, tx * 8, 120, b9(0xA5), ridge_cm, wrap_x=False)

    # Row 1 (y = 128..255): Lower rocky cliffs, cavern arches, & distant lava horizon glow
    for ty in range(16, 32):
        for tx in range(w // 8):
            if ty in (29, 30):
                # Molten lava river glow near horizon bottom
                blit_nes_tile(canvas, tx * 8, ty * 8, b9(0xB5), lava_glow_cm, wrap_x=False)
            else:
                src = t_rock_a if (tx + ty) % 2 == 0 else t_rock_b
                blit_nes_tile(canvas, tx * 8, ty * 8, src, rock_solid_cm, wrap_x=False)

    # Cavern arches & boulders along y = 160..208
    for ax in range(24, w, 128):
        blit_nes_tile(canvas, ax, 160, b11(0x42), ridge_cm, wrap_x=False)
        blit_nes_tile(canvas, ax + 8, 160, b11(0x43), ridge_cm, wrap_x=False)
        blit_nes_tile(canvas, ax, 168, b9(0x64), lava_glow_cm, wrap_x=False)
        blit_nes_tile(canvas, ax + 8, 168, b9(0x65), lava_glow_cm, wrap_x=False)

    return canvas


def _build_death_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile standalone DeathMountain.kos, DeathMountainBlocks16.kos, DeathMountainChunks128.kos."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "EHZ_HTZ.kos",
        s2_dir / "mappings" / "16x16" / "EHZ.kos",
        s2_dir / "mappings" / "128x128" / "EHZ_HTZ.kos",
        [s2_dir / "level" / "layout" / "HTZ_1.kos", s2_dir / "level" / "layout" / "HTZ_2.kos"],
        supp_art=(s2_dir / "art" / "kosinski" / "HTZ_Supp.kos", 0x1FC),
        supp_bm16=(s2_dir / "mappings" / "16x16" / "HTZ.kos", 0x980),
        max_tiles=0x37E,
    )

    # Retexture HTZ FG volcanic rock & cavern earth tiles with literal Zelda II Bank 11 & Bank 9 rock
    rock_a = map_nes_tile_4bpp(z2_tile(z2, 11, 0x64), {0: 2, 1: 1, 2: 4, 3: 6})
    rock_b = map_nes_tile_4bpp(z2_tile(z2, 11, 0x65), {0: 2, 1: 1, 2: 3, 3: 5})
    rock_c = map_nes_tile_4bpp(z2_tile(z2, 9, 0x98), {0: 2, 1: 1, 2: 4, 3: 5})
    rock_d = map_nes_tile_4bpp(z2_tile(z2, 11, 0x42), {0: 2, 1: 1, 2: 3, 3: 6})
    rocks = (rock_a, rock_b, rock_c, rock_d)
    for tid in (
        list(range(0x010, 0x018))
        + list(range(0x02C, 0x034))
        + list(range(0x040, 0x08C))
        + list(range(0x170, 0x178))
        + list(range(0x21C, 0x228))
    ):
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = rocks[tid % 4]

    bg_canvas = _build_death_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, DEATH_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_death_enemies(z2: bytes) -> dict[str, tuple[bytes, list[list[int]]]]:
    """Build Death Mountain enemies from literal z2.nes sprites."""
    # 1. Sol (4 tiles, 16x16) -> Zelda II Fiery Bubble (Bank 18 $C0/$C2)
    bub_nes = z2_sprite_2x1(z2, 18, 0xC0, 0xC2)
    bub = outline_and_map(bub_nes, {1: P_RED, 2: P_GOLD, 3: P_WHITE}, shade_map={1: P_DARK_RED, 2: P_AMBER})
    sol_nem = compress_nemesis(b"".join(grid_to_col_tiles(bub)))

    # 2. Spiker (20 tiles: 0..5 f0 3x2, 6..11 f1 3x2, 12..19 spear 2x4) -> Red Rock-Tektite + Stone Spike
    tek0 = z2_sprite_2x1(z2, 18, 0xBA, 0xBC)
    tek1 = [tek0[0]] + tek0[:11] + tek0[12:]
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}
    tf0 = pad_canvas(outline_and_map(resize_nearest(tek0, 22, 16), cmap, shade_map=shade), 24, 16)
    tf1 = pad_canvas(outline_and_map(resize_nearest(tek1, 22, 16), cmap, shade_map=shade), 24, 16)
    # 16x32 stone spike / stalactite lance
    spike = [[P_TRANS] * 16 for _ in range(32)]
    for y in range(32):
        half_w = max(1, (y * 6) // 31)
        for x in range(8 - half_w, 8 + half_w):
            if x == 8 - half_w or x == 7 + half_w or y == 0 or y == 31:
                spike[y][x] = P_BLACK
            elif x < 8:
                spike[y][x] = P_WHITE if (y % 4 == 0) else P_GOLD
            else:
                spike[y][x] = P_RED
    spiker_nem = compress_nemesis(b"".join(grid_to_col_tiles(tf0) + grid_to_col_tiles(tf1) + grid_to_col_tiles(spike)))

    # 3. Rexon (19 tiles: 0..5 closed head 3x2, 6..9 neck 2x2, 10..17 open head 4x2, 18 ember 1x1)
    # Use Bank 25 Barba dragon head & neck scales!
    closed_head = z2_sprite_2x1(z2, 25, 0x14, 0x16)
    open_head = z2_sprite_2x1(z2, 25, 0x28, 0x2A)
    neck_nes = z2_sprite_2x1(z2, 25, 0x0A, 0x0C)
    rf0 = pad_canvas(outline_and_map(resize_nearest(closed_head, 20, 16), cmap, shade_map=shade), 24, 16)
    neck = outline_and_map(neck_nes, cmap, shade_map=shade)
    rf1 = pad_canvas(outline_and_map(resize_nearest(open_head, 28, 16), cmap, shade_map=shade), 32, 16)
    ember = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            ember[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED
    for x, y in ((1, 3), (1, 4), (6, 3), (6, 4), (3, 1), (4, 1), (3, 6), (4, 6)):
        ember[y][x] = P_BLACK
    rexon_nem = compress_nemesis(
        b"".join(grid_to_col_tiles(rf0) + grid_to_col_tiles(neck) + grid_to_col_tiles(rf1) + [encode_8x8_tile(ember)])
    )

    return {
        "ArtNem_DeathBubble.nem": (sol_nem, bub),
        "ArtNem_DeathTektite.nem": (spiker_nem, tf0),
        "ArtNem_DeathHydra.nem": (rexon_nem, rf1),
    }


def compile_death_mountain(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 5 (DEATH MOUNTAIN) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main, lava_bytes = _build_palettes()
    (out_dir / "Pal_DeathMountain.bin").write_bytes(pal_main)
    (out_dir / "DeathMountainLava.bin").write_bytes(lava_bytes)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_death_level_assets(z2, s2_dir)
    (out_dir / "DeathMountain.kos").write_bytes(art_kos)
    (out_dir / "DeathMountainBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "DeathMountainChunks128.kos").write_bytes(bm128_kos)

    enemies = _build_death_enemies(z2)
    for fname, (blob, _) in enemies.items():
        (out_dir / fname).write_bytes(blob)

    if preview_path is not None:
        bg_canvas = _build_death_bg_canvas(z2)
        write_zone_preview(
            preview_path,
            pal_main,
            bg_canvas,
            [enemies["ArtNem_DeathBubble.nem"][1], enemies["ArtNem_DeathTektite.nem"][1], enemies["ArtNem_DeathHydra.nem"][1]],
            bg_crop_h=200,
        )

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
    }
