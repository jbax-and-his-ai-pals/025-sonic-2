"""Generate Zelda II enemy-drop loot (P-Bags, Magic Jars, Fairies, 1-Up Dolls, Keys)
and the end-of-level Palace Treasure Vault (replacing Egg Prison) for Barba Sonic 2.

All base Zelda II item pixels are extracted at build time from ``roms/z2.nes``
(CHR bank 0). Loot items target Sonic 2's ``Obj28_MapUnc_11E1C`` (16-tile layout:
16x32 pop-out frame at tiles 0..7, 16x16 bounce A at 8..11, 16x16 bounce B at 12..15)
using Palette Line 0 (Pal_SonicTails).

The Palace Treasure Vault targets ``Obj3E_MapUnc_3F436`` (49 tiles) using
Palette Line 1 (level palette).
"""
from __future__ import annotations

from pathlib import Path

from barba_art import (
    GENESIS_PAL0_RGB,
    P_AMBER,
    P_BLACK,
    P_CREAM,
    P_DARK_RED,
    P_GOLD,
    P_RED,
    P_TAN,
    P_TRANS,
    P_WHITE,
)
from barba_endoflevel import _write_png
from sonic_codecs import compress_nemesis
from z2_common import (
    grid_to_col_tiles,
    outline_and_map,
    pad_canvas,
    z2_pair,
)

# Palette Line 0 blues (from Pal_SonicTails)
P_DARK_BLUE = 2
P_MID_BLUE = 3
P_BRIGHT_BLUE = 4
P_LIGHT_BLUE = 5

# Palette Line 1 colors for Palace Vault (consistent across Barba levels)
V_TRANS = 0
V_BLACK = 1
V_DARK_BLUE = 2
V_MID_BLUE = 3
V_BRIGHT_BLUE = 4
V_DEEP_BLUE = 5
V_WHITE = 6
V_LIGHT_STONE = 7
V_DARK_STONE = 8
V_DARK_GREEN = 9
V_BRIGHT_GREEN = 10
V_GOLD = 12
V_DARK_GOLD = 13

PAL1_PREVIEW_RGB = {
    0: (32, 36, 44, 255),
    1: (0, 0, 0, 255),
    2: (0, 36, 180, 255),
    3: (36, 108, 216, 255),
    4: (108, 180, 252, 255),
    5: (0, 36, 72, 255),
    6: (252, 252, 252, 255),
    7: (180, 180, 180, 255),
    8: (144, 144, 144, 255),
    9: (0, 144, 0, 255),
    10: (36, 252, 36, 255),
    11: (108, 144, 252, 255),
    12: (252, 216, 0, 255),
    13: (144, 108, 0, 255),
    14: (144, 180, 252, 255),
    15: (180, 216, 252, 255),
}

# Tiny 3x5 pixel digits/letters for pop-out XP/item tags above the item
TINY_GLYPHS = {
    "0": ["111", "1.1", "1.1", "1.1", "111"],
    "1": [".1.", "11.", ".1.", ".1.", "111"],
    "2": ["111", "..1", "111", "1..", "111"],
    "5": ["111", "1..", "111", "..1", "111"],
    "M": ["1.1", "111", "111", "1.1", "1.1"],
    "P": ["111", "1.1", "111", "1..", "1.."],
    "U": ["1.1", "1.1", "1.1", "1.1", "111"],
    "+": ["...", ".1.", "111", ".1.", "..."],
}


def _stamp_text(
    canvas: list[list[int]],
    text: str,
    x0: int,
    y0: int,
    fg: int,
    outline: int = P_BLACK,
) -> None:
    """Stamp tiny 3x5 outlined glyphs onto a 16x32 Genesis palette canvas."""
    h, w = len(canvas), len(canvas[0])
    # First pass: 1px outline around glyph pixels
    for idx, ch in enumerate(text):
        glyph = TINY_GLYPHS.get(ch)
        if not glyph:
            continue
        gx = x0 + idx * 4
        for py, row in enumerate(glyph):
            for px, c in enumerate(row):
                if c == "1":
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            nx, ny = gx + px + dx, y0 + py + dy
                            if 0 <= nx < w and 0 <= ny < h and canvas[ny][nx] == P_TRANS:
                                canvas[ny][nx] = outline
    # Second pass: foreground pixels
    for idx, ch in enumerate(text):
        glyph = TINY_GLYPHS.get(ch)
        if not glyph:
            continue
        gx = x0 + idx * 4
        for py, row in enumerate(glyph):
            for px, c in enumerate(row):
                if c == "1":
                    nx, ny = gx + px, y0 + py
                    if 0 <= nx < w and 0 <= ny < h:
                        canvas[ny][nx] = fg


def _stamp_sparkle(canvas: list[list[int]], cx: int, cy: int, color: int = P_WHITE) -> None:
    for dx, dy in ((0, -2), (0, -1), (-2, 0), (-1, 0), (1, 0), (2, 0), (0, 1), (0, 2)):
        nx, ny = cx + dx, cy + dy
        if 0 <= nx < len(canvas[0]) and 0 <= ny < len(canvas):
            canvas[ny][nx] = color
    canvas[cy][cx] = P_GOLD


def _shift_grid(grid: list[list[int]], dy: int = 0, dx: int = 0) -> list[list[int]]:
    h, w = len(grid), len(grid[0])
    out = [[P_TRANS] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            ny, nx = y + dy, x + dx
            if 0 <= ny < h and 0 <= nx < w:
                out[ny][nx] = grid[y][x]
    return out


def _compose_loot_nem(
    pop_16x32: list[list[int]],
    bounce_a_16x16: list[list[int]],
    bounce_b_16x16: list[list[int]],
) -> bytes:
    """Pack 16 tiles (8 + 4 + 4) matching Obj28_MapUnc_11E1C and compress with Nemesis."""
    tiles = (
        grid_to_col_tiles(pop_16x32)
        + grid_to_col_tiles(bounce_a_16x16)
        + grid_to_col_tiles(bounce_b_16x16)
    )
    assert len(tiles) == 16
    return compress_nemesis(b"".join(tiles))


def _build_pbag_frames(z2: bytes) -> tuple[list[list[int]], list[list[int]], list[list[int]]]:
    raw = z2_pair(z2, 0, 0x72)
    mapped = outline_and_map(
        raw,
        {1: P_TAN, 2: P_AMBER, 3: P_GOLD},
        shade_map={2: P_TAN, 3: P_AMBER},
    )
    frame_a = pad_canvas(mapped, 16, 16, anchor="bottom")
    frame_b = _shift_grid(frame_a, dy=-1)
    frame_b[6][7] = P_WHITE
    pop = pad_canvas(frame_a, 16, 32, anchor="bottom")
    _stamp_text(pop, "200", 2, 4, P_WHITE)
    _stamp_sparkle(pop, 13, 13, P_WHITE)
    return pop, frame_a, frame_b


def _build_magic_jar_frames(
    z2: bytes, *, red: bool
) -> tuple[list[list[int]], list[list[int]], list[list[int]]]:
    raw = z2_pair(z2, 0, 0x8A)
    if red:
        cmap = {1: P_DARK_RED, 2: P_RED, 3: P_WHITE}
        shade = {2: P_DARK_RED}
        tag_fg = P_GOLD
    else:
        cmap = {1: P_DARK_BLUE, 2: P_MID_BLUE, 3: P_WHITE}
        shade = {2: P_DARK_BLUE}
        tag_fg = P_LIGHT_BLUE
    mapped = outline_and_map(raw, cmap, shade_map=shade)
    frame_a = pad_canvas(mapped, 16, 16, anchor="bottom")
    frame_b = _shift_grid(frame_a, dy=-1)
    frame_b[9][7] = P_WHITE
    pop = pad_canvas(frame_a, 16, 32, anchor="bottom")
    _stamp_text(pop, "+MP", 2, 4, tag_fg)
    return pop, frame_a, frame_b


def _build_fairy_frames(z2: bytes) -> tuple[list[list[int]], list[list[int]], list[list[int]]]:
    raw_up = z2_pair(z2, 0, 0x68)
    raw_dn = z2_pair(z2, 0, 0x6A)
    cmap = {1: P_CREAM, 2: P_RED, 3: P_WHITE}
    shade = {1: P_TAN, 2: P_DARK_RED}
    frame_a = pad_canvas(outline_and_map(raw_up, cmap, shade_map=shade), 16, 16, anchor="bottom")
    frame_b = pad_canvas(outline_and_map(raw_dn, cmap, shade_map=shade), 16, 16, anchor="bottom")
    pop = pad_canvas(frame_a, 16, 32, anchor="bottom")
    _stamp_sparkle(pop, 3, 6, P_WHITE)
    _stamp_sparkle(pop, 12, 9, P_GOLD)
    return pop, frame_a, frame_b


def _build_doll_frames(z2: bytes) -> tuple[list[list[int]], list[list[int]], list[list[int]]]:
    raw = z2_pair(z2, 0, 0xA8)
    mapped = outline_and_map(
        raw,
        {1: P_AMBER, 2: P_CREAM, 3: P_GOLD},
        shade_map={1: P_TAN, 3: P_AMBER},
    )
    frame_a = pad_canvas(mapped, 16, 16, anchor="bottom")
    frame_b = _shift_grid(frame_a, dy=-1)
    pop = pad_canvas(frame_a, 16, 32, anchor="bottom")
    _stamp_text(pop, "1UP", 2, 4, P_GOLD)
    return pop, frame_a, frame_b


def _build_key_frames(z2: bytes) -> tuple[list[list[int]], list[list[int]], list[list[int]]]:
    raw = z2_pair(z2, 0, 0x66)
    mapped = outline_and_map(
        raw,
        {1: P_AMBER, 2: P_GOLD, 3: P_WHITE},
        shade_map={1: P_TAN, 2: P_AMBER},
    )
    frame_a = pad_canvas(mapped, 16, 16, anchor="bottom")
    frame_b = _shift_grid(frame_a, dy=-1)
    frame_b[4][7] = P_WHITE
    pop = pad_canvas(frame_a, 16, 32, anchor="bottom")
    _stamp_sparkle(pop, 12, 7, P_WHITE)
    _stamp_sparkle(pop, 3, 11, P_GOLD)
    return pop, frame_a, frame_b


def _draw_stone_brick_pattern(
    w: int, h: int, *, gold_trim_top: bool = False, gold_trim_bottom: bool = False
) -> list[list[int]]:
    """Build a Zelda II Palace stone brick grid in Palette Line 1."""
    grid = [[V_LIGHT_STONE] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if y == 0 or y == h - 1 or x == 0:
                grid[y][x] = V_BLACK
            elif y % 8 == 0:
                grid[y][x] = V_BLACK
            elif (x + (4 if (y // 8) % 2 else 0)) % 8 == 0:
                grid[y][x] = V_DARK_STONE
            elif y % 8 == 1 or x == 1:
                grid[y][x] = V_WHITE if (x + y) % 5 == 0 else V_LIGHT_STONE
            elif y % 8 == 7:
                grid[y][x] = V_DARK_STONE
    if gold_trim_top and h >= 4:
        for x in range(1, w):
            grid[1][x] = V_GOLD
            grid[2][x] = V_DARK_GOLD
            grid[3][x] = V_BLACK
    if gold_trim_bottom and h >= 4:
        for x in range(1, w):
            grid[h - 3][x] = V_GOLD
            grid[h - 2][x] = V_DARK_GOLD
            grid[h - 1][x] = V_BLACK
    return grid


def _build_palace_vault_tiles() -> tuple[bytes, dict[str, list[list[int]]]]:
    """Build 49 tiles (0x31) for ArtNem_PalaceVault matching Obj3E_MapUnc_3F436."""
    # 1. Top Dome (4x2 = 32x16, tiles 0..7, mirrored right half)
    dome = [[V_TRANS] * 32 for _ in range(16)]
    for y in range(16):
        # Arch curve on left edge (x_start tapers from 12 down to 0)
        x_start = max(0, 10 - y)
        for x in range(x_start, 32):
            if y == 0 or x == x_start:
                dome[y][x] = V_BLACK
            elif y in (1, 2) or x == x_start + 1:
                dome[y][x] = V_GOLD
            elif y == 3:
                dome[y][x] = V_DARK_GOLD
            elif y == 15:
                dome[y][x] = V_BLACK
            elif y in (13, 14):
                dome[y][x] = V_DARK_GOLD
            elif (x + y) % 6 == 0:
                dome[y][x] = V_DARK_STONE
            else:
                dome[y][x] = V_LIGHT_STONE
    # Carve half-Triforce crest on right edge (x = 24..31, y = 4..12) so mirroring makes full Triforce
    for ty in range(9):
        half_w = (ty // 2) + 1
        for tx in range(32 - half_w, 32):
            dome[4 + ty][tx] = V_GOLD if ty < 7 else V_DARK_GOLD
            if tx == 32 - half_w:
                dome[4 + ty][tx] = V_BLACK

    # 2. Side Pillars & Crystal Energy Bars (3x3 = 24x24, tiles 8..16, mirrored right half)
    sides = [[V_TRANS] * 24 for _ in range(24)]
    for y in range(24):
        for x in range(24):
            if x == 0:
                sides[y][x] = V_BLACK
            elif x < 8:
                # Stone pillar column
                if y % 8 == 0:
                    sides[y][x] = V_BLACK
                elif x == 1:
                    sides[y][x] = V_WHITE
                elif x == 7:
                    sides[y][x] = V_BLACK
                else:
                    sides[y][x] = V_LIGHT_STONE if y % 8 < 5 else V_DARK_STONE
            else:
                # Glowing Emerald/Blue Palace Barrier
                if y in (0, 23):
                    sides[y][x] = V_BLACK
                elif x % 6 == 0:
                    sides[y][x] = V_DARK_GREEN
                elif (x + y) % 4 == 0:
                    sides[y][x] = V_WHITE
                elif (x + y) % 2 == 0:
                    sides[y][x] = V_BRIGHT_GREEN
                else:
                    sides[y][x] = V_MID_BLUE

    # 3. Center Sealed Emblem (2x3 = 16x24, tiles $11..$16)
    center_sealed = [[V_DEEP_BLUE] * 16 for _ in range(24)]
    for y in range(24):
        for x in range(16):
            if x in (0, 15) or y in (0, 23):
                center_sealed[y][x] = V_BLACK
            elif x in (1, 14) or y in (1, 22):
                center_sealed[y][x] = V_GOLD
    # Golden Crystal/Keyhole in center
    for y in range(5, 19):
        dist = abs(y - 11)
        half = max(1, 5 - dist // 2)
        for x in range(8 - half, 8 + half):
            center_sealed[y][x] = V_WHITE if (x == 7 and y < 11) else (V_GOLD if y < 14 else V_DARK_GOLD)

    # 4. Base Pedestal (4x3 = 32x24, tiles $17..$22, mirrored right half)
    base = _draw_stone_brick_pattern(32, 24, gold_trim_top=True, gold_trim_bottom=True)

    # 5. Open Vault Interior (2x3 = 16x24, tiles $23..$28)
    center_open = [[V_BLACK] * 16 for _ in range(24)]
    for y in range(24):
        center_open[y][0] = V_DARK_GOLD
        center_open[y][15] = V_DARK_GOLD
        if 3 <= y <= 20:
            center_open[y][1] = V_DEEP_BLUE
            center_open[y][14] = V_DEEP_BLUE

    # 6. Top Switch Button (2x2 = 16x16, tiles $29..$2C, mirrored right half)
    switch = [[V_TRANS] * 16 for _ in range(16)]
    for y in range(2, 16):
        x0 = 4 if y < 5 else 2
        for x in range(x0, 16):
            if y == 2 or x == x0:
                switch[y][x] = V_BLACK
            elif y in (3, 4):
                switch[y][x] = V_GOLD
            elif y in (5, 6):
                switch[y][x] = V_BRIGHT_GREEN
            elif y < 14:
                switch[y][x] = V_DARK_GOLD if x < 5 else V_GOLD
            else:
                switch[y][x] = V_BLACK

    # 7. Sparkle / Crystal Burst (2x2 = 16x16, tiles $2D..$30)
    sparkle = [[V_TRANS] * 16 for _ in range(16)]
    for i in range(2, 14):
        sparkle[7][i] = V_WHITE
        sparkle[8][i] = V_GOLD
        sparkle[i][7] = V_WHITE
        sparkle[i][8] = V_GOLD
    for d in range(3, 6):
        sparkle[8 - d][8 - d] = V_BRIGHT_GREEN
        sparkle[8 - d][8 + d] = V_BRIGHT_GREEN
        sparkle[8 + d][8 - d] = V_BRIGHT_GREEN
        sparkle[8 + d][8 + d] = V_BRIGHT_GREEN

    tiles = (
        grid_to_col_tiles(dome)
        + grid_to_col_tiles(sides)
        + grid_to_col_tiles(center_sealed)
        + grid_to_col_tiles(base)
        + grid_to_col_tiles(center_open)
        + grid_to_col_tiles(switch)
        + grid_to_col_tiles(sparkle)
    )
    assert len(tiles) == 49
    return compress_nemesis(b"".join(tiles)), {
        "dome": dome,
        "sides": sides,
        "center_sealed": center_sealed,
        "base": base,
        "switch": switch,
    }


def _render_preview(
    items: list[tuple[str, list[list[int]], list[list[int]], list[list[int]]]],
    vault_parts: dict[str, list[list[int]]],
    preview_path: Path,
) -> None:
    """Render a combined RGBA preview PNG of all 6 Zelda II loot items + Palace Vault."""
    w, h = 256, 136
    bg = (24, 28, 36, 255)
    canvas = [[bg] * w for _ in range(h)]

    def blit(grid: list[list[int]], pal: dict[int, tuple[int, int, int, int]], x0: int, y0: int, *, flip_h: bool = False) -> None:
        gh, gw = len(grid), len(grid[0])
        for y in range(gh):
            for x in range(gw):
                sx = (gw - 1 - x) if flip_h else x
                c = pal[grid[y][sx]]
                if grid[y][sx] != 0 and 0 <= y0 + y < h and 0 <= x0 + x < w:
                    canvas[y0 + y][x0 + x] = c

    # Left side: 6 loot items (pop-out 16x32 + bounce A 16x16 + bounce B 16x16)
    for idx, (_name, pop, fa, fb) in enumerate(items):
        col = idx % 3
        row = idx // 3
        bx = 8 + col * 52
        by = 8 + row * 62
        blit(pop, GENESIS_PAL0_RGB, bx, by)
        blit(fa, GENESIS_PAL0_RGB, bx + 18, by + 16)
        blit(fb, GENESIS_PAL0_RGB, bx + 34, by + 16)

    # Right side: assembled Palace Treasure Vault (64x64)
    vx, vy = 176, 36
    blit(vault_parts["switch"], PAL1_PREVIEW_RGB, vx + 16, vy - 12)
    blit(vault_parts["switch"], PAL1_PREVIEW_RGB, vx + 32, vy - 12, flip_h=True)
    blit(vault_parts["dome"], PAL1_PREVIEW_RGB, vx, vy)
    blit(vault_parts["dome"], PAL1_PREVIEW_RGB, vx + 32, vy, flip_h=True)
    blit(vault_parts["sides"], PAL1_PREVIEW_RGB, vx, vy + 16)
    blit(vault_parts["sides"], PAL1_PREVIEW_RGB, vx + 40, vy + 16, flip_h=True)
    blit(vault_parts["center_sealed"], PAL1_PREVIEW_RGB, vx + 24, vy + 16)
    blit(vault_parts["base"], PAL1_PREVIEW_RGB, vx, vy + 40)
    blit(vault_parts["base"], PAL1_PREVIEW_RGB, vx + 32, vy + 40, flip_h=True)

    _write_png(preview_path, w, h, canvas)


def compile_barba_loot(
    z2_path: Path,
    s2disasm_dir: Path,
    preview_path: Path | None = None,
) -> dict[str, object]:
    """Generate Zelda II loot .nem files and ArtNem_PalaceVault.nem into s2disasm/barba/."""
    z2 = z2_path.read_bytes()
    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)

    items_spec = [
        ("ArtNem_Z2PBag.nem", _build_pbag_frames(z2)),
        ("ArtNem_Z2BlueJar.nem", _build_magic_jar_frames(z2, red=False)),
        ("ArtNem_Z2RedJar.nem", _build_magic_jar_frames(z2, red=True)),
        ("ArtNem_Z2Fairy.nem", _build_fairy_frames(z2)),
        ("ArtNem_Z2Doll.nem", _build_doll_frames(z2)),
        ("ArtNem_Z2Key.nem", _build_key_frames(z2)),
    ]

    sizes: dict[str, int] = {}
    for fname, (pop, fa, fb) in items_spec:
        nem = _compose_loot_nem(pop, fa, fb)
        (barba_dir / fname).write_bytes(nem)
        sizes[fname] = len(nem)

    vault_nem, vault_parts = _build_palace_vault_tiles()
    (barba_dir / "ArtNem_PalaceVault.nem").write_bytes(vault_nem)
    sizes["ArtNem_PalaceVault.nem"] = len(vault_nem)

    if preview_path is not None:
        _render_preview(
            [(name, *frames) for name, frames in items_spec],
            vault_parts,
            preview_path,
        )

    return {
        "items": len(items_spec),
        "palace_vault_bytes": len(vault_nem),
        "files": sizes,
    }
