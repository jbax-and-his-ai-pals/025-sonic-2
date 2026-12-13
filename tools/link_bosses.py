"""Compile Zelda II Link replacements for all Sonic 2 Robotnik bosses.

Replaces Robotnik across every zone boss:
- EHZ (Grass Encounter, Obj56): Green Tunic Link in Eggpod (Pal_Grass line 3) +
  clean metallic/ice-blue Eggpod cockpit mappings (barba/Map_obj56_c.asm).
- CPZ (Obj5D), ARZ (Obj89), MCZ (Obj57), CNZ (Obj51), MTZ (Obj54): Blue Mail
  Link in Eggpod (barba/ArtNem_Eggpod.nem, Pal_SonicTails line 0).
- HTZ (Obj52): Link peeking inside the lava-proof dome window (barba/ArtNem_HTZBoss.nem).
- OOZ (Obj55): Link peeking out of the submarine cockpit (barba/ArtNem_OOZBoss.nem).
- WFZ (ObjC5/ObjC6) & DEZ (ObjC6/ObjAF): Full-body Zelda II Link standing,
  laughing, and running (derived from z2.nes Bank 0) + DEZ window portrait.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from barba_art import GENESIS_PAL0_RGB, Z2_CHR_OFFSET, _decode_nes_tile, load_z2_rom
from barba_endoflevel import PAL_GRASS_3_RGB, PAL_GRASS_3_WORDS
from sonic_codecs import compress_nemesis, decompress_nemesis

# ---------------------------------------------------------------------------
# Palette mappings
# ---------------------------------------------------------------------------

# EHZ Green Link in Pal_Grass line 3 (matches LINK_PAL3_MAP in barba_endoflevel.py)
LINK_EHZ_PAL3 = {
    ".": 0,   # transparent
    "k": 2,   # black outline / pupil ($000)
    "d": 5,   # dark brown ($024)
    "h": 3,   # medium brown hair ($246)
    "s": 4,   # peach skin ($6AC)
    "w": 6,   # white ($EEE)
    "o": 7,   # orange-gold ($06E)
    "y": 10,  # bright gold ($4CE)
    "x": 1,   # deepest green ($020)
    "D": 11,  # dark green ($060)
    "g": 13,  # mid green ($080)
    "G": 14,  # bright green ($2C2)
    "L": 15,  # light green ($4E4)
    "R": 9,   # crimson eye iris ($00A)
}

# Non-EHZ bosses (Pal_SonicTails line 0): Blue Mail / Blue Ring Link
LINK_PAL0_BLUE = {
    ".": 0,   # transparent
    "k": 1,   # black outline / pupil ($000)
    "d": 9,   # dark charcoal/shadow ($444)
    "h": 11,  # brown hair/boots/belt ($46A)
    "s": 10,  # peach skin ($8AE)
    "w": 6,   # white ($EEE)
    "o": 15,  # amber ($08E)
    "y": 14,  # bright gold ($0AE)
    "x": 2,   # deep blue ($A22)
    "D": 2,   # dark blue ($A22)
    "g": 3,   # mid blue ($C42)
    "G": 4,   # bright blue ($E44)
    "L": 5,   # light blue ($E66)
    "R": 12,  # crimson eye iris ($00E)
}

# ---------------------------------------------------------------------------
# Zelda II ROM Link sprite extraction & Genesis cockpit composition
# ---------------------------------------------------------------------------


def _extract_z2_link_16x16(z2_rom: bytes, tid_l: int, tid_r: int) -> list[list[int]]:
    """Extract a 16x16 NES Link upper-body pose from z2.nes Bank 0 (facing LEFT)."""
    def pair(tid: int) -> list[list[int]]:
        return _decode_nes_tile(z2_rom[Z2_CHR_OFFSET + tid * 16 : Z2_CHR_OFFSET + (tid + 1) * 16]) + _decode_nes_tile(
            z2_rom[Z2_CHR_OFFSET + (tid + 1) * 16 : Z2_CHR_OFFSET + (tid + 2) * 16]
        )

    return [a + b for a, b in zip(pair(tid_l), pair(tid_r))]


def _render_z2_cockpit_pose(
    z2_rom: bytes,
    tid_l: int,
    tid_r: int,
    cmap: dict[str, int],
    *,
    width: int,
    x_off: int,
    y_shift: int = 0,
    mode: str = "normal",
    sword_up: bool = False,
    sword_flash: bool = False,
    eye_pos: tuple[int, int] | None = None,
) -> list[list[int]]:
    """Convert a z2.nes 16x16 Link pose into a Genesis palette grid with 1px outline."""
    nes = _extract_z2_link_16x16(z2_rom, tid_l, tid_r)
    buf = [[0] * 18 for _ in range(16)]
    for ny in range(16):
        ty = ny + y_shift
        if 0 <= ty < 16:
            for nx in range(16):
                buf[ty][nx + 1] = nes[ny][nx]

    grid = [[0] * width for _ in range(16)]
    for y in range(16):
        for x in range(18):
            v = buf[y][x]
            gx = x_off - 1 + x
            if not (0 <= gx < width):
                continue
            if v == 0:
                if any(
                    0 <= nx < 18 and 0 <= ny < 16 and buf[ny][nx] != 0
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    grid[y][gx] = cmap["k"]
            elif v == 1:
                if sword_up and x <= 5 and y <= 9:
                    grid[y][gx] = cmap["w"] if (sword_flash or x <= 2) else cmap["y"]
                elif not sword_up and x <= 3 and 4 <= y <= 14:
                    grid[y][gx] = cmap["y"] if x == 1 else cmap["d"]
                else:
                    is_top = y == 0 or buf[y - 1][x] == 0
                    is_bot = y == 15 or buf[y + 1][x] == 0 or (x > 0 and buf[y][x - 1] == 0 and y > 6)
                    if mode == "defeated":
                        grid[y][gx] = cmap["g"] if is_top else cmap["D"]
                    elif is_top:
                        grid[y][gx] = cmap["L"]
                    elif is_bot:
                        grid[y][gx] = cmap["D"]
                    else:
                        grid[y][gx] = cmap["G"]
            elif v == 2:
                if sword_up and x <= 4 and y >= 7:
                    grid[y][gx] = cmap["y"] if y == 8 else cmap["s"]
                elif mode == "defeated":
                    grid[y][gx] = cmap["h"]
                else:
                    grid[y][gx] = cmap["s"]
            elif v == 3:
                grid[y][gx] = cmap["d"] if mode == "defeated" else cmap["h"]

    if eye_pos is not None:
        nx, ny = eye_pos
        ex = x_off + nx
        ey = ny + y_shift
        if mode == "hit":
            for dy in (0, 1):
                if 0 <= ey + dy < 16:
                    if 0 <= ex < width:
                        grid[ey + dy][ex] = cmap["w"]
                    if 0 <= ex + 1 < width:
                        grid[ey + dy][ex + 1] = cmap["k"]
        else:
            for dy in (0, 1):
                if 0 <= ey + dy < 16:
                    if 0 <= ex < width:
                        grid[ey + dy][ex] = cmap["k"]
                    if 0 <= ex + 1 < width:
                        grid[ey + dy][ex + 1] = cmap["w"]
    return grid


# 6 Eggpod cockpit poses (normal1, normal2, laugh1, laugh2, hit, defeated) from z2.nes Bank 0
_EGGPOD_POSE_SPECS = [
    # (tid_l, tid_r, y_shift, mode, sword_up, sword_flash, eye_pos)
    (0x00, 0x02, 1, "normal",   False, False, (6, 5)),   # $30: Normal 1 (standing Link)
    (0x08, 0x0A, 0, "normal",   False, False, (5, 6)),   # $38: Normal 2 (leaning Link)
    (0x1C, 0x1E, 0, "normal",   True,  False, None),     # $40: Laugh 1 (sword raised)
    (0x1C, 0x1E, 1, "normal",   True,  True,  None),     # $48: Laugh 2 (bob + sword flash)
    (0x56, 0x58, 0, "hit",      False, False, (6, 11)),  # $50: When Hit (flinching)
    (0x14, 0x16, 0, "defeated", False, False, None),     # $58: Flying Off / Defeated
]

_OOZ_POSE_SPECS = [
    (0x00, 0x02, 1, "normal", False, False, (6, 5)),     # 0x7D: Normal 1
    (0x08, 0x0A, 0, "normal", False, False, (5, 6)),     # 0x83: Normal 2
    (0x56, 0x58, 0, "hit",    False, False, (6, 11)),    # 0x89: Hit / Shocked
    (0x1C, 0x1E, 0, "normal", True,  True,  None),       # 0x8F: Laugh / Taunt
]


def _extract_eggpod_rim_16x16(orig_raw: bytes, *, pal1_ehz: bool) -> list[list[int]]:
    """Extract the right-half curved Eggpod headrest rim & seat cushion from Eggpod.nem ($30..$37)."""
    full = [[0] * 32 for _ in range(16)]
    for cx in range(4):
        for cy in range(2):
            tp = _decode_tile(orig_raw[(0x30 + cx * 2 + cy) * 32 : (0x31 + cx * 2 + cy) * 32])
            for py in range(8):
                for px in range(8):
                    full[cy * 8 + py][cx * 8 + px] = tp[py][px]

    rim = [[0] * 16 for _ in range(16)]
    for y in range(16):
        for x in range(16):
            v = full[y][16 + x]
            if v in (1, 6, 7, 8, 9):
                rim[y][x] = v
            elif v in (0xE, 0xF):
                rim[y][x] = (12 if v == 0xE else 13) if pal1_ehz else v
            elif y >= 4 and x >= 4 and v in (0xC, 0xD):
                rim[y][x] = 1
    return rim


def _overlay_grid(bg: list[list[int]], fg: list[list[int]]) -> list[list[int]]:
    """Composite fg onto bg where fg != 0."""
    return [
        [f if f != 0 else b for b, f in zip(brow, frow)]
        for brow, frow in zip(bg, fg)
    ]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _decode_tile(raw32: bytes) -> list[list[int]]:
    return [
        [
            (raw32[y * 4 + x // 2] >> 4) if x % 2 == 0 else (raw32[y * 4 + x // 2] & 0xF)
            for x in range(8)
        ]
        for y in range(8)
    ]


def _encode_tile(grid8: list[list[int]]) -> bytes:
    buf = bytearray(32)
    for y in range(8):
        for x in range(0, 8, 2):
            buf[y * 4 + x // 2] = ((grid8[y][x] & 0xF) << 4) | (grid8[y][x + 1] & 0xF)
    return bytes(buf)


def _grid_to_col_tiles(grid: list[list[int]]) -> bytes:
    h, w = len(grid), len(grid[0])
    assert w % 8 == 0 and h % 8 == 0
    out = bytearray()
    for tx in range(w // 8):
        for ty in range(h // 8):
            sub = [grid[ty * 8 + py][tx * 8 : tx * 8 + 8] for py in range(8)]
            out.extend(_encode_tile(sub))
    return bytes(out)


def _write_png(path: Path, w: int, h: int, rows: list[list[tuple[int, int, int, int]]]) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + b"".join(bytes(px) for px in row) for row in rows)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _build_eggpod_variants(z2_rom: bytes, s2_dir: Path) -> tuple[bytes, bytes, bytes, bytes]:
    """Build ArtNem_EggpodEHZ.nem (Green Link) and ArtNem_Eggpod.nem (Blue Mail Link)."""
    orig_raw = decompress_nemesis((s2_dir / "art" / "nemesis" / "Eggpod.nem").read_bytes())
    assert len(orig_raw) == 0x60 * 32

    # Base 0x00..0x2F for standard Eggpod (CPZ/ARZ/MCZ/CNZ/MTZ)
    base_std = bytearray(orig_raw[: 0x30 * 32])

    # EHZ base 0x00..0x2F: keep hull/mount/headrest, recolor windshield red glint (12) -> ice blue (4),
    # and place the 2x2 Pal 1 inner headrest rim/seat cushion into tiles $2C..$2F (unused by Map_obj56_c).
    base_ehz = bytearray(orig_raw[: 0x30 * 32])
    for tid in range(0x28, 0x2C):
        grid = _decode_tile(bytes(base_ehz[tid * 32 : (tid + 1) * 32]))
        for y in range(8):
            for x in range(8):
                if grid[y][x] == 12:
                    grid[y][x] = 4
        base_ehz[tid * 32 : (tid + 1) * 32] = _encode_tile(grid)

    ehz_rim = _extract_eggpod_rim_16x16(orig_raw, pal1_ehz=True)
    base_ehz[0x2C * 32 : 0x30 * 32] = _grid_to_col_tiles(ehz_rim)

    std_rim = _extract_eggpod_rim_16x16(orig_raw, pal1_ehz=False)

    ehz_pilot = bytearray()
    std_pilot = bytearray()
    for tid_l, tid_r, y_shift, mode, sword_up, sword_flash, eye_pos in _EGGPOD_POSE_SPECS:
        ehz_grid = _render_z2_cockpit_pose(
            z2_rom, tid_l, tid_r, LINK_EHZ_PAL3,
            width=32, x_off=6, y_shift=y_shift, mode=mode,
            sword_up=sword_up, sword_flash=sword_flash, eye_pos=eye_pos,
        )
        ehz_pilot.extend(_grid_to_col_tiles(ehz_grid))

        std_link = _render_z2_cockpit_pose(
            z2_rom, tid_l, tid_r, LINK_PAL0_BLUE,
            width=32, x_off=6, y_shift=y_shift, mode=mode,
            sword_up=sword_up, sword_flash=sword_flash, eye_pos=eye_pos,
        )
        std_bg = [[0] * 16 + row for row in std_rim]
        std_pilot.extend(_grid_to_col_tiles(_overlay_grid(std_bg, std_link)))

    ehz_raw = bytes(base_ehz) + bytes(ehz_pilot)
    std_raw = bytes(base_std) + bytes(std_pilot)
    assert len(ehz_raw) == 0x60 * 32 and len(std_raw) == 0x60 * 32
    return compress_nemesis(ehz_raw), compress_nemesis(std_raw), ehz_raw, std_raw


def _map_obj56_c_asm() -> str:
    """EHZ Eggpod mappings: hull=Pal 1, windshield/headrest/hub/rim=Pal 1, Link=Pal 3."""
    top_frames = [
        ("Map_obj56_c_0030", "$30"),
        ("Map_obj56_c_0052", "$38"),
        ("Map_obj56_c_0074", "$40"),
        ("Map_obj56_c_0096", "$48"),
        ("Map_obj56_c_00B8", "$50"),
        ("Map_obj56_c_00DA", "$58"),
    ]
    lines = [
        "Map_obj56_c:\tmappingsTable",
        "\tmappingsTableEntry.w\tMap_obj56_c_000E",
    ]
    lines.extend(f"\tmappingsTableEntry.w\t{lbl}" for lbl, _ in top_frames)
    lines.extend([
        "",
        "Map_obj56_c_000E:\tspriteHeader",
        "\tspritePiece\t-$20, -8, 2, 2, 0, 0, 0, 0, 0",
        "\tspritePiece\t-$20, 8, 2, 2, 4, 0, 0, 0, 0",
        "\tspritePiece\t-$10, -8, 4, 4, 8, 0, 0, 0, 0",
        "\tspritePiece\t$10, -8, 2, 4, $18, 0, 0, 0, 0",
        "Map_obj56_c_000E_End",
        "",
    ])
    for lbl, tid in top_frames:
        lines.extend([
            f"{lbl}:\tspriteHeader",
            "\tspritePiece\t-$20, -$18, 2, 2, $28, 0, 0, 1, 0",
            f"\tspritePiece\t-$10, -$18, 4, 2, {tid}, 0, 0, 3, 0",
            "\tspritePiece\t0, -$18, 2, 2, $2C, 0, 0, 1, 0",
            "\tspritePiece\t$10, -$18, 2, 2, $24, 0, 0, 1, 0",
            "\tspritePiece\t2, -$28, 2, 2, $20, 0, 0, 1, 0",
            f"{lbl}_End",
            "",
        ])
    lines.append("\teven")
    lines.append("")
    return "\n".join(lines)


def _build_htz_boss(z2_rom: bytes, s2_dir: Path) -> tuple[bytes, bytes]:
    """Patch Robotnik's face inside the HTZ lava dome window with z2.nes Link."""
    orig_raw = bytearray(decompress_nemesis((s2_dir / "art" / "nemesis" / "HTZ boss.nem").read_bytes()))
    # Assemble 64x16 grid for tiles 0..15 ($60 left 4x2, $68 right 4x2)
    grid = [[0] * 64 for _ in range(16)]
    for base_t, x0 in ((0, 0), (8, 32)):
        for cx in range(4):
            for cy in range(2):
                tp = _decode_tile(bytes(orig_raw[(base_t + cx * 2 + cy) * 32 : (base_t + cx * 2 + cy + 1) * 32]))
                for py in range(8):
                    for px in range(8):
                        grid[cy * 8 + py][x0 + cx * 8 + px] = tp[py][px]

    pose = _render_z2_cockpit_pose(
        z2_rom, 0x00, 0x02, LINK_PAL0_BLUE,
        width=16, x_off=0, y_shift=0, eye_pos=(6, 5),
    )
    for dy in range(7):
        for dx in range(16):
            v = pose[1 + dy][dx]
            grid[2 + dy][18 + dx] = v if v != 0 else 1

    for base_t, x0 in ((0, 0), (8, 32)):
        for cx in range(4):
            for cy in range(2):
                sub = [grid[cy * 8 + py][x0 + cx * 8 : x0 + cx * 8 + 8] for py in range(8)]
                tid = base_t + cx * 2 + cy
                orig_raw[tid * 32 : (tid + 1) * 32] = _encode_tile(sub)

    raw = bytes(orig_raw)
    return compress_nemesis(raw), raw


def _build_ooz_boss(z2_rom: bytes, s2_dir: Path) -> tuple[bytes, bytes]:
    """Replace Robotnik's 4 cockpit frames ($7D..$94) in OOZ boss.nem with z2.nes Link."""
    orig_raw = bytearray(decompress_nemesis((s2_dir / "art" / "nemesis" / "OOZ boss.nem").read_bytes()))
    for (tid_l, tid_r, y_shift, mode, sword_up, sword_flash, eye_pos), base_t in zip(
        _OOZ_POSE_SPECS, (0x7D, 0x83, 0x89, 0x8F)
    ):
        grid = _render_z2_cockpit_pose(
            z2_rom, tid_l, tid_r, LINK_PAL0_BLUE,
            width=24, x_off=4, y_shift=y_shift, mode=mode,
            sword_up=sword_up, sword_flash=sword_flash, eye_pos=eye_pos,
        )
        orig_raw[base_t * 32 : (base_t + 6) * 32] = _grid_to_col_tiles(grid)
    raw = bytes(orig_raw)
    return compress_nemesis(raw), raw


def _extract_z2_link_full(z2_rom: bytes, top_pair: tuple[int, int], bot_pair: tuple[int, int], *, flip_left: bool = True) -> list[list[int]]:
    """Extract a 16x32 NES Link sprite from Bank 0 and optionally flip to face LEFT."""
    def pair(tid: int) -> list[list[int]]:
        return _decode_nes_tile(z2_rom[Z2_CHR_OFFSET + tid * 16 : Z2_CHR_OFFSET + (tid + 1) * 16]) + _decode_nes_tile(
            z2_rom[Z2_CHR_OFFSET + (tid + 1) * 16 : Z2_CHR_OFFSET + (tid + 2) * 16]
        )

    top = [a + b for a, b in zip(pair(top_pair[0]), pair(top_pair[1]))]
    bot = [a + b for a, b in zip(pair(bot_pair[0]), pair(bot_pair[1]))]
    full = top + bot
    if flip_left:
        full = [r[::-1] for r in full]
    return full


def _scale_nes_to_genesis(nes_grid: list[list[int]], target_w: int, target_h: int) -> list[list[int]]:
    """Nearest-scale NES Link (0=trans, 1=tunic, 2=skin, 3=hair/boots/shield) to Genesis Pal 0 Blue Link with 1px black outline."""
    src_h, src_w = len(nes_grid), len(nes_grid[0])
    scaled = [
        [nes_grid[min(src_h - 1, (y * src_h) // target_h)][min(src_w - 1, (x * src_w) // target_w)] for x in range(target_w)]
        for y in range(target_h)
    ]
    out = [[0] * target_w for _ in range(target_h)]
    for y in range(target_h):
        sy = (y * src_h) // target_h
        for x in range(target_w):
            sx = (x * src_w) // target_w
            v = scaled[y][x]
            if v == 0:
                if any(
                    0 <= nx < target_w and 0 <= ny < target_h and scaled[ny][nx] != 0
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    out[y][x] = 1  # black outline
            elif v == 1:
                if sy >= 24:
                    out[y][x] = 11  # leather boots
                elif 4 <= sy <= 18 and sx <= 2:
                    out[y][x] = 14  # gold shield rim on left
                else:
                    is_edge = y + 1 < target_h and scaled[y + 1][x] == 0
                    out[y][x] = 2 if is_edge else (5 if sy < 4 and sx <= 10 else 4)
            elif v == 2:
                if 13 <= sy <= 16 and sx <= 4:
                    out[y][x] = 11  # shield face
                else:
                    out[y][x] = 10  # peach skin
            elif v == 3:
                out[y][x] = 11  # brown hair / shield / trim
    return out


def _compose_wfz_dez_link(z2_rom: bytes) -> tuple[bytes, bytes, bytes, str, list[list[list[int]]]]:
    """Build ArtNem_RobotnikUpper (24t), ArtNem_RobotnikRunning (76t), ArtNem_RobotnikLower (28t), and Map_objC6_a."""
    # Extract 3 authentic Zelda II Link poses from z2.nes Bank 0 (already facing LEFT)
    stand_nes = _extract_z2_link_full(z2_rom, (0x00, 0x02), (0x04, 0x06), flip_left=False)
    run1_nes = _extract_z2_link_full(z2_rom, (0x08, 0x0A), (0x0C, 0x0E), flip_left=False)
    run2_nes = _extract_z2_link_full(z2_rom, (0x00, 0x02), (0x10, 0x12), flip_left=False)
    run3_nes = stand_nes

    # Scale into 32x56 standing canvas (matching objC6_a standing frames: y=-26..+29)
    def pad_to(grid: list[list[int]], w: int, h: int) -> list[list[int]]:
        gh, gw = len(grid), len(grid[0])
        ox = (w - gw) // 2
        oy = h - gh
        out = [[0] * w for _ in range(h)]
        for y in range(gh):
            for x in range(gw):
                if 0 <= oy + y < h and 0 <= ox + x < w:
                    out[oy + y][ox + x] = grid[y][x]
        return out

    stand_full = pad_to(_scale_nes_to_genesis(stand_nes, 28, 52), 32, 56)
    # Add crisp eye white & pupil (facing left) + golden belt buckle on standing sprite
    for yy in (12, 13):
        if stand_full[yy][12] == 10:
            stand_full[yy][12] = 6
        if stand_full[yy][11] == 10:
            stand_full[yy][11] = 1
    for xx in (16, 17, 18):
        stand_full[33][xx] = 14

    # Normal head (rows 0..15 -> $500), glare head ($508), laugh head ($510)
    head_norm = [row[:] for row in stand_full[0:16]]
    head_glare = [row[:] for row in stand_full[0:16]]
    head_glare[11][12] = 11  # stern brow
    head_laugh = [row[:] for row in stand_full[0:16]]
    for xx in range(11, 15):
        head_laugh[15][xx] = 6  # wide grin

    torso = [row[:] for row in stand_full[16:40]]
    legs_a = [row[:] for row in stand_full[40:56]]
    legs_b = [row[:] for row in stand_full[40:56]]
    # Slight foot stomp shift for laugh leg frame
    legs_b = legs_b[1:] + [legs_b[-1]]

    upper_bytes = _grid_to_col_tiles(head_norm) + _grid_to_col_tiles(head_glare) + _grid_to_col_tiles(head_laugh)
    assert len(upper_bytes) == 24 * 32

    lower_bytes = _grid_to_col_tiles(torso) + _grid_to_col_tiles(legs_a) + _grid_to_col_tiles(legs_b)
    assert len(lower_bytes) == 28 * 32

    # 3 running frames (32x48 = two 4x3 pieces = 24 tiles each -> 72 tiles + 2 spark tiles + 2 pad = 76 tiles)
    run_grids = []
    for rnes in (run1_nes, run2_nes, run3_nes):
        rg = pad_to(_scale_nes_to_genesis(rnes, 28, 46), 32, 48)
        for yy in (10, 11):
            if rg[yy][12] == 10:
                rg[yy][12] = 6
            if rg[yy][11] == 10:
                rg[yy][11] = 1
        run_grids.append(rg)

    spark = [[0] * 16 for _ in range(8)]
    for y in range(2, 6):
        for x in (3, 4, 11, 12):
            spark[y][x] = 6

    run_bytes = bytearray()
    for rg in run_grids:
        run_bytes.extend(_grid_to_col_tiles(rg[0:24]))
        run_bytes.extend(_grid_to_col_tiles(rg[24:48]))
    run_bytes.extend(_grid_to_col_tiles(spark))
    run_bytes.extend(b"\x00" * (2 * 32))
    assert len(run_bytes) == 76 * 32

    map_c6a = """Map_objC6_a:\tmappingsTable
\tmappingsTableEntry.w\tMap_objC6_a_0010
\tmappingsTableEntry.w\tMap_objC6_a_002A
\tmappingsTableEntry.w\tMap_objC6_a_0044
\tmappingsTableEntry.w\tMap_objC6_a_006E
\tmappingsTableEntry.w\tMap_objC6_a_0090
\tmappingsTableEntry.w\tMap_objC6_a_00B2
\tmappingsTableEntry.w\tMap_objC6_a_00BC
\tmappingsTableEntry.w\tMap_objC6_a_00D6

Map_objC6_a_0010:\tspriteHeader
\tspritePiece\t-$10, -$1A, 4, 2, $500, 0, 0, 0, 0
\tspritePiece\t-$10, -$A, 4, 3, $564, 0, 0, 0, 0
\tspritePiece\t-$10, $E, 4, 2, $570, 0, 0, 0, 0
Map_objC6_a_0010_End

Map_objC6_a_002A:\tspriteHeader
\tspritePiece\t-$10, -$1A, 4, 2, $510, 0, 0, 0, 0
\tspritePiece\t-$10, -$A, 4, 3, $564, 0, 0, 0, 0
\tspritePiece\t-$10, $E, 4, 2, $570, 0, 0, 0, 0
Map_objC6_a_002A_End

Map_objC6_a_0044:\tspriteHeader
\tspritePiece\t-$10, -$14, 4, 3, $518, 0, 0, 0, 0
\tspritePiece\t-$10, 4, 4, 3, $524, 0, 0, 0, 0
Map_objC6_a_0044_End

Map_objC6_a_006E:\tspriteHeader
\tspritePiece\t-$10, -$14, 4, 3, $530, 0, 0, 0, 0
\tspritePiece\t-$10, 4, 4, 3, $53C, 0, 0, 0, 0
Map_objC6_a_006E_End

Map_objC6_a_0090:\tspriteHeader
\tspritePiece\t-$10, -$14, 4, 3, $548, 0, 0, 0, 0
\tspritePiece\t-$10, 4, 4, 3, $554, 0, 0, 0, 0
Map_objC6_a_0090_End

Map_objC6_a_00B2:\tspriteHeader
\tspritePiece\t-8, -4, 2, 1, $560, 0, 0, 0, 0
Map_objC6_a_00B2_End

Map_objC6_a_00BC:\tspriteHeader
\tspritePiece\t-$10, -$1A, 4, 2, $508, 0, 0, 0, 0
\tspritePiece\t-$10, -$A, 4, 3, $564, 0, 0, 0, 0
\tspritePiece\t-$10, $E, 4, 2, $570, 0, 0, 0, 0
Map_objC6_a_00BC_End

Map_objC6_a_00D6:\tspriteHeader
\tspritePiece\t-$10, -$19, 4, 2, $508, 0, 0, 0, 0
\tspritePiece\t-$10, -9, 4, 3, $564, 0, 0, 0, 0
\tspritePiece\t-$10, $F, 4, 2, $578, 0, 0, 0, 0
Map_objC6_a_00D6_End

\teven
"""
    previews = [stand_full] + run_grids
    return compress_nemesis(upper_bytes), compress_nemesis(bytes(run_bytes)), compress_nemesis(lower_bytes), map_c6a, previews


def _write_bosses_preview(
    preview_path: Path,
    ehz_raw: bytes,
    std_raw: bytes,
    htz_raw: bytes,
    ooz_raw: bytes,
    wfz_previews: list[list[list[int]]],
    s2_dir: Path,
) -> None:
    """Render a composite preview sheet showing Link across all boss appearances."""
    pal_grass = struct.unpack(">48H", (s2_dir / "barba" / "Pal_Grass.bin").read_bytes())

    def pal_rgb(words: tuple[int, ...] | list[int]) -> dict[int, tuple[int, int, int, int]]:
        return {i: ((((w >> 1) & 7) * 36), (((w >> 5) & 7) * 36), (((w >> 9) & 7) * 36), 255) for i, w in enumerate(words)}

    ehz_pals = {0: GENESIS_PAL0_RGB, 1: pal_rgb(pal_grass[0:16]), 3: PAL_GRASS_3_RGB}
    std_pals = {0: GENESIS_PAL0_RGB, 1: pal_rgb(pal_grass[0:16])}

    w, h = 420, 148
    img = [[(32, 36, 44, 255)] * w for _ in range(h)]

    def blit_piece(raw: bytes, tid: int, pw: int, ph: int, x0: int, y0: int, pal: dict[int, tuple[int, int, int, int]]) -> None:
        t = tid
        for cx in range(pw):
            for cy in range(ph):
                tp = _decode_tile(raw[t * 32 : (t + 1) * 32])
                for py in range(8):
                    for px in range(8):
                        v = tp[py][px]
                        if v != 0:
                            gx, gy = x0 + cx * 8 + px, y0 + cy * 8 + py
                            if 0 <= gx < w and 0 <= gy < h:
                                img[gy][gx] = pal[v]
                t += 1

    # Row 1: EHZ Green Link Eggpod (hull + all 6 cockpit frames)
    for i in range(6):
        bx = 36 + i * 68
        by = 32
        # Bottom hull
        blit_piece(ehz_raw, 0x00, 2, 2, bx - 32, by - 8, ehz_pals[1])
        blit_piece(ehz_raw, 0x04, 2, 2, bx - 32, by + 8, ehz_pals[1])
        blit_piece(ehz_raw, 0x08, 4, 4, bx - 16, by - 8, ehz_pals[1])
        blit_piece(ehz_raw, 0x18, 2, 4, bx + 16, by - 8, ehz_pals[1])
        # Top cockpit (draw rim $2C after Link so Link sits in front of seat/rim)
        blit_piece(ehz_raw, 0x28, 2, 2, bx - 32, by - 24, ehz_pals[1])
        blit_piece(ehz_raw, 0x2C, 2, 2, bx, by - 24, ehz_pals[1])
        blit_piece(ehz_raw, 0x30 + i * 8, 4, 2, bx - 16, by - 24, ehz_pals[3])
        blit_piece(ehz_raw, 0x24, 2, 2, bx + 16, by - 24, ehz_pals[1])
        blit_piece(ehz_raw, 0x20, 2, 2, bx + 2, by - 40, ehz_pals[1])

    # Row 2 left: Blue Link Eggpod (CPZ/ARZ/MCZ/CNZ/MTZ)
    for i in range(2):
        bx = 36 + i * 68
        by = 104
        blit_piece(std_raw, 0x00, 2, 2, bx - 32, by - 8, std_pals[1])
        blit_piece(std_raw, 0x04, 2, 2, bx - 32, by + 8, std_pals[1])
        blit_piece(std_raw, 0x08, 4, 4, bx - 16, by - 8, std_pals[1])
        blit_piece(std_raw, 0x18, 2, 4, bx + 16, by - 8, std_pals[1])
        blit_piece(std_raw, 0x28, 2, 2, bx - 32, by - 24, std_pals[0])
        blit_piece(std_raw, 0x30 + i * 8, 4, 2, bx - 16, by - 24, std_pals[0])
        blit_piece(std_raw, 0x24, 2, 2, bx + 16, by - 24, std_pals[0])
        blit_piece(std_raw, 0x20, 2, 2, bx + 2, by - 40, std_pals[0])

    # Row 2 middle: HTZ window + OOZ 2 frames
    blit_piece(htz_raw, 0x00, 4, 2, 152, 92, GENESIS_PAL0_RGB)
    blit_piece(htz_raw, 0x08, 4, 2, 184, 92, GENESIS_PAL0_RGB)
    blit_piece(ooz_raw, 0x7D, 3, 2, 224, 92, GENESIS_PAL0_RGB)
    blit_piece(ooz_raw, 0x8F, 3, 2, 254, 92, GENESIS_PAL0_RGB)

    # Row 2 right: WFZ/DEZ full-body Link (stand + 3 run)
    for idx, grid in enumerate(wfz_previews):
        ox = 290 + idx * 32
        oy = 84
        for py, row in enumerate(grid):
            for px, val in enumerate(row):
                if val != 0 and oy + py < h and ox + px < w:
                    img[oy + py][ox + px] = GENESIS_PAL0_RGB[val]

    scaled = [[px for px in row for _ in range(2)] for row in img for _ in range(2)]
    _write_png(preview_path, w * 2, h * 2, scaled)


def compile_link_bosses(
    z2_path: Path,
    s2disasm_dir: Path,
    preview_path: Path | None = None,
) -> dict[str, object]:
    """Compile all Link miniboss/boss assets into s2disasm/barba/."""
    z2_rom = load_z2_rom(z2_path)
    barba_dir = s2disasm_dir / "barba"
    barba_dir.mkdir(parents=True, exist_ok=True)

    ehz_nem, std_nem, ehz_raw, std_raw = _build_eggpod_variants(z2_rom, s2disasm_dir)
    htz_nem, htz_raw = _build_htz_boss(z2_rom, s2disasm_dir)
    ooz_nem, ooz_raw = _build_ooz_boss(z2_rom, s2disasm_dir)
    up_nem, run_nem, lo_nem, map_c6a, wfz_previews = _compose_wfz_dez_link(z2_rom)

    (barba_dir / "ArtNem_EggpodEHZ.nem").write_bytes(ehz_nem)
    (barba_dir / "ArtNem_Eggpod.nem").write_bytes(std_nem)
    (barba_dir / "Map_obj56_c.asm").write_text(_map_obj56_c_asm(), encoding="ascii")
    (barba_dir / "ArtNem_HTZBoss.nem").write_bytes(htz_nem)
    (barba_dir / "ArtNem_OOZBoss.nem").write_bytes(ooz_nem)
    (barba_dir / "ArtNem_RobotnikUpper.nem").write_bytes(up_nem)
    (barba_dir / "ArtNem_RobotnikRunning.nem").write_bytes(run_nem)
    (barba_dir / "ArtNem_RobotnikLower.nem").write_bytes(lo_nem)
    (barba_dir / "Map_objC6_a.asm").write_text(map_c6a, encoding="ascii")

    if preview_path is not None:
        _write_bosses_preview(preview_path, ehz_raw, std_raw, htz_raw, ooz_raw, wfz_previews, s2disasm_dir)

    return {
        "eggpod_ehz_nem_bytes": len(ehz_nem),
        "eggpod_std_nem_bytes": len(std_nem),
        "htz_boss_nem_bytes": len(htz_nem),
        "ooz_boss_nem_bytes": len(ooz_nem),
        "robotnik_upper_nem_bytes": len(up_nem),
        "robotnik_running_nem_bytes": len(run_nem),
        "robotnik_lower_nem_bytes": len(lo_nem),
    }
