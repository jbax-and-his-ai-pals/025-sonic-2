"""Compile Zone 9: OCEAN CROSSING (SCZ replacement) from literal Zelda II assets in roms/z2.nes."""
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
    outline_and_map,
    pack_bg_canvas_to_chunks,
    pad_canvas,
    resize_nearest,
    write_zone_preview,
    z2_pair,
    z2_sprite_2x1,
    z2_tile,
)

P_BLUE_DARK = 2
P_BLUE_MID = 3
P_BLUE_BRIGHT = 4
P_BLUE_LIGHT = 5

# Crisp Zelda II open-sea cerulean sky
OCEAN_SKY_BGR = 0x0E84

# SCZ BG chunks: Row 0 = 0xB2, 0xB3, 0xB4; Row 1 = 0xC0, 0xC1, 0xC2, 0xC4, 0xC5
OCEAN_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0xB2, (0, 1): 0xB3, (0, 2): 0xB4,
    (1, 0): 0xC0, (1, 1): 0xC1, (1, 2): 0xC2, (1, 3): 0xC4, (1, 4): 0xC5,
}


def _build_palettes() -> bytes:
    """Build Ocean Crossing palette (96B)."""
    # Line 1: HUD whites/greys + ocean foam blues & timber gold
    pal1 = [
        OCEAN_SKY_BGR, 0x0000, 0x0A20, 0x0C42, 0x0E86, 0x0420, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0006, 0x00EE, 0x0088, 0x00CE, 0x002A,
    ]
    # Line 2: BG sunlit clouds (6..8), deep Zelda II ocean cobalt & foam (2..5), distant Valley of Death peaks (9..15)
    pal2 = [
        OCEAN_SKY_BGR, 0x0000, 0x0620, 0x0840, 0x0A62, 0x0ECA, 0x0EEE, 0x0CEE,
        0x0ACC, 0x0224, 0x0426, 0x0648, 0x004A, 0x008E, 0x0468, 0x0246,
    ]
    # Line 3: FG wooden raft/island stone & sea crest highlights
    pal3 = [
        OCEAN_SKY_BGR, 0x0000, 0x0026, 0x0248, 0x046A, 0x068C, 0x0A20, 0x0C62,
        0x0EA6, 0x0EEE, 0x0040, 0x0080, 0x02A2, 0x006C, 0x00AE, 0x0222,
    ]
    return struct.pack(">48H", *(pal1 + pal2 + pal3))


def _build_ocean_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build 640x256 Ocean Crossing BG from literal Zelda II Bank 9 & Bank 3 tiles."""
    w, h = 640, 256
    canvas: list[list[tuple[int, int]]] = [[(2, 0)] * w for _ in range(h)]

    def b3(tid: int) -> list[list[int]]:
        return z2_tile(z2, 3, tid)

    def b9(tid: int) -> list[list[int]]:
        return z2_tile(z2, 9, tid)

    cloud_cm = {0: (2, 0), 1: (2, 8), 2: (2, 7), 3: (2, 6)}
    sea_cm = {0: (2, 2), 1: (2, 3), 2: (2, 4), 3: (2, 5)}
    island_cm = {0: (2, 0), 1: (2, 1), 2: (2, 9), 3: (2, 11)}

    # Row 0 (y = 0..127): Sunlit ocean clouds
    for cx in (16, 152, 280):
        for dx, tid in ((0, 0xB3), (8, 0xB5), (16, 0xB5), (24, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 48, b9(tid), cloud_cm, wrap_x=False)
        for dx, tid in ((0, 0xB4), (8, 0xB6), (16, 0xB6), (24, 0xB8)):
            blit_nes_tile(canvas, cx + dx, 56, b9(tid), cloud_cm, wrap_x=False)

    # Row 1 (y = 128..255): Distant rocky Valley of Death cliffs on horizon + rolling Zelda II ocean waves
    for ix in (64, 320, 520):
        for dx in range(0, 64, 8):
            h_col = 16 if (dx in (16, 24, 32, 40)) else 8
            for yy in range(184 - h_col, 184, 8):
                blit_nes_tile(canvas, ix + dx, yy, b9(0xBE), island_cm, wrap_x=False)

    # Rolling open-sea horizon & waves (y = 184..255)
    t_wave_a = b9(0xB5)
    t_wave_b = b9(0xB6)
    for tx in range(w // 8):
        blit_nes_tile(canvas, tx * 8, 184, t_wave_b, sea_cm, wrap_x=False)
        for ty in range(24, 32):
            src = t_wave_a if (tx + ty) % 2 == 0 else t_wave_b
            blit_nes_tile(canvas, tx * 8, ty * 8, src, sea_cm, wrap_x=False)

    return canvas


def _build_ocean_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile standalone OceanCrossing.kos, OceanCrossingBlocks16.kos, OceanCrossingChunks128.kos."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "WFZ_SCZ.kos",
        s2_dir / "mappings" / "16x16" / "WFZ_SCZ.kos",
        s2_dir / "mappings" / "128x128" / "WFZ_SCZ.kos",
        [s2_dir / "level" / "layout" / "SCZ.kos"],
        max_tiles=0x36E,
    )

    bg_canvas = _build_ocean_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, OCEAN_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_link_raft(z2: bytes) -> tuple[bytes, str, bytes, str, list[list[int]]]:
    """Reskin ArtNem_Tornado + ArtNem_TornadoThruster into Link's Wooden Raft + Sea Foam Wake."""
    # Compose a crisp 96x40 Link's Raft canvas (12x5 tiles = 60 tiles <= 79):
    # - Wooden log deck across y = 20..35 (Barba stands cleanly at y ~ 0..19)
    # - Crimson-gold Hyrulean sail & mast at left stern (x = 8..31, y = 0..23)
    # - Tiny Link captain silhouette at stern (x = 24..39, y = 4..19) from Bank 0!
    rw, rh = 96, 40
    raft = [[P_TRANS] * rw for _ in range(rh)]

    # Sail mast (x = 18..19, y = 2..22) and billowing Hyrulean sail (x = 4..18, y = 3..18)
    for y in range(2, 23):
        raft[y][18] = P_BLACK
        raft[y][19] = P_GOLD
        raft[y][20] = P_BLACK
    for y in range(3, 19):
        curve = 0 if 6 <= y <= 15 else 2
        for x in range(4 + curve, 18):
            if x == 4 + curve or y in (3, 18):
                raft[y][x] = P_BLACK
            elif 8 <= y <= 13 and 8 <= x <= 14:
                raft[y][x] = P_GOLD  # Triforce crest on sail
            else:
                raft[y][x] = P_WHITE if x < 11 else P_CREAM

    # Link pilot at stern (x = 24..39, y = 4..19) from z2.nes Bank 0 0x00/0x02 flipped right
    link_nes = z2_sprite_2x1(z2, 0, 0x00, 0x02, flip_h=True)
    link_gen = outline_and_map(link_nes, {1: P_BLUE_BRIGHT, 2: P_CREAM, 3: P_TAN}, shade_map={1: P_BLUE_DARK})
    for y in range(16):
        for x in range(16):
            if link_gen[y][x] != P_TRANS:
                raft[4 + y][22 + x] = link_gen[y][x]

    # Wooden log raft deck (x = 6..90, y = 20..35) using Bank 14 raft log pattern + lashings
    for y in range(20, 36):
        for x in range(6, 91):
            is_border = y in (20, 35) or x in (6, 90)
            if is_border:
                raft[y][x] = P_BLACK
            elif y in (25, 30):
                raft[y][x] = P_DARK_RED  # Log seam
            elif x in (18, 19, 44, 45, 70, 71):
                raft[y][x] = P_GOLD if y % 2 == 0 else P_AMBER  # Rope lashings
            elif y <= 23:
                raft[y][x] = P_CREAM if (x % 6 == 0) else P_TAN
            else:
                raft[y][x] = P_TAN if (y % 2 == 0) else P_DARK_RED

    # Waterline keel shimmer (y = 36..39)
    for x in range(10, 88, 2):
        raft[36][x] = P_BLUE_BRIGHT
        raft[37][x + 1] = P_WHITE

    # Pack 96x40 as three 4x5 sprite pieces (20 tiles each = 60 tiles) + 2 animation ripple tiles = 62 tiles
    left_p = [row[0:32] for row in raft]
    mid_p = [row[32:64] for row in raft]
    right_p = [row[64:96] for row in raft]
    wake_a = [[P_TRANS] * 8 for _ in range(16)]
    wake_b = [[P_TRANS] * 8 for _ in range(16)]
    for y in range(4, 14):
        wake_a[y][2 + (y % 3)] = P_WHITE
        wake_a[y][5] = P_BLUE_LIGHT
        wake_b[y][1 + ((y + 1) % 3)] = P_BLUE_LIGHT
        wake_b[y][4] = P_WHITE

    raft_tiles = (
        grid_to_col_tiles(left_p)
        + grid_to_col_tiles(mid_p)
        + grid_to_col_tiles(right_p)
        + grid_to_col_tiles(wake_a)
        + grid_to_col_tiles(wake_b)
    )
    raft_nem = compress_nemesis(b"".join(raft_tiles))

    # Map_objB2_a (8 frames matching Tornado frame indices)
    frames_asm: list[str] = ["Map_objB2_a:\tmappingsTable"]
    for i in range(8):
        frames_asm.append(f"\tmappingsTableEntry.w\tMap_objB2_a_F{i}")
    frames_asm.append("")
    for i in range(8):
        wake_t = "$3C" if (i % 2 == 0) else "$3E"
        y_bob = 0 if (i < 4) else 2
        frames_asm.extend([
            f"Map_objB2_a_F{i}:\tspriteHeader",
            f"\tspritePiece\t-$48, {-12 + y_bob}, 4, 4, 0, 0, 0, 0, 0",
            f"\tspritePiece\t-$48, {20 + y_bob}, 4, 1, $10, 0, 0, 0, 0",
            f"\tspritePiece\t-$28, {-12 + y_bob}, 4, 4, $14, 0, 0, 0, 0",
            f"\tspritePiece\t-$28, {20 + y_bob}, 4, 1, $24, 0, 0, 0, 0",
            f"\tspritePiece\t-8, {-12 + y_bob}, 4, 4, $28, 0, 0, 0, 0",
            f"\tspritePiece\t-8, {20 + y_bob}, 4, 1, $38, 0, 0, 0, 0",
            f"\tspritePiece\t-$50, {12 + y_bob}, 1, 2, {wake_t}, 0, 0, 0, 0",
            f"Map_objB2_a_F{i}_End",
            "",
        ])
    frames_asm.append("\teven\n")

    # Thruster wake (16x16 x 2 frames = 8 tiles <= 26)
    splash0 = [[P_TRANS] * 16 for _ in range(16)]
    splash1 = [[P_TRANS] * 16 for _ in range(16)]
    for y in range(4, 12):
        for x in range(2, 14):
            if (x + y) % 3 == 0:
                splash0[y][x] = P_WHITE
                splash1[y][15 - x] = P_BLUE_LIGHT
            elif (x * y) % 5 == 0:
                splash0[y][x] = P_BLUE_BRIGHT
                splash1[y][15 - x] = P_WHITE
    thruster_nem = compress_nemesis(b"".join(grid_to_col_tiles(splash0) + grid_to_col_tiles(splash1)))
    thruster_asm = """Map_objB2_b:\tmappingsTable
\tmappingsTableEntry.w\tMap_objB2_b_F0
\tmappingsTableEntry.w\tMap_objB2_b_F1
\tmappingsTableEntry.w\tMap_objB2_b_F0
\tmappingsTableEntry.w\tMap_objB2_b_F1

Map_objB2_b_F0:\tspriteHeader
\tspritePiece\t-$10, -8, 2, 2, 0, 0, 0, 0, 0
Map_objB2_b_F0_End

Map_objB2_b_F1:\tspriteHeader
\tspritePiece\t-$10, -8, 2, 2, 4, 0, 0, 0, 0
Map_objB2_b_F1_End

\teven
"""
    return raft_nem, "\n".join(frames_asm), thruster_nem, thruster_asm, raft


def _build_ocean_enemies(z2: bytes) -> tuple[bytes, str, bytes, str, bytes, str, list[list[int]], list[list[int]], list[list[int]]]:
    """Build Sea Octorok (Obj9A), Flying Tektite (Obj99), and Winged Moa (ObjAC)."""
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}

    # 1. Turtloid (Obj9A) -> Sea Octorok (Bank 4 0xCA mirrored) + rock shot
    oct_half = z2_pair(z2, 4, 0xCA)
    oct_nes = [r + r[::-1] for r in oct_half]
    oct_nes_b = [oct_nes[0]] + oct_nes[:15]
    tf0 = pad_canvas(outline_and_map(resize_nearest(oct_nes, 24, 24), cmap, shade_map=shade), 32, 24)
    tf1 = pad_canvas(outline_and_map(resize_nearest(oct_nes_b, 24, 24), cmap, shade_map=shade), 32, 24)
    shot = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            shot[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED
    turt_tiles = grid_to_col_tiles(tf0) + grid_to_col_tiles(tf1) + [encode_8x8_tile(shot)]
    turt_asm = """Map_obj9C:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj9C_F0
\tmappingsTableEntry.w\tMap_obj9C_F1
\tmappingsTableEntry.w\tMap_obj9C_F0
\tmappingsTableEntry.w\tMap_obj9C_F1
\tmappingsTableEntry.w\tMap_obj9C_Shot
\tmappingsTableEntry.w\tMap_obj9C_Shot
\tmappingsTableEntry.w\tMap_obj9C_Shot
\tmappingsTableEntry.w\tMap_obj9C_Shot
\tmappingsTableEntry.w\tMap_obj9C_Shot
\tmappingsTableEntry.w\tMap_obj9C_Shot

Map_obj9C_F0:\tspriteHeader
\tspritePiece\t-$10, -$C, 4, 3, 0, 0, 0, 0, 0
Map_obj9C_F0_End

Map_obj9C_F1:\tspriteHeader
\tspritePiece\t-$10, -$C, 4, 3, $C, 0, 0, 0, 0
Map_obj9C_F1_End

Map_obj9C_Shot:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $18, 0, 0, 0, 0
Map_obj9C_Shot_End

\teven
"""

    # 2. Nebula (Obj99) -> Flying Tektite (Bank 18 0xBA/0xBC)
    tek0 = z2_sprite_2x1(z2, 18, 0xBA, 0xBC)
    tek1 = [tek0[0]] + tek0[:11] + tek0[12:]
    nf0 = pad_canvas(outline_and_map(resize_nearest(tek0, 22, 16), cmap, shade_map=shade), 24, 16)
    nf1 = pad_canvas(outline_and_map(resize_nearest(tek1, 22, 16), cmap, shade_map=shade), 24, 16)
    neb_tiles = grid_to_col_tiles(nf0) + grid_to_col_tiles(nf1) + [encode_8x8_tile(shot)]
    neb_asm = """Map_obj99:\tmappingsTable
\tmappingsTableEntry.w\tMap_obj99_F0
\tmappingsTableEntry.w\tMap_obj99_F1
\tmappingsTableEntry.w\tMap_obj99_F0
\tmappingsTableEntry.w\tMap_obj99_F1
\tmappingsTableEntry.w\tMap_obj99_Shot

Map_obj99_F0:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 0, 0, 0, 0, 0
Map_obj99_F0_End

Map_obj99_F1:\tspriteHeader
\tspritePiece\t-$C, -8, 3, 2, 6, 0, 0, 0, 0
Map_obj99_F1_End

Map_obj99_Shot:\tspriteHeader
\tspritePiece\t-4, -4, 1, 1, $C, 0, 0, 0, 0
Map_obj99_Shot_End

\teven
"""

    # 3. Balkrie (ObjAC, shared by SCZ & WFZ) -> Winged Moa (Bank 18 0xB6/0xB8)
    m0 = z2_sprite_2x1(z2, 18, 0xB6, 0xB8)
    m1 = [m0[y][:8] + m0[(y + 1) % 16][8:] for y in range(16)]
    bf0 = pad_canvas(outline_and_map(resize_nearest(m0, 24, 16), cmap, shade_map=shade), 32, 16)
    bf1 = pad_canvas(outline_and_map(resize_nearest(m1, 24, 16), cmap, shade_map=shade), 32, 16)
    balk_tiles = grid_to_col_tiles(bf0) + grid_to_col_tiles(bf1)
    balk_asm = """Map_objAC:\tmappingsTable
\tmappingsTableEntry.w\tMap_objAC_F0
\tmappingsTableEntry.w\tMap_objAC_F1

Map_objAC_F0:\tspriteHeader
\tspritePiece\t-$10, -8, 4, 2, 0, 0, 0, 0, 1
Map_objAC_F0_End

Map_objAC_F1:\tspriteHeader
\tspritePiece\t-$10, -8, 4, 2, 8, 0, 0, 0, 1
Map_objAC_F1_End

\teven
"""
    return (
        compress_nemesis(b"".join(turt_tiles)), turt_asm,
        compress_nemesis(b"".join(neb_tiles)), neb_asm,
        compress_nemesis(b"".join(balk_tiles)), balk_asm,
        tf0, nf0, bf0,
    )


def compile_ocean_crossing(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 9 (OCEAN CROSSING) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pal_main = _build_palettes()
    (out_dir / "Pal_OceanCrossing.bin").write_bytes(pal_main)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_ocean_level_assets(z2, s2_dir)
    (out_dir / "OceanCrossing.kos").write_bytes(art_kos)
    (out_dir / "OceanCrossingBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "OceanCrossingChunks128.kos").write_bytes(bm128_kos)

    raft_nem, raft_asm, wake_nem, wake_asm, raft_grid = _build_link_raft(z2)
    (out_dir / "ArtNem_LinkRaft.nem").write_bytes(raft_nem)
    (out_dir / "Map_LinkRaft.asm").write_text(raft_asm, encoding="ascii")
    (out_dir / "ArtNem_RaftWake.nem").write_bytes(wake_nem)
    (out_dir / "Map_RaftWake.asm").write_text(wake_asm, encoding="ascii")

    turt_nem, turt_asm, neb_nem, neb_asm, balk_nem, balk_asm, tf0, nf0, bf0 = _build_ocean_enemies(z2)
    (out_dir / "ArtNem_SeaOctorok.nem").write_bytes(turt_nem)
    (out_dir / "Map_SeaOctorok.asm").write_text(turt_asm, encoding="ascii")
    (out_dir / "ArtNem_SkyTektite.nem").write_bytes(neb_nem)
    (out_dir / "Map_SkyTektite.asm").write_text(neb_asm, encoding="ascii")
    (out_dir / "ArtNem_WingedMoa.nem").write_bytes(balk_nem)
    (out_dir / "Map_WingedMoa.asm").write_text(balk_asm, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_ocean_bg_canvas(z2)
        write_zone_preview(preview_path, pal_main, bg_canvas, [raft_grid, tf0, nf0, bf0], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
    }
