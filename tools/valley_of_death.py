"""Compile Zone 10: VALLEY OF DEATH (WFZ replacement) from literal Zelda II assets in roms/z2.nes."""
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

# Dark storm-crimson twilight sky over the Valley of Death
VALLEY_SKY_BGR = 0x0202

# WFZ BG chunks:
# Row 0 (y=0..127): distant Great Palace / Valley battlements (0x9E, 0x9D, 0x9F, 0x60, 0xDB, 0x55)
# Row 1 (y=128..255): valley cliff base (0xAE, 0xAD, 0xAF, 0xB5, 0x51)
# Row 2 (y=256..383): repeating storm clouds & abyssal crags (0x1F, 0x25, 0x50)
VALLEY_BG_CHUNKS: dict[tuple[int, int], int] = {
    (0, 0): 0x9E, (0, 1): 0x9D, (0, 2): 0x9F, (0, 3): 0x60, (0, 4): 0xDB, (0, 5): 0x55,
    (1, 0): 0xAE, (1, 1): 0xAD, (1, 2): 0xAF, (1, 3): 0xB5, (1, 4): 0x51,
    (2, 0): 0x1F, (2, 1): 0x25, (2, 2): 0x50,
}


def _build_palettes() -> dict[str, bytes]:
    """Build Valley of Death palette (96B) and 4 fire/hazard palette cycles."""
    # Line 1: HUD + dark crimson battlement steel & embers
    pal1 = [
        VALLEY_SKY_BGR, 0x0000, 0x0006, 0x0228, 0x044A, 0x0004, 0x0EEE, 0x0AAA,
        0x0888, 0x0444, 0x0666, 0x0008, 0x00EE, 0x0088, 0x00AE, 0x004E,
    ]
    # Line 2: BG distant storm clouds & Great Palace silhouette; idx 7..10, 14..15 cycled by PalCycle_WFZ
    pal2 = [
        VALLEY_SKY_BGR, 0x0000, 0x0204, 0x0426, 0x0648, 0x086A, 0x0004, 0x002C,
        0x006E, 0x00AE, 0x02EE, 0x0026, 0x0224, 0x0446, 0x004A, 0x008E,
    ]
    # Line 3: FG Valley of Death obsidian & crimson stone battlements (2..10) + glowing fire trim (11..15)
    pal3 = [
        VALLEY_SKY_BGR, 0x0000, 0x0004, 0x0226, 0x0428, 0x064A, 0x0222, 0x0444,
        0x0666, 0x0888, 0x0026, 0x004A, 0x008E, 0x00CE, 0x02EE, 0x0008,
    ]
    pal_main = struct.pack(">48H", *(pal1 + pal2 + pal3))

    # CyclingPal_WFZFire (32B = 4 frames x 4 words -> Line 2 idx 7..10)
    fire_cyc = struct.pack(
        ">16H",
        0x002C, 0x006E, 0x00AE, 0x02EE,
        0x006E, 0x00AE, 0x02EE, 0x006E,
        0x00AE, 0x02EE, 0x006E, 0x002C,
        0x006E, 0x00AE, 0x006E, 0x002C,
    )
    # CyclingPal_WFZBelt (32B = 4 frames x 4 words)
    belt_cyc = struct.pack(
        ">16H",
        0x0004, 0x0226, 0x0448, 0x0226,
        0x0226, 0x0448, 0x0226, 0x0004,
        0x0448, 0x0226, 0x0004, 0x0226,
        0x0226, 0x0004, 0x0226, 0x0448,
    )
    # CyclingPal_WFZ1 (34 words = 68B -> Line 2 idx 14)
    cyc1 = struct.pack(
        ">34H",
        *([0x0028, 0x004A, 0x006C, 0x008E, 0x00AE, 0x008E, 0x006C, 0x004A, 0x0028, 0x0006, 0x0028] * 3 + [0x004A])
    )
    # CyclingPal_WFZ2 (12 words = 24B -> Line 2 idx 15)
    cyc2 = struct.pack(">12H", 0x004A, 0x008E, 0x02CE, 0x04EE, 0x02CE, 0x008E, 0x004A, 0x0028, 0x004A, 0x008E, 0x004A, 0x0028)
    return {
        "Pal_ValleyOfDeath.bin": pal_main,
        "ValleyFireCycle.bin": fire_cyc,
        "ValleyBeltCycle.bin": belt_cyc,
        "ValleyCycle1.bin": cyc1,
        "ValleyCycle2.bin": cyc2,
    }


def _build_valley_bg_canvas(z2: bytes) -> list[list[tuple[int, int]]]:
    """Build tile-economical 768x384 Valley of Death BG from literal Zelda II Bank 21, 11, & 9 tiles."""
    w, h = 768, 384
    canvas: list[list[tuple[int, int]]] = [[(2, 0)] * w for _ in range(h)]

    def b7(tid: int) -> list[list[int]]:
        return z2_tile(z2, 7, tid)

    def b9(tid: int) -> list[list[int]]:
        return z2_tile(z2, 9, tid)

    def b11(tid: int) -> list[list[int]]:
        return z2_tile(z2, 11, tid)

    cloud_cm = {0: (2, 0), 1: (2, 2), 2: (2, 3), 3: (2, 4)}
    citadel_cm = {0: (2, 0), 1: (2, 1), 2: (2, 3), 3: (2, 5)}
    wall_cm = {0: (2, 2), 1: (2, 1), 2: (2, 3), 3: (2, 4)}
    rock_cm = {0: (2, 6), 1: (2, 1), 2: (2, 3), 3: (2, 4)}
    fire_cm = {0: (2, 1), 1: (2, 1), 2: (2, 8), 3: (2, 10)}

    t_bat = b7(0x54)
    t_brk = b7(0x42)
    t_pil = b7(0x68)
    t_win = b7(0x6C)
    t_rock = b11(0x64)

    # Row 0 (y = 0..127): Distant Great Palace battlements looming on cols 0..2 & craggy spire on cols 3..5
    for tx in range(48):
        blit_nes_tile(canvas, tx * 8, 56, t_bat, citadel_cm, wrap_x=False)
        for yy in range(64, 128, 8):
            src = t_pil if (tx % 8 == 2) else t_brk
            blit_nes_tile(canvas, tx * 8, yy, src, wall_cm, wrap_x=False)
    for wx in (40, 168, 296):
        blit_nes_tile(canvas, wx, 80, t_win, fire_cm, wrap_x=False)

    # Storm clouds in cols 3..5 (y = 24..72)
    for cx in (400, 544, 672):
        for dx, tid in ((0, 0xB3), (8, 0xB5), (16, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 32, b9(tid), cloud_cm, wrap_x=False)
            blit_nes_tile(canvas, cx + dx, 40, b9(tid + 1), cloud_cm, wrap_x=False)

    # Row 1 (y = 128..255): Valley of Death obsidian cliffs & battlements base
    for ty in range(16, 32):
        for tx in range(80):
            src = t_pil if (tx % 8 == 2) else t_rock
            blit_nes_tile(canvas, tx * 8, ty * 8, src, rock_cm, wrap_x=False)

    # Row 2 (y = 256..383): Dark storm clouds & crags for chunks 0x1F, 0x25, 0x50
    for cx in (16, 144, 272):
        for dx, tid in ((0, 0xB3), (8, 0xB5), (16, 0xB7)):
            blit_nes_tile(canvas, cx + dx, 288, b9(tid), cloud_cm, wrap_x=False)
            blit_nes_tile(canvas, cx + dx, 296, b9(tid + 1), cloud_cm, wrap_x=False)

    return canvas


def _build_valley_level_assets(z2: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, tuple[int, int]]:
    """Compile standalone ValleyOfDeath.kos, ValleyBlocks16.kos, ValleyChunks128.kos."""
    raw_tiles, bm16, bm128, fg_tiles, fg_blocks, tile_pool, block_pool = analyze_level_pools(
        s2_dir / "art" / "kosinski" / "WFZ_SCZ.kos",
        s2_dir / "mappings" / "16x16" / "WFZ_SCZ.kos",
        s2_dir / "mappings" / "128x128" / "WFZ_SCZ.kos",
        [s2_dir / "level" / "layout" / "WFZ.kos"],
        supp_art=(s2_dir / "art" / "kosinski" / "WFZ_Supp.kos", 0x307),
        max_tiles=0x379,
    )

    # Retexture WFZ FG hull & platform tiles into Valley of Death crimson-stone battlements
    bat_a = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 3, 1: 1, 2: 4, 3: 5})
    bat_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x43), {0: 3, 1: 1, 2: 4, 3: 6})
    bat_c = map_nes_tile_4bpp(z2_tile(z2, 11, 0x64), {0: 3, 1: 1, 2: 4, 3: 5})
    bat_d = map_nes_tile_4bpp(z2_tile(z2, 7, 0x45), {0: 3, 1: 1, 2: 4, 3: 5})
    bats = (bat_a, bat_b, bat_c, bat_d)
    for tid in [0x059, 0x0B2, 0x0C4, 0x0E4, 0x117, 0x11F, 0x149, 0x27D, 0x29F]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = bats[tid % 4]

    # Pal 1 dark ironwork & stone backing tiles
    iron_a = map_nes_tile_4bpp(z2_tile(z2, 7, 0x42), {0: 5, 1: 1, 2: 2, 3: 4})
    iron_b = map_nes_tile_4bpp(z2_tile(z2, 7, 0x75), {0: 5, 1: 1, 2: 3, 3: 4})
    for tid in [0x005, 0x00F, 0x011, 0x017, 0x01E, 0x025, 0x06E, 0x326]:
        if tid * 32 + 32 <= len(raw_tiles):
            raw_tiles[tid * 32 : (tid + 1) * 32] = iron_a if tid % 2 == 0 else iron_b

    bg_canvas = _build_valley_bg_canvas(z2)
    t_used, b_used = pack_bg_canvas_to_chunks(
        bg_canvas, raw_tiles, bm16, bm128, VALLEY_BG_CHUNKS, tile_pool, block_pool
    )

    return (
        compress_kosinski(bytes(raw_tiles)),
        compress_kosinski(bytes(bm16)),
        compress_kosinski(bytes(bm128)),
        (t_used, b_used),
    )


def _build_valley_wizzrobe(z2: bytes) -> tuple[bytes, str, list[list[int]]]:
    """Build Zelda II Wizzrobe Turret (Bank 18 $D0/$D2) for ObjAD/ObjB8 (Clucker, <= 26 tiles)."""
    cmap = {1: P_RED, 2: P_GOLD, 3: P_WHITE}
    shade = {1: P_DARK_RED, 2: P_AMBER}
    w0 = z2_sprite_2x1(z2, 18, 0xD0, 0xD2) + z2_sprite_2x1(z2, 18, 0xD4, 0xD6)
    wf = pad_canvas(outline_and_map(resize_nearest(w0, 26, 30), cmap, shade_map=shade), 32, 32, anchor="bottom")
    shot = [[P_TRANS] * 8 for _ in range(8)]
    for y in range(2, 6):
        for x in range(2, 6):
            shot[y][x] = P_WHITE if (x in (3, 4) and y in (3, 4)) else P_RED
    # 0..15: wf (4x4 = 16 tiles), 16: shot (1x1) -> 17 tiles (<= 26)
    tiles = grid_to_col_tiles(wf) + [encode_8x8_tile(shot)]
    asm_lines = ["Map_objAE:\tmappingsTable"]
    for i in range(22):
        lbl = "Map_objAD_Shot" if (13 <= i <= 20) else "Map_objAD_Wiz"
        asm_lines.append(f"\tmappingsTableEntry.w\t{lbl}")
    asm_lines.extend([
        "",
        "Map_objAD_Wiz:\tspriteHeader",
        "\tspritePiece\t-$10, -$10, 4, 4, 0, 0, 0, 0, 0",
        "Map_objAD_Wiz_End",
        "",
        "Map_objAD_Shot:\tspriteHeader",
        "\tspritePiece\t-4, -4, 1, 1, $10, 0, 0, 0, 0",
        "Map_objAD_Shot_End",
        "",
        "\teven",
        "",
    ])
    return compress_nemesis(b"".join(tiles)), "\n".join(asm_lines), wf


def compile_valley_of_death(z2_path: Path, s2_dir: Path, preview_path: Path | None = None) -> dict[str, object]:
    """Compile all Zone 10 (VALLEY OF DEATH) assets into s2disasm/barba/."""
    z2 = load_z2_rom(z2_path)
    out_dir = s2_dir / "barba"
    out_dir.mkdir(parents=True, exist_ok=True)

    pals = _build_palettes()
    for fname, blob in pals.items():
        (out_dir / fname).write_bytes(blob)

    art_kos, bm16_kos, bm128_kos, (bg_tiles_used, bg_blocks_used) = _build_valley_level_assets(z2, s2_dir)
    (out_dir / "ValleyOfDeath.kos").write_bytes(art_kos)
    (out_dir / "ValleyBlocks16.kos").write_bytes(bm16_kos)
    (out_dir / "ValleyChunks128.kos").write_bytes(bm128_kos)

    wiz_nem, wiz_asm, wf = _build_valley_wizzrobe(z2)
    (out_dir / "ArtNem_ValleyWizzrobe.nem").write_bytes(wiz_nem)
    (out_dir / "Map_ValleyWizzrobe.asm").write_text(wiz_asm, encoding="ascii")

    if preview_path is not None:
        bg_canvas = _build_valley_bg_canvas(z2)
        write_zone_preview(preview_path, pals["Pal_ValleyOfDeath.bin"], bg_canvas, [wf], bg_crop_h=200)

    return {
        "art_kos_bytes": len(art_kos),
        "bm16_kos_bytes": len(bm16_kos),
        "bm128_kos_bytes": len(bm128_kos),
        "bg_tiles_used": bg_tiles_used,
        "bg_blocks_used": bg_blocks_used,
    }
