"""Compile Zelda II / Barba Edition boss-derived Barba sprites for Sonic 2 (Sega Genesis).

All base Zelda II pixels are extracted at build time from the local ``roms/z2.nes``
ROM (CHR bank 25); no original ROM pixels are committed to the repository.

Sonic 2 sprite conventions:
- Sprites face RIGHT by default, with ground feet/belly anchored at y = +19
  (standing y_radius = 19) and roll ball centered at (0, 0) (y_radius = 14).
- Tiles are 8x8 4bpp Genesis patterns stored column-major per hardware sprite piece
  (1x1..4x4 tiles). Each frame's DPLC must load <= 32 tiles into VRAM $F000..$F3FF
  so it stays inside Sonic's VRAM slot ahead of Tails ($F400).
- Palette line 0 (Pal_SonicTails) already contains Barba's colors:
    0 = transparent
    1 = $0000 black outline
    6 = $0EEE ivory / white (horns, eye, fangs, dorsal spines, belly highlight)
   10 = $08AE warm cream / horn shade
   12 = $000E bright red (scales)
   13 = $0008 dark red (scale shadow / pupil)
   14 = $00AE gold / orange (belly & snout)
   15 = $008E warm amber (belly shade)
"""
from __future__ import annotations

import hashlib
import math
import struct
import zlib
from pathlib import Path

Z2_SHA256 = "ad8c0fbcf092bf84b48e69fd3964eea4ed91bfe62abc352943d537979782680c"
Z2_CHR_OFFSET = 16 + 8 * 16384  # 16-byte iNES header + 8 * 16KB PRG
Z2_BOSS_BANK = 25

# Palette indices inside Sonic 2's Palette Line 0 (Pal_SonicTails)
P_TRANS = 0
P_BLACK = 1
P_WHITE = 6
P_CREAM = 10
P_TAN = 11
P_RED = 12
P_DARK_RED = 13
P_GOLD = 14
P_AMBER = 15

# Preview RGB colors matching Genesis Pal_SonicTails (0x029D6)
GENESIS_PAL0_RGB = {
    0: (32, 36, 44, 255),
    1: (0, 0, 0, 255),
    2: (36, 36, 180, 255),
    3: (36, 72, 216, 255),
    4: (72, 72, 252, 255),
    5: (108, 108, 252, 255),
    6: (252, 252, 252, 255),
    7: (180, 180, 180, 255),
    8: (144, 144, 144, 255),
    9: (72, 72, 72, 255),
    10: (252, 180, 144, 255),
    11: (180, 108, 72, 255),
    12: (252, 0, 0, 255),
    13: (144, 0, 0, 255),
    14: (252, 180, 0, 255),
    15: (252, 144, 0, 255),
}

HEAD_PAIRS = {
    "closed": (0x14, 0x16, 0x18, 0x1A),
    "half": (0x1C, 0x22, 0x24, 0x26),
    "open": (0x28, 0x2A, 0x2C, 0x2E),
}

# Elbow & tail-tip geometry matching 019-z2-barba/tools/assets.py
ELBOW_GEOM = (17.5, -1.0, 17.0)
TIP_PROFILE = (
    (1, 13), (2, 13), (3, 13), (3, 12), (4, 12), (4, 11), (5, 11), (5, 10),
    (5, 10), (5, 9), (5, 9), (5, 8), (4, 7), (4, 6), (3, 5), (2, 3),
)


def load_z2_rom(path: Path) -> bytes:
    """Load and verify the clean USA PRG0 Zelda II ROM."""
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != Z2_SHA256:
        raise ValueError(f"Unexpected z2.nes SHA-256: {digest} (expected {Z2_SHA256})")
    return data


def _decode_nes_tile(raw16: bytes) -> list[list[int]]:
    rows = []
    for y in range(8):
        p0, p1 = raw16[y], raw16[y + 8]
        rows.append([((p0 >> (7 - x)) & 1) | (((p1 >> (7 - x)) & 1) << 1) for x in range(8)])
    return rows


def _source_pair(rom: bytes, tile: int, bank: int = Z2_BOSS_BANK) -> list[str]:
    rows: list[str] = []
    for half in (0, 1):
        start = Z2_CHR_OFFSET + bank * 4096 + (tile + half) * 16
        rows += ["".join(map(str, r)) for r in _decode_nes_tile(rom[start : start + 16])]
    return rows


def _source_head_left(rom: bytes, jaw: str = "closed") -> list[str]:
    pairs = [_source_pair(rom, t) for t in HEAD_PAIRS[jaw]]
    return ["".join(pair[y] for pair in pairs) for y in range(16)]


def _resize_x(rows: list[str], width: int) -> list[str]:
    old = len(rows[0])
    return ["".join(row[min(old - 1, (x * old + width // 2) // width)] for x in range(width)) for row in rows]


def _flip_h(rows: list[str]) -> list[str]:
    return [r[::-1] for r in rows]


def _shear_up_left(rows: list[str], slope: float = 0.5) -> list[str]:
    """Tilt a LEFT-facing head snout-up with crisp 2:1 pixel steps."""
    width = len(rows[0])
    lift = round((width - 1) * slope)
    out = [["0"] * width for _ in range(len(rows) + lift)]
    for x in range(width):
        dy = lift - round((width - 1 - x) * slope)
        for y, row in enumerate(rows):
            out[y + dy][x] = row[x]
    return ["".join(r) for r in out]


def _outline_nes(rows: list[str]) -> list[str]:
    h, w = len(rows), len(rows[0])
    out = [list(r) for r in rows]
    for y in range(h):
        for x in range(w):
            if rows[y][x] != "0" and any(
                0 <= nx < w and 0 <= ny < h and rows[ny][nx] == "0"
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            ):
                out[y][x] = "1"
    return ["".join(r) for r in out]


def _extract_parts(z2_rom: bytes) -> dict[str, list[str]]:
    """Extract RIGHT-facing NES Barba parts (24x16 heads, 16x16 neck/elbow/torso/tail)."""
    neck_l = ["".join((_source_pair(z2_rom, 0xA0)[y], _source_pair(z2_rom, 0xA2)[y])) for y in range(16)]
    # Curved elbow & trailing horizontal torso/tail (built left-facing then flipped right)
    turned = ["".join(row[x] for row in neck_l) for x in range(15, -1, -1)]
    closed_t = [list(r) for r in turned]
    for y in range(2, 13):
        lead = len(turned[y]) - len(turned[y].lstrip("0"))
        if lead:
            closed_t[y][lead - 1] = "1"
    closed_t_s = ["".join(r) for r in closed_t]

    tip = [["0"] * len(TIP_PROFILE) for _ in range(16)]
    for x, (top, bot) in enumerate(TIP_PROFILE):
        for y in range(top, bot + 1):
            if y in (top, bot):
                tip[y][x] = "1"
            else:
                px = turned[min(max(y, 2), 12)][10 + x % 3]
                tip[y][x] = px if px != "0" else "2"
        if x % 3 == 0 and top >= 1 and x < len(TIP_PROFILE) - 1:
            tip[top - 1][x] = "3"
    tip_s = ["".join(r) for r in tip]

    px_e, py_e, rad_e = ELBOW_GEOM
    elbow_rows = []
    for y in range(16):
        line = ""
        for x in range(16):
            dx, dy = px_e - (x + 0.5), (y + 0.5) - py_e
            ang = math.atan2(dy, dx)
            u = int(math.floor((rad_e - math.hypot(dx, dy)) * 16 / rad_e))
            if not (-0.05 <= ang <= math.pi / 2 + 0.05 and 0 <= u < 16):
                line += "0"
                continue
            v = int(ang / (math.pi / 2) * 15 + 0.5)
            pix = neck_l[v][u]
            if u >= 13 and pix == "3" and v % 3:
                pix = "1"
            line += pix
        elbow_rows.append(line)
    elbow_l = _outline_nes(elbow_rows)

    up_head_l = _shear_up_left(_resize_x(_source_head_left(z2_rom, "open"), 24))
    while up_head_l and set(up_head_l[0]) == {"0"}:
        up_head_l = up_head_l[1:]

    up_head_closed_l = _shear_up_left(_resize_x(_source_head_left(z2_rom, "closed"), 24))
    while up_head_closed_l and set(up_head_closed_l[0]) == {"0"}:
        up_head_closed_l = up_head_closed_l[1:]

    return {
        "head_closed": _flip_h(_resize_x(_source_head_left(z2_rom, "closed"), 24)),
        "head_half": _flip_h(_resize_x(_source_head_left(z2_rom, "half"), 24)),
        "head_open": _flip_h(_resize_x(_source_head_left(z2_rom, "open"), 24)),
        "head_up_closed": _flip_h(up_head_closed_l),
        "head_up_open": _flip_h(up_head_l),
        "neck": _flip_h(neck_l),
        "elbow": _flip_h(elbow_l),
        "torso": _flip_h(closed_t_s),
        "tail": _flip_h(tip_s),
    }


def _blit_nes(canvas: list[list[int]], rows: list[str], ox: int, oy: int) -> None:
    h, w = len(canvas), len(canvas[0])
    for iy, row in enumerate(rows):
        ny = oy + iy
        if 0 <= ny < h:
            for ix, ch in enumerate(row):
                nx = ox + ix
                if ch != "0" and 0 <= nx < w:
                    canvas[ny][nx] = int(ch)


def _shade_and_outline(nes_grid: list[list[int]]) -> list[list[int]]:
    """Upgrade 2-bit NES pixels (0..3) to 4-bit Genesis Pal_SonicTails with 1px black outline."""
    h, w = len(nes_grid), len(nes_grid[0])
    out = [[P_TRANS] * w for _ in range(h)]
    nes_map = {0: P_TRANS, 1: P_RED, 2: P_GOLD, 3: P_WHITE}
    for y in range(h):
        for x in range(w):
            v = nes_grid[y][x]
            if v == 0:
                # 4-connected outline around opaque pixels
                if any(
                    0 <= nx < w and 0 <= ny < h and nes_grid[ny][nx] != 0
                    for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                ):
                    out[y][x] = P_BLACK
            else:
                c = nes_map[v]
                # Subtle Genesis shading on bottom edges of red scales & gold belly
                if y + 1 < h and nes_grid[y + 1][x] == 0:
                    if v == 1:
                        c = P_DARK_RED
                    elif v == 2:
                        c = P_AMBER
                elif v == 1 and y > 0 and nes_grid[y - 1][x] == 1 and x > 0 and nes_grid[y][x - 1] == 0:
                    c = P_DARK_RED
                out[y][x] = c
    return out


def _add_black_outline(grid: list[list[int]]) -> list[list[int]]:
    """Ensure every transparent pixel touching an opaque pixel gets P_BLACK outline."""
    h, w = len(grid), len(grid[0])
    out = [list(r) for r in grid]
    for y in range(h):
        for x in range(w):
            if grid[y][x] == P_TRANS and any(
                0 <= nx < w and 0 <= ny < h and grid[ny][nx] not in (P_TRANS, P_BLACK)
                for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
            ):
                out[y][x] = P_BLACK
    return out


def _rotate_ccw_canvas(grid: list[list[int]], origin_x: int, origin_y: int, deg: float) -> tuple[list[list[int]], int, int]:
    """Rotate a Genesis pixel canvas counter-clockwise by deg degrees around (origin_x, origin_y).

    Keeps the same origin or expands canvas to 64x64 centered at (32, 32) so nothing clips.
    """
    rad = math.radians(deg)
    ca, sa = math.cos(rad), math.sin(rad)
    src_h, src_w = len(grid), len(grid[0])
    dst_w, dst_h = 64, 64
    dox, doy = 32, 32
    out = [[P_TRANS] * dst_w for _ in range(dst_h)]
    for dy in range(dst_h):
        ry = dy - doy
        for dx in range(dst_w):
            rx = dx - dox
            # Inverse mapping for CCW rotation in screen coords (Y down):
            # Screen CCW: x' = x cos + y sin, y' = -x sin + y cos
            sx = round(rx * ca - ry * sa) + origin_x
            sy = round(rx * sa + ry * ca) + origin_y
            if 0 <= sx < src_w and 0 <= sy < src_h:
                out[dy][dx] = grid[sy][sx]
    return _add_black_outline(out), dox, doy


def _compose_curled_barba(
    parts: dict[str, list[str]],
    *,
    jaw: str = "closed",
    head_dx: int = 0,
    head_dy: int = 0,
    neck_sway: int = 0,
    tail_wave: int = 0,
    tail_lift: int = 0,
    crouch: bool = False,
    look_up: bool = False,
    lean_run: int = 0,
) -> tuple[list[list[int]], int, int]:
    """Compose a RIGHT-facing curled Barba on a 64x56 canvas with origin at (34, 34).

    Sonic 2 standing ground baseline is y = +19 relative to origin, so bottom row
    sits at canvas y = 34 + 19 = 53.
    """
    w, h = 64, 56
    ox, oy = 34, 34
    ground_y = oy + 19  # row 53 (inclusive bottom opaque pixel -> row 52..53)
    nes = [[0] * w for _ in range(h)]

    neck = parts["neck"]
    elbow = parts["elbow"]
    torso = parts["torso"]
    tail = parts["tail"]

    # Trim bottom 1px blank/padding of elbow/torso/tail so opaque pixels sit right on ground_y
    elbow_bottom = max(y for y in range(16) if any(c != "0" for c in elbow[y]))
    base_y = ground_y - elbow_bottom

    if crouch:
        # Low crouched coil: elbow + trailing torso/tail on the ground, head tucked over elbow
        _blit_nes(nes, tail, ox - 31, base_y - tail_lift)
        _blit_nes(nes, torso, ox - 21, base_y)
        _blit_nes(nes, elbow, ox - 8, base_y)
        # Bridge 4px of neck behind the head so there is no notch
        _blit_nes(nes, neck[:6], ox - 7, base_y - 4)
        head_key = f"head_{jaw}"
        _blit_nes(nes, parts[head_key], ox - 5 + head_dx, base_y - 12 + head_dy)
    elif lean_run > 0:
        # High-speed horizontal serpentine sprint: smooth continuous diagonal neck out of elbow
        _blit_nes(nes, tail, ox - 32, base_y - 1 - tail_lift)
        _blit_nes(nes, torso, ox - 21, base_y + tail_wave)
        _blit_nes(nes, elbow, ox - 8, base_y)
        # Bridge neck smoothly from elbow (x = ox-8 at y = base_y+2) forward to head
        for y in range(15):
            t = (14 - y) / 14.0
            shift_x = round(t * lean_run)
            _blit_nes(nes, [neck[(y + neck_sway) % 16]], ox - 8 + shift_x, base_y - 12 + y)
        head_key = f"head_{jaw}"
        _blit_nes(nes, parts[head_key], ox - 7 + lean_run + head_dx, base_y - 19 + head_dy)
    else:
        # Classic title-screen curled dragon: tail -> torso -> elbow -> upright neck -> head
        _blit_nes(nes, tail, ox - 31, base_y - tail_lift)
        _blit_nes(nes, torso, ox - 20, base_y + tail_wave)
        _blit_nes(nes, elbow, ox - 7, base_y)
        neck_top = base_y - 14
        for y in range(16):
            sway = (0, 1, 0, -1)[((y // 6) + neck_sway) % 4]
            _blit_nes(nes, [neck[y]], ox - 7 + sway, neck_top + y)
        if look_up:
            head_rows = parts["head_up_open" if jaw == "open" else "head_up_closed"]
            _blit_nes(nes, head_rows, ox - 7 + head_dx, neck_top - len(head_rows) + 4 + head_dy)
        else:
            head_rows = parts[f"head_{jaw}"]
            _blit_nes(nes, head_rows, ox - 6 + head_dx, neck_top - 13 + head_dy)

    return _shade_and_outline(nes), ox, oy


def _compose_vertical_dragon(
    parts: dict[str, list[str]],
    *,
    jaw: str = "open",
    stretch: int = 0,
    tilt: int = 0,
) -> tuple[list[list[int]], int, int]:
    """Compose a full-length upright/aerial Barba with tapered tail (Spring, Hang)."""
    w, h = 48, 60
    ox, oy = 24, 34
    ground_y = oy + 19
    nes = [[0] * w for _ in range(h)]
    neck = parts["neck"]
    body_h = 22 + stretch
    top_y = ground_y - body_h - 6
    for y in range(body_h):
        sway = (0, 1, 0, -1)[(y // 6) % 4] + (y * tilt) // max(1, body_h)
        _blit_nes(nes, [neck[y % 16]], ox - 8 + sway, top_y + y)
    # Taper the lower tail cleanly instead of cutting flat
    taper_y = top_y + body_h
    for dy in range(6):
        row = list(neck[dy % 16])
        trim = (dy + 1) * 2
        for x in range(16):
            if x < trim // 2 or x >= 16 - (trim + 1) // 2:
                row[x] = "0"
        _blit_nes(nes, ["".join(row)], ox - 8 + tilt, taper_y + dy)
    head_rows = parts["head_up_open" if jaw == "up_open" else f"head_{jaw}"]
    _blit_nes(nes, head_rows, ox - 8, top_y - 12)
    return _shade_and_outline(nes), ox, oy


def _compose_horizontal_wyrm(
    parts: dict[str, list[str]],
    *,
    jaw: str = "half",
    wave: int = 0,
) -> tuple[list[list[int]], int, int]:
    """Compose a sleek horizontal gliding/hanging Barba centered near (0, 0)."""
    w, h = 56, 36
    ox, oy = 28, 18
    nes = [[0] * w for _ in range(h)]
    torso = parts["torso"]
    tail = parts["tail"]
    _blit_nes(nes, tail, ox - 25, oy - 7 + wave)
    _blit_nes(nes, torso, ox - 12, oy - 7 - wave)
    _blit_nes(nes, parts[f"head_{jaw}"], ox - 2, oy - 9)
    return _shade_and_outline(nes), ox, oy


def _compose_roll_ball(angle_deg: float, *, blur: bool = False) -> tuple[list[list[int]], int, int]:
    """Generate a 32x32 coiled dragon wheel/ball centered at (16, 16) for Roll/Jump.

    Outer ring of red scales with 8 curved ivory dorsal spikes around the perimeter,
    inner coiled gold/amber belly spiral.
    """
    size = 32
    cx, cy = 15.5, 15.5
    grid = [[P_TRANS] * size for _ in range(size)]
    rad_rot = math.radians(angle_deg)

    for y in range(size):
        for x in range(size):
            dx, dy = x - cx, y - cy
            r = math.hypot(dx, dy)
            theta = math.atan2(dy, dx) + rad_rot

            # 8 swept dorsal spikes projecting around r = 11.5..14.8
            sector = (theta / (2 * math.pi)) * 8.0
            frac = sector - math.floor(sector)
            spike_r = 11.4 + (3.3 * (1.0 - frac) if frac < 0.42 else 0.0)

            if blur:
                if r <= 14.8:
                    swirl = (theta * 3.0 + r * 0.6) % (2 * math.pi)
                    if r >= 12.2:
                        # Swept serrated spike blur around outer rim
                        grid[y][x] = P_WHITE if math.sin(theta * 8.0 + r * 0.5) > 0.15 else P_RED
                    elif r >= 8.0:
                        grid[y][x] = P_RED if math.sin(swirl) > -0.2 else P_DARK_RED
                    elif r >= 3.2:
                        grid[y][x] = P_GOLD if math.sin(swirl) > -0.1 else (P_WHITE if math.cos(swirl) > 0.7 else P_AMBER)
                    else:
                        grid[y][x] = P_WHITE if r >= 1.8 else P_DARK_RED
                continue

            if r <= spike_r:
                if r > 11.4:
                    # Ivory dorsal spikes
                    grid[y][x] = P_CREAM if frac > 0.25 else P_WHITE
                elif r >= 7.8:
                    # Outer red dragon scale ring + belly rib cross-bands
                    band = math.sin(theta * 4.0)
                    if r < 9.0 and band > 0.3:
                        grid[y][x] = P_GOLD
                    else:
                        grid[y][x] = P_DARK_RED if (r > 10.2 or band < -0.4) else P_RED
                elif r >= 3.2:
                    # Coiled gold/ivory segmented belly spiral
                    spiral = (theta / (2 * math.pi) * 6.0 + r * 0.45) % 1.0
                    if spiral < 0.28:
                        grid[y][x] = P_WHITE
                    elif spiral < 0.72:
                        grid[y][x] = P_GOLD
                    else:
                        grid[y][x] = P_AMBER
                else:
                    grid[y][x] = P_DARK_RED if r > 1.3 else P_BLACK

    return _add_black_outline(grid), 16, 16


def _compose_spindash_ball(phase: int) -> tuple[list[list[int]], int, int]:
    """Generate a 32x28 squished, forward-leaning coiled Barba charging for Spindash.

    Grounded at y = +19 relative to origin (14, 8), so bottom row is 27.
    """
    w, h = 32, 28
    ox, oy = 14, 8
    grid = [[P_TRANS] * w for _ in range(h)]
    cx, cy = 15.5, 15.5
    rx, ry = 14.2, 11.2
    spin_shift = phase * 0.9

    for y in range(h):
        for x in range(w):
            dx = (x - cx) / rx
            dy = (y - cy) / ry
            if y >= 23:
                dy *= 0.80
            r = math.hypot(dx, dy)
            theta = math.atan2(dy, dx) + spin_shift

            # Swept dorsal spikes along top & rear arc
            sector = (theta / (2 * math.pi)) * 8.0
            frac = sector - math.floor(sector)
            on_arc = dy < 0.35 or dx < 0.2
            spike_ext = (0.22 * (1.0 - frac)) if (on_arc and frac < 0.42) else 0.0

            if r <= 0.92 + spike_ext and y <= 26:
                if r > 0.88:
                    grid[y][x] = P_WHITE if (phase % 2 == 0 or frac < 0.30) else P_GOLD
                elif r >= 0.60:
                    if phase > 0 and (y + phase) % 3 == 0 and dx < 0.4:
                        grid[y][x] = P_DARK_RED
                    else:
                        grid[y][x] = P_RED
                elif r >= 0.24:
                    rib = ((theta * 3.5) + phase * 1.1) % 2.0
                    grid[y][x] = P_WHITE if rib < 0.45 else (P_GOLD if rib < 1.35 else P_AMBER)
                else:
                    grid[y][x] = P_DARK_RED if r > 0.10 else P_BLACK

                # Fierce eye + brow glint at front-right when charging
                if 20 <= x <= 23 and 10 <= y <= 11:
                    grid[y][x] = P_WHITE

    # Ground friction sparks trailing behind at bottom-left on charge frames
    if phase > 0:
        spark_xs = (2 + (phase % 3), 5 + ((phase * 2) % 4), 9 + (phase % 3))
        for sx in spark_xs:
            grid[25][sx] = P_WHITE if phase % 2 else P_GOLD
            grid[26][sx - 1] = P_GOLD

    return _add_black_outline(grid), ox, oy


def _grid_to_4bpp_tile(tile8x8: list[list[int]]) -> bytes:
    """Encode an 8x8 pixel tile (values 0..15) to 32-byte Genesis 4bpp format."""
    out = bytearray(32)
    for y in range(8):
        row = tile8x8[y]
        for x in range(0, 8, 2):
            out[y * 4 + x // 2] = ((row[x] & 0xF) << 4) | (row[x + 1] & 0xF)
    return bytes(out)


def _pack_frame_pieces(
    grid: list[list[int]], ox: int, oy: int
) -> tuple[list[tuple[int, int, int, int, int]], list[bytes]]:
    """Split a Genesis pixel grid into compact non-empty hardware sprite pieces (<= 32 tiles).

    Returns (pieces, frame_tiles) where:
      pieces: list of (y_off, x_off, w_tiles, h_tiles, tbase)
      frame_tiles: list of 32-byte 4bpp tiles in column-major piece order
    """
    h, w = len(grid), len(grid[0])
    # Snap canvas to 8x8 tile grid aligned so all non-zero pixels are covered
    nz = [(x, y) for y in range(h) for x in range(w) if grid[y][x] != P_TRANS]
    if not nz:
        return [], []
    min_x = min(x for x, _ in nz)
    min_y = min(y for _, y in nz)
    max_x = max(x for x, _ in nz)
    max_y = max(y for _, y in nz)

    tx_count = (max_x - min_x) // 8 + 1
    ty_count = (max_y - min_y) // 8 + 1

    # Mark non-empty 8x8 cells
    active = [[False] * tx_count for _ in range(ty_count)]
    for ty in range(ty_count):
        for tx in range(tx_count):
            x0, y0 = min_x + tx * 8, min_y + ty * 8
            for py in range(8):
                for px in range(8):
                    gx, gy = x0 + px, y0 + py
                    if 0 <= gx < w and 0 <= gy < h and grid[gy][gx] != P_TRANS:
                        active[ty][tx] = True
                        break
                if active[ty][tx]:
                    break

    # Greedy rectangle cover of active 8x8 tiles (max 4x4 per Genesis hardware piece)
    # Minimizes total tile count (VRAM budget <= 32) while keeping piece count low.
    covered = [[False] * tx_count for _ in range(ty_count)]
    rects: list[tuple[int, int, int, int]] = []
    for ty in range(ty_count):
        for tx in range(tx_count):
            if not active[ty][tx] or covered[ty][tx]:
                continue
            best = (1, 1, -1)  # (pw, ph, score)
            for pw in range(1, min(5, tx_count - tx + 1)):
                for ph in range(1, min(5, ty_count - ty + 1)):
                    # Allow covering only if all cells are active or wastes at most 1 empty cell
                    # when merging keeps us well under 32 tiles. Prefer zero-waste merges first!
                    cells = [(tx + dx, ty + dy) for dx in range(pw) for dy in range(ph)]
                    if any(covered[cy][cx] for cx, cy in cells):
                        continue
                    act_cnt = sum(1 for cx, cy in cells if active[cy][cx])
                    waste = pw * ph - act_cnt
                    if waste == 0:
                        score = pw * ph * 100
                        if score > best[2]:
                            best = (pw, ph, score)
            pw, ph, _ = best
            for dx in range(pw):
                for dy in range(ph):
                    covered[ty + dy][tx + dx] = True
            rects.append((tx, ty, pw, ph))

    # If still > 32 tiles (unlikely), verify total tiles
    total_tiles = sum(pw * ph for _, _, pw, ph in rects)
    if total_tiles > 32:
        raise ValueError(f"Frame exceeds Sonic's 32-tile VRAM budget: {total_tiles} tiles")

    pieces: list[tuple[int, int, int, int, int]] = []
    frame_tiles: list[bytes] = []
    tbase = 0
    for tx, ty, pw, ph in rects:
        x_off = (min_x + tx * 8) - ox
        y_off = (min_y + ty * 8) - oy
        pieces.append((y_off, x_off, pw, ph, tbase))
        # Column-major order required by Mega Drive VDP
        for cx in range(pw):
            for cy in range(ph):
                gx0 = min_x + (tx + cx) * 8
                gy0 = min_y + (ty + cy) * 8
                tile_px = [
                    [
                        grid[gy0 + py][gx0 + px] if (0 <= gx0 + px < w and 0 <= gy0 + py < h) else P_TRANS
                        for px in range(8)
                    ]
                    for py in range(8)
                ]
                frame_tiles.append(_grid_to_4bpp_tile(tile_px))
        tbase += pw * ph

    return pieces, frame_tiles


def compile_barba_sprites(z2_path: Path) -> tuple[bytes, bytes, bytes, dict[int, tuple[list[list[int]], int, int]]]:
    """Compile all 214 Sonic 2 frame slots into (ArtUnc_Barba, MapUnc_Barba, MapRUnc_Barba, previews)."""
    z2_rom = load_z2_rom(z2_path)
    parts = _extract_parts(z2_rom)

    # Named base poses: (grid, ox, oy)
    stand = _compose_curled_barba(parts, jaw="closed")
    wait1 = _compose_curled_barba(parts, jaw="closed", head_dy=1, tail_lift=1)
    wait2 = _compose_curled_barba(parts, jaw="half", tail_lift=1)
    wait3 = _compose_curled_barba(parts, jaw="open", head_dx=1, tail_wave=-1)
    wait4 = _compose_curled_barba(parts, jaw="open", neck_sway=1, tail_lift=2)
    wait5 = _compose_curled_barba(parts, jaw="half", neck_sway=2)

    # Duck (SonAni_Duck = $4C, $4D) & Long-wait LieDown/Lying ($07, $08, $09)
    duck_a = _compose_curled_barba(parts, jaw="closed", crouch=True)
    duck_b = _compose_curled_barba(parts, jaw="closed", head_dy=1, crouch=True, tail_lift=1)
    lie_a = _compose_curled_barba(parts, jaw="closed", head_dx=1, head_dy=1, crouch=True)
    lie_b = _compose_curled_barba(parts, jaw="half", head_dx=1, head_dy=1, crouch=True, tail_lift=1)

    look1 = _compose_curled_barba(parts, jaw="half", head_dy=-1)
    look2 = _compose_curled_barba(parts, jaw="closed", look_up=True)
    look3 = _compose_curled_barba(parts, jaw="open", look_up=True)

    # 8-frame serpentine walk (0 deg)
    walk0 = [
        _compose_curled_barba(
            parts,
            jaw="closed" if i not in (3, 4) else "half",
            head_dy=(0, -1, -1, 0, 0, 1, 1, 0)[i],
            head_dx=(0, 1, 1, 0, 0, -1, -1, 0)[i],
            neck_sway=i % 4,
            tail_wave=(0, -1, -1, 0, 0, 0, -1, 0)[i],
            tail_lift=(0, 1, 2, 1, 0, 0, 1, 2)[i],
        )
        for i in range(8)
    ]

    # 4-frame aggressive forward-leaning run (0 deg)
    run0 = [
        _compose_curled_barba(
            parts,
            jaw="open" if i in (1, 3) else "half",
            head_dx=(0, 1, 0, -1)[i],
            head_dy=(0, -1, 0, 1)[i],
            neck_sway=i % 4,
            tail_wave=(0, -1, 0, -1)[i],
            tail_lift=(1, 2, 0, 1)[i],
            lean_run=6,
        )
        for i in range(4)
    ]

    # Coiled Dragon Roll / Jump Ball (0x3D..0x41)
    rolls = [_compose_roll_ball(i * 22.5) for i in range(4)] + [_compose_roll_ball(0.0, blur=True)]

    # Squished Charging Spindash Dragon Coil (0x42..0x47)
    spindash = [_compose_spindash_ball(i) for i in range(6)]

    # Push (SonAni_Push = 0x48..0x4B)
    push = [
        _compose_curled_barba(parts, jaw="closed", head_dx=2, head_dy=1, crouch=True, tail_lift=i % 2)
        for i in range(4)
    ]

    # Balance (SonAni_Balance = $CC..$CE, Balance2 = $C8..$CB, Balance3/4 = $CF..$D1)
    bal_a = _compose_curled_barba(parts, jaw="half", head_dx=3, head_dy=-1, tail_lift=2)
    bal_b = _compose_curled_barba(parts, jaw="open", head_dx=4, head_dy=1, neck_sway=2, tail_lift=0)

    # Skid (SonAni_Stop = 0xD2..0xD5)
    skid_a = _compose_curled_barba(parts, jaw="open", head_dx=-3, head_dy=-1, neck_sway=3, tail_lift=1)
    skid_b = _compose_curled_barba(parts, jaw="half", head_dx=-2, head_dy=0, neck_sway=2, tail_lift=2)

    # Victory / Transform roar (raised head on curled dragon body)
    vic_a = _compose_curled_barba(parts, jaw="open", look_up=True, tail_lift=2)
    vic_b = _compose_curled_barba(parts, jaw="closed", look_up=True, tail_lift=0)

    # Hurt & Slide (SonAni_Hurt = $4E, SonAni_Slide = $4E/$4F): recoiling open-jaw curled dragon
    hurt_a = _compose_curled_barba(parts, jaw="open", head_dx=-4, head_dy=-2, neck_sway=3, tail_lift=3)
    hurt_b = _compose_curled_barba(parts, jaw="half", head_dx=-3, head_dy=0, neck_sway=2, tail_lift=1)

    # Spring (SonAni_Spring = $5B): sleek upward-launching dragon
    spring = _compose_vertical_dragon(parts, jaw="up_open", stretch=4)

    # Death / Drown / DeathBW (SonAni_Death = $5C, Drown = $5D, DeathBW = $5E)
    death_a = _compose_curled_barba(parts, jaw="open", look_up=True, head_dx=-2, tail_lift=3)
    death_b = _compose_curled_barba(parts, jaw="open", head_dx=-1, head_dy=2, crouch=True, tail_lift=2)

    # Bubble gasp (SonAni_Bubble = $5A)
    bubble = _compose_curled_barba(parts, jaw="open", look_up=True, tail_lift=1)

    # Hang (SonAni_Hang = $50/$51, Hang2 = $6B/$6C) & Float ($54..$59)
    hang_a = _compose_vertical_dragon(parts, jaw="half", stretch=2)
    hang_b = _compose_vertical_dragon(parts, jaw="open", stretch=1)
    float_a = _compose_horizontal_wyrm(parts, jaw="half", wave=0)
    float_b = _compose_horizontal_wyrm(parts, jaw="open", wave=1)

    # Populate all 214 frame slots (0x00 .. 0xD5) matching SonicAniData exactly
    frames: dict[int, tuple[list[list[int]], int, int] | None] = {0: None}
    frames[0x01] = stand
    for idx, f in enumerate((wait1, wait2, wait3, wait4, wait5), start=0x02):
        frames[idx] = f
    frames[0x07] = lie_a
    frames[0x08] = lie_a
    frames[0x09] = lie_b
    frames[0x0A] = look1
    frames[0x0B] = look2
    frames[0x0C] = look3

    # Walk across 4 slope/loop rotation angles: 0, 45, 90, 135 CCW
    for ang_idx, deg in enumerate((0, 45, 90, 135)):
        base = 0x0D + ang_idx * 8
        for i in range(8):
            frames[base + i] = walk0[i] if deg == 0 else _rotate_ccw_canvas(*walk0[i], deg)

    # Run across 4 slope/loop rotation angles: 0, 45, 90, 135 CCW
    for ang_idx, deg in enumerate((0, 45, 90, 135)):
        base = 0x2D + ang_idx * 4
        for i in range(4):
            frames[base + i] = run0[i] if deg == 0 else _rotate_ccw_canvas(*run0[i], deg)

    for i, f in enumerate(rolls):
        frames[0x3D + i] = f
    for i, f in enumerate(spindash):
        frames[0x42 + i] = f
    for i, f in enumerate(push):
        frames[0x48 + i] = f
    frames[0x4C] = duck_a
    frames[0x4D] = duck_b
    frames[0x4E] = hurt_a
    frames[0x4F] = hurt_b
    frames[0x50] = float_a
    frames[0x51] = float_b
    frames[0x52] = float_a
    frames[0x53] = float_b
    for fid in range(0x54, 0x5A):
        frames[fid] = float_a if fid % 2 == 0 else float_b
    frames[0x5A] = bubble
    frames[0x5B] = spring
    frames[0x5C] = death_a
    frames[0x5D] = death_b
    frames[0x5E] = death_a
    for fid in range(0x5F, 0x6B):
        frames[fid] = stand
    frames[0x6B] = hang_a
    frames[0x6C] = hang_b
    frames[0x6D] = look1
    frames[0x6E] = look2
    frames[0x6F] = vic_b
    frames[0x70] = vic_a
    frames[0x71] = look3
    for fid in range(0x72, 0x75):
        frames[fid] = stand

    # Super Sonic slots (0x75..0xC7): alias cleanly to Barba equivalents
    for fid in range(0x75, 0xC8):
        if 0x75 <= fid <= 0x94:
            frames[fid] = frames[0x0D + (fid - 0x75)]
        elif 0xB5 <= fid <= 0xC0:
            frames[fid] = frames[0x2D + ((fid - 0xB5) % 4)]
        elif fid == 0xC1:
            frames[fid] = duck_a
        elif 0xC2 <= fid <= 0xC7:
            frames[fid] = bal_a if fid % 2 else bal_b
        else:
            frames[fid] = vic_a if fid % 2 else stand

    for i in range(4):
        frames[0xC8 + i] = bal_a if i % 2 == 0 else bal_b
    frames[0xCC] = bal_a
    frames[0xCD] = bal_b
    frames[0xCE] = bal_a
    frames[0xCF] = vic_b
    frames[0xD0] = bal_a
    frames[0xD1] = bal_b
    frames[0xD2] = skid_a
    frames[0xD3] = skid_b
    frames[0xD4] = skid_a
    frames[0xD5] = skid_b

    # Encode unique frames into ArtUnc + MapUnc + MapRUnc, reusing identical grids (e.g. Super aliases)
    art_tiles: list[bytes] = []
    tile_index_map: dict[bytes, int] = {}
    compiled_frames: dict[int, tuple[bytes, bytes]] = {}
    grid_cache: dict[tuple[bytes, int, int], int] = {}
    previews: dict[int, tuple[list[list[int]], int, int]] = {}

    for fid in range(214):
        item = frames[fid]
        if item is None:
            compiled_frames[fid] = (b"\x00\x00", b"\x00\x00")
            continue
        grid, ox, oy = item
        previews[fid] = (grid, ox, oy)
        sig = (bytes(p for row in grid for p in row), ox, oy)
        if sig in grid_cache:
            compiled_frames[fid] = compiled_frames[grid_cache[sig]]
            continue

        pieces, raw_tiles = _pack_frame_pieces(grid, ox, oy)
        # Allocate contiguous runs in ArtUnc_Barba for DPLC runs
        # Note: each piece's tiles are already contiguous in raw_tiles, or we can deduplicate the whole frame's tile list!
        tile_ids: list[int] = []
        frame_blob = b"".join(raw_tiles)
        # Check if entire frame tile sequence already exists? Simple: allocate contiguous per frame if not identical
        start_tid = len(art_tiles)
        for t in raw_tiles:
            art_tiles.append(t)
        tile_ids = list(range(start_tid, start_tid + len(raw_tiles)))

        # Build MapUnc_Barba entry: word count + 8 bytes per piece
        map_buf = bytearray(struct.pack(">H", len(pieces)))
        for y_off, x_off, pw, ph, tbase in pieces:
            sz = ((pw - 1) << 2) | (ph - 1)
            w1 = tbase & 0x7FF
            w2 = (tbase >> 1) & 0x7FF
            map_buf.extend(struct.pack(">bBHHh", y_off, sz, w1, w2, x_off))

        # Build MapRUnc_Barba DPLC entry: split tile_ids into <=16-tile contiguous runs
        dplc_runs: list[int] = []
        idx = 0
        while idx < len(tile_ids):
            run_start = tile_ids[idx]
            run_len = 1
            while idx + run_len < len(tile_ids) and run_len < 16 and tile_ids[idx + run_len] == run_start + run_len:
                run_len += 1
            dplc_runs.append(((run_len - 1) << 12) | (run_start & 0xFFF))
            idx += run_len
        dplc_buf = bytearray(struct.pack(">H", len(dplc_runs)))
        for entry in dplc_runs:
            dplc_buf.extend(struct.pack(">H", entry))

        compiled_frames[fid] = (bytes(map_buf), bytes(dplc_buf))
        grid_cache[sig] = fid

    # Serialize MapUnc and MapRUnc tables (offset table + packed frame data, even-aligned)
    def build_table(entries: list[bytes]) -> bytes:
        n = len(entries)
        header_size = n * 2
        offsets: list[int] = []
        body = bytearray()
        dedup: dict[bytes, int] = {}
        for entry in entries:
            if entry in dedup:
                offsets.append(dedup[entry])
                continue
            off = header_size + len(body)
            dedup[entry] = off
            offsets.append(off)
            body.extend(entry)
            if len(body) % 2:
                body.append(0)
        return b"".join(struct.pack(">H", o) for o in offsets) + bytes(body)

    map_unc = build_table([compiled_frames[i][0] for i in range(214)])
    map_runc = build_table([compiled_frames[i][1] for i in range(214)])
    art_unc = b"".join(art_tiles)
    return art_unc, map_unc, map_runc, previews


def write_preview_sheet(previews: dict[int, tuple[list[list[int]], int, int]], out_path: Path) -> None:
    """Render key Barba frames onto an inspectable PNG sprite sheet."""
    sample_ids = [
        (0x01, "Stand"), (0x02, "Wait1"), (0x04, "WaitOpen"), (0x4C, "Duck"),
        (0x0B, "UpClosed"), (0x0C, "UpOpen"), (0x5A, "Bubble"), (0x5B, "Spring"),
        (0x0D, "Walk0"), (0x0F, "Walk2"), (0x11, "Walk4"), (0x13, "Walk6"),
        (0x15, "Walk45"), (0x1D, "Walk90"), (0x25, "Walk135"), (0x4E, "Hurt"),
        (0x2D, "Run0"), (0x2E, "Run1"), (0x31, "Run45"), (0x35, "Run90"),
        (0x3D, "Roll0"), (0x3E, "Roll1"), (0x3F, "Roll2"), (0x41, "RollBlur"),
        (0x42, "Dash0"), (0x43, "Dash1"), (0x44, "Dash2"), (0x45, "Dash3"),
        (0xD2, "Skid0"), (0x48, "Push0"), (0xCC, "Bal0"), (0x5C, "Death"),
    ]
    cell = 68
    cols = 8
    rows_n = (len(sample_ids) + cols - 1) // cols
    sheet = [[(20, 22, 28, 255) for _ in range(cols * cell)] for _ in range(rows_n * cell)]

    for idx, (fid, _) in enumerate(sample_ids):
        r, c = divmod(idx, cols)
        grid, ox, oy = previews[fid]
        gh, gw = len(grid), len(grid[0])
        # Anchor origin at (34, 34) inside 68x68 cell
        for y in range(cell):
            for x in range(cell):
                sheet[r * cell + y][c * cell + x] = (32, 36, 44, 255) if (1 <= x < cell - 1 and 1 <= y < cell - 1) else (16, 18, 24, 255)
        # Faint ground line at y = 34 + 19 = 53
        for x in range(4, cell - 4):
            sheet[r * cell + 53][c * cell + x] = (60, 72, 90, 255)
        for py in range(gh):
            dy = 34 - oy + py
            if not (1 <= dy < cell - 1):
                continue
            for px in range(gw):
                dx = 34 - ox + px
                if not (1 <= dx < cell - 1):
                    continue
                val = grid[py][px]
                if val != P_TRANS:
                    sheet[r * cell + dy][c * cell + dx] = GENESIS_PAL0_RGB[val]

    w, h = len(sheet[0]), len(sheet)
    scale = 2
    raw = bytearray()
    for y in range(h):
        row = bytearray([0])
        for rgba in sheet[y]:
            row.extend(rgba * scale)
        for _ in range(scale):
            raw.extend(row)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w * scale, h * scale, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(png)
