"""Capture fresh BlastEm save states: 1 start + 1 boss state per zone (campaign order).

Outputs named states into both play/states/ and %LOCALAPPDATA%/blastem/sonic2-barba/:
  01_EHZ_start.state, 02_EHZ_boss.state
  03_CPZ_start.state, 04_CPZ_boss.state
  ...
  20_DEZ_start.state, 21_DEZ_boss.state

Also updates BlastEm's 10 built-in numbered slots (slot_0..slot_9) with the 10 boss
states in campaign order and sets quicksave.state to 01_EHZ_start.state.
"""
from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import struct
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLASTEM = ROOT / ".tools" / "blastem" / "blastem-win64-1.0.0" / "blastem.exe"
ROM = ROOT / "play" / "sonic2-barba.gen"
STATES_DIR = ROOT / "play" / "states"
SHOTS_DIR = ROOT / "build" / "state_shots"
BASE_STATE = ROOT / "build" / "ehz1_base.state"

user32 = ctypes.windll.user32

RAM_OFF = 0x10941

# Campaign order: (file_stem, kind, zone_act, slot_idx, params)
#   kind == "start": (wait_s,)
#   kind == "boss":  (x, y, cam_x, cam_y, max_y, dyn_routine, water_lvl, wait_s, teleport_after)
STATE_SPECS: list[tuple[str, str, int, int | None, tuple]] = [
    ("01_EHZ_start", "start", 0x0000, None, (5.5,)),
    ("02_EHZ_boss",  "boss",  0x0001, 0,    (0x29A0, 0x03F0, 0x2900, 0x0390, 0x0390, 0, 0x0600, 8.0, None)),

    ("03_CPZ_start", "start", 0x0D00, None, (5.5,)),
    ("04_CPZ_boss",  "boss",  0x0D01, 1,    (0x2AD0, 0x04A0, 0x2A30, 0x0450, 0x0450, 0, 0x0710, 8.0, None)),

    ("05_ARZ_start", "start", 0x0F00, None, (5.5,)),
    ("06_ARZ_boss",  "boss",  0x0F01, 2,    (0x0060, 0x037E, 0x0000, 0x0300, 0x0500, 0, 0x0510, 4.0, (4.0, 0x2AF0, 0x0470, 0x2A50, 0x0400, 0x0400, 4.0, None))),

    ("07_CNZ_start", "start", 0x0C00, None, (5.5,)),
    ("08_CNZ_boss",  "boss",  0x0C01, 3,    (0x2930, 0x0660, 0x2890, 0x062E, 0x062E, 0, 0x0600, 8.0, None)),

    ("09_HTZ_start", "start", 0x0700, None, (5.5,)),
    ("10_HTZ_boss",  "boss",  0x0701, 4,    (0x2FA0, 0x04D0, 0x2F00, 0x0480, 0x0480, 0, 0x0600, 8.5, None)),

    ("11_MCZ_start", "start", 0x0B00, None, (5.5,)),
    ("12_MCZ_boss",  "boss",  0x0B01, 5,    (0x21A0, 0x0620, 0x2100, 0x05D0, 0x05D0, 0, 0x0600, 8.0, None)),

    ("13_OOZ_start", "start", 0x0A00, None, (5.5,)),
    ("14_OOZ_boss",  "boss",  0x0A01, 6,    (0x2998, 0x0230, 0x28C0, 0x01E0, 0x01E0, 0, 0x0600, 12.0, None)),

    ("15_MTZ_start", "start", 0x0400, None, (5.5,)),
    ("16_MTZ_boss",  "boss",  0x0500, 7,    (0x2B20, 0x04A0, 0x2AA0, 0x0400, 0x0400, 0, 0x0600, 7.4, None)),

    ("17_SCZ_start", "start", 0x1000, None, (6.0,)),

    ("18_WFZ_start", "start", 0x0600, None, (6.0,)),
    ("19_WFZ_boss",  "boss",  0x0600, 8,    (0x0060, 0x04CC, 0x0000, 0x0442, 0x0442, 0, 0x0600, 4.0, (4.0, 0x2B80, 0x04A0, 0x2B30, 0x0442, 0x0442, 1.8, (0x2BE0, 0x04E8, 0x2B50, 0x0442, 0x0442, 1.5)))),

    ("20_DEZ_start", "start", 0x0E00, None, (6.0,)),
    ("21_DEZ_boss",  "boss",  0x0E00, 9,    (0x03D0, 0x0158, 0x0350, 0x00E0, 0x00E0, 4, 0x0600, 7.0, None)),
]


def _find_blastem_hwnd() -> int | None:
    res: list[tuple[int, str]] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if "BlastEm" in buf.value or "BARBA" in buf.value:
                res.append((hwnd, buf.value))
        return True

    user32.EnumWindows(cb, 0)
    return res[0][0] if res else None


def _post_key(hwnd: int, vk: int, scan: int, hold: float = 0.16) -> None:
    user32.PostMessageW(hwnd, 0x0100, vk, 1 | (scan << 16))
    time.sleep(hold)
    user32.PostMessageW(hwnd, 0x0101, vk, 1 | (scan << 16) | (1 << 30) | (1 << 31))


def _save_qs(hwnd: int, qs: Path) -> bytes:
    before = qs.stat().st_mtime if qs.exists() else 0.0
    for _ in range(3):
        _post_key(hwnd, 0xC0, 0x29, 0.16)  # ` -> ui.save_state
        for _ in range(30):
            if qs.exists() and qs.stat().st_mtime > before:
                time.sleep(0.05)
                return qs.read_bytes()
            time.sleep(0.05)
    raise RuntimeError("BlastEm did not write quicksave.state")


def _base_is_valid(base_bytes: bytes) -> bool:
    ram = base_bytes[RAM_OFF : RAM_OFF + 0x10000]
    gm = ram[0xF600]
    gp = struct.unpack_from(">H", ram, 0xF63A)[0]
    za = struct.unpack_from(">H", ram, 0xFE10)[0]
    return gm == 0x0C and gp == 0 and za == 0x0000


def _capture_base_state(hwnd: int, qs: Path) -> bytes:
    for _ in range(18):
        time.sleep(1.5)
        data = _save_qs(hwnd, qs)
        ram = data[RAM_OFF : RAM_OFF + 0x10000]
        gm = ram[0xF600]
        gp = struct.unpack_from(">H", ram, 0xF63A)[0]
        if gm == 0x0C:
            if gp != 0:
                _post_key(hwnd, 0x0D, 0x1C, 0.16)  # Unpause
                time.sleep(0.5)
                data = _save_qs(hwnd, qs)
            if _base_is_valid(data):
                return data
        _post_key(hwnd, 0x0D, 0x1C, 0.2)
    raise RuntimeError("Failed to boot to unpaused EHZ1 gameplay for base state")


def _teleport_in_level(
    state_bytes: bytes,
    x: int,
    y: int,
    cam_x: int,
    cam_y: int,
    max_y: int,
) -> bytes:
    buf = bytearray(state_bytes)
    struct.pack_into(">H", buf, RAM_OFF + 0xB008, x)       # MainCharacter+x_pos
    struct.pack_into(">H", buf, RAM_OFF + 0xB00C, y)       # MainCharacter+y_pos
    struct.pack_into(">H", buf, RAM_OFF + 0xB010, 0)       # x_vel
    struct.pack_into(">H", buf, RAM_OFF + 0xB012, 0)       # y_vel
    struct.pack_into(">H", buf, RAM_OFF + 0xB014, 0)       # inertia
    struct.pack_into(">H", buf, RAM_OFF + 0xEE00, cam_x)   # Camera_X_pos
    struct.pack_into(">H", buf, RAM_OFF + 0xEE04, cam_y)   # Camera_Y_pos
    struct.pack_into(">H", buf, RAM_OFF + 0xEEC4, max_y)   # Camera_Max_Y_pos
    buf[RAM_OFF + 0xF76C] = 0                              # Obj_placement_routine = 0 (rescan objects)
    return bytes(buf)


def _apply_teleport(hwnd: int, qs: Path, dx: int, dy: int, dcam_x: int, dcam_y: int, dmax_y: int, wait_s: float) -> bytes:
    mid = _save_qs(hwnd, qs)
    tele = _teleport_in_level(mid, dx, dy, dcam_x, dcam_y, dmax_y)
    bx = -1
    for _ in range(4):
        qs.write_bytes(tele)
        time.sleep(0.25)
        _post_key(hwnd, 0x4C, 0x26, 0.2)
        time.sleep(0.7)
        check = _save_qs(hwnd, qs)
        bx = struct.unpack_from(">H", check, RAM_OFF + 0xB008)[0]
        if abs(bx - dx) <= 96:
            rem = max(0.0, wait_s - 0.7)
            if rem > 0:
                time.sleep(rem)
            return _save_qs(hwnd, qs)
    raise RuntimeError(f"Teleport load failed: expected x~{dx:#x}, got {bx:#x}")


def _load_qs_and_verify(
    hwnd: int,
    qs: Path,
    patched: bytes,
    zone_act: int,
    min_wait: float,
    teleport_after: tuple | None = None,
) -> bytes:
    za = -1
    gm = -1
    for _attempt in range(4):
        qs.write_bytes(patched)
        time.sleep(0.25)
        _post_key(hwnd, 0x4C, 0x26, 0.2)  # L -> ui.load_state
        # Wait for reload to settle into the target zone
        time.sleep(2.0)
        probe = _save_qs(hwnd, qs)
        za = struct.unpack_from(">H", probe, RAM_OFF + 0xFE10)[0]
        gm = probe[RAM_OFF + 0xF600]
        if za == zone_act:
            if teleport_after is not None:
                wait_before, dx, dy, dcam_x, dcam_y, dmax_y, wait_after, nudge = teleport_after
                rem_before = max(0.0, wait_before - 2.0)
                if rem_before > 0:
                    time.sleep(rem_before)
                res = _apply_teleport(hwnd, qs, dx, dy, dcam_x, dcam_y, dmax_y, wait_after)
                if nudge is not None:
                    nx, ny, ncam_x, ncam_y, nmax_y, nwait = nudge
                    res = _apply_teleport(hwnd, qs, nx, ny, ncam_x, ncam_y, nmax_y, nwait)
                return res
            rem = max(0.0, min_wait - 2.0)
            if rem > 0:
                time.sleep(rem)
            res = _save_qs(hwnd, qs)
            # If still in fade/load flag (gm & 0x80), wait a bit more for level gameplay
            for _ in range(8):
                rgm = res[RAM_OFF + 0xF600]
                rza = struct.unpack_from(">H", res, RAM_OFF + 0xFE10)[0]
                if rgm == 0x0C and rza == zone_act:
                    return res
                time.sleep(0.8)
                res = _save_qs(hwnd, qs)
            return res
    raise RuntimeError(f"BlastEm failed to load zone_act=0x{zone_act:04X}; got 0x{za:04X} (gm=0x{gm:02X})")


def _patch_base_for_start(base_bytes: bytes, zone_act: int) -> bytes:
    buf = bytearray(base_bytes)

    def w16(addr: int, val: int) -> None:
        struct.pack_into(">H", buf, RAM_OFF + addr, val & 0xFFFF)

    def w32(addr: int, val: int) -> None:
        struct.pack_into(">I", buf, RAM_OFF + addr, val & 0xFFFFFFFF)

    def w8(addr: int, val: int) -> None:
        buf[RAM_OFF + addr] = val & 0xFF

    w16(0xFE02, 1)          # Level_Inactive_flag = 1 (reload Level cleanly)
    w16(0xFE10, zone_act)   # Current_ZoneAndAct
    w8(0xFE12, 3)           # Life_count = 3
    w8(0xFE30, 0)           # Last_star_pole_hit = 0 (real zone start!)
    w8(0xFE31, 0)           # Saved_Last_star_pole_hit = 0
    w16(0xFE20, 0)          # Ring_count = 0
    w16(0xFE36, 0)          # Saved_Ring_count = 0
    w32(0xFE22, 0)          # Timer = 0:00
    w32(0xFE38, 0)          # Saved_Timer = 0:00
    w8(0xFE52, 0)           # Saved_Water_routine
    w8(0xFE53, 0)           # Saved_Water_move
    w8(0xFE58, 0)           # Saved_Dynamic_Resize_Routine
    w16(0xF660, 0)          # WFZ_LevEvent_Subrout
    w8(0xF7A7, 0)           # Boss_defeated_flag
    w8(0xF7AA, 0)           # Current_Boss_ID
    return bytes(buf)


def _patch_base_for_boss(
    base_bytes: bytes,
    zone_act: int,
    x: int,
    y: int,
    cam_x: int,
    cam_y: int,
    max_y: int,
    dyn_routine: int,
    water_lvl: int,
) -> bytes:
    buf = bytearray(base_bytes)

    def w16(addr: int, val: int) -> None:
        struct.pack_into(">H", buf, RAM_OFF + addr, val & 0xFFFF)

    def w32(addr: int, val: int) -> None:
        struct.pack_into(">I", buf, RAM_OFF + addr, val & 0xFFFFFFFF)

    def w8(addr: int, val: int) -> None:
        buf[RAM_OFF + addr] = val & 0xFF

    w16(0xFE02, 1)            # Level_Inactive_flag = 1 (reload Level cleanly)
    w16(0xFE10, zone_act)     # Current_ZoneAndAct
    w8(0xFE12, 3)             # Life_count = 3
    w8(0xFE30, 1)             # Last_star_pole_hit
    w8(0xFE31, 1)             # Saved_Last_star_pole_hit
    w16(0xFE32, x)            # Saved_x_pos
    w16(0xFE34, y)            # Saved_y_pos
    w16(0xFE36, 20)           # Saved_Ring_count
    w32(0xFE38, 0x00010000)   # Saved_Timer (1:00)
    w16(0xFE3C, 0x0780)       # Saved_art_tile
    w16(0xFE3E, 0x0C0D)       # Saved_Solid_bits
    w16(0xFE40, cam_x)        # Saved_Camera_X_pos
    w16(0xFE42, cam_y)        # Saved_Camera_Y_pos
    w16(0xFE50, water_lvl)    # Saved_Water_Level
    w8(0xFE52, 0)             # Saved_Water_routine
    w8(0xFE53, 0)             # Saved_Water_move
    w16(0xFE56, max_y)        # Saved_Camera_Max_Y_pos
    w8(0xFE58, dyn_routine)   # Saved_Dynamic_Resize_Routine
    w16(0xF660, 0)            # WFZ_LevEvent_Subrout
    w8(0xF7A7, 0)             # Boss_defeated_flag
    w8(0xF7AA, 0)             # Current_Boss_ID
    return bytes(buf)


def _give_rings(state_bytes: bytes, rings: int = 20) -> bytes:
    buf = bytearray(state_bytes)
    struct.pack_into(">H", buf, RAM_OFF + 0xFE20, rings)
    buf[RAM_OFF + 0xFE1D] = 1
    return bytes(buf)


def _take_screenshot(hwnd: int, out_path: Path) -> None:
    existing_shots = set(Path.home().glob("blastem_*.png"))
    _post_key(hwnd, 0x50, 0x19, 0.16)  # P -> ui.screenshot
    for _ in range(25):
        new_shots = sorted(set(Path.home().glob("blastem_*.png")) - existing_shots)
        if new_shots:
            time.sleep(0.15)
            shutil.move(str(new_shots[-1]), str(out_path))
            return
        time.sleep(0.05)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="Filter by substring matching state stem (e.g. CPZ DEZ_boss)")
    parser.add_argument("--no-shots", action="store_true", help="Skip saving PNG screenshots")
    args = parser.parse_args()

    save_dir = Path(os.environ["LOCALAPPDATA"]) / "blastem" / "sonic2-barba"
    save_dir.mkdir(parents=True, exist_ok=True)
    qs = save_dir / "quicksave.state"

    STATES_DIR.mkdir(parents=True, exist_ok=True)
    if not args.no_shots:
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)

    # Remove stale legacy states only when doing a full capture
    if not args.only:
        for old in STATES_DIR.glob("*.state"):
            old.unlink()
        for old in save_dir.glob("*.state"):
            old.unlink()

    p = subprocess.Popen([str(BLASTEM), str(ROM)])
    try:
        hwnd = None
        for _ in range(40):
            hwnd = _find_blastem_hwnd()
            if hwnd:
                break
            time.sleep(0.1)
        assert hwnd is not None, "BlastEm window not found"
        time.sleep(1.5)

        need_base = not BASE_STATE.exists() or BASE_STATE.stat().st_mtime < ROM.stat().st_mtime
        if not need_base:
            need_base = not _base_is_valid(BASE_STATE.read_bytes())
        if need_base:
            BASE_STATE.parent.mkdir(parents=True, exist_ok=True)
            BASE_STATE.write_bytes(_capture_base_state(hwnd, qs))

        base_bytes = BASE_STATE.read_bytes()

        for stem, kind, zone_act, slot_idx, params in STATE_SPECS:
            if args.only and not any(tok.lower() in stem.lower() for tok in args.only):
                continue

            if kind == "start":
                (wait_s,) = params
                patched = _patch_base_for_start(base_bytes, zone_act)
                state_data = _load_qs_and_verify(hwnd, qs, patched, zone_act, wait_s, None)
            else:
                x, y, cam_x, cam_y, max_y, dyn_r, water_lvl, wait_s, teleport_after = params
                patched = _patch_base_for_boss(base_bytes, zone_act, x, y, cam_x, cam_y, max_y, dyn_r, water_lvl)
                data = _load_qs_and_verify(hwnd, qs, patched, zone_act, wait_s, teleport_after)
                # Refresh HUD rings cleanly
                qs.write_bytes(_give_rings(data, 20))
                time.sleep(0.12)
                _post_key(hwnd, 0x4C, 0x26, 0.16)
                time.sleep(0.35)
                state_data = _save_qs(hwnd, qs)
                # Guarantee at least 20 rings in state if Barba took a stray hit during load
                cur_rings = struct.unpack_from(">H", state_data, RAM_OFF + 0xFE20)[0]
                if cur_rings < 20:
                    state_data = _give_rings(state_data, 20)

            out_name = f"{stem}.state"
            (STATES_DIR / out_name).write_bytes(state_data)
            (save_dir / out_name).write_bytes(state_data)

            if slot_idx is not None:
                (STATES_DIR / f"slot_{slot_idx}.state").write_bytes(state_data)
                (save_dir / f"slot_{slot_idx}.state").write_bytes(state_data)

            if not args.no_shots:
                _take_screenshot(hwnd, SHOTS_DIR / f"{stem}.png")

            ram = state_data[RAM_OFF : RAM_OFF + 0x10000]
            gm = ram[0xF600]
            gp = struct.unpack_from(">H", ram, 0xF63A)[0]
            za = struct.unpack_from(">H", ram, 0xFE10)[0]
            bx = struct.unpack_from(">H", ram, 0xB008)[0]
            by = struct.unpack_from(">H", ram, 0xB00C)[0]
            rings = struct.unpack_from(">H", ram, 0xFE20)[0]
            bd = ram[0xF73A]
            status = "OK" if (gm == 0x0C and gp == 0 and za == zone_act) else "CHECK"
            print(
                f"{status:5s} {out_name:20s} gm=0x{gm:02X} gp={gp} ZA=0x{za:04X} "
                f"pos=({bx:#06x},{by:#06x}) rings={rings:2d} bossDelay=0x{bd:02X}",
                flush=True,
            )

        ehz_start = STATES_DIR / "01_EHZ_start.state"
        if ehz_start.exists():
            shutil.copyfile(ehz_start, STATES_DIR / "quicksave.state")
            shutil.copyfile(ehz_start, save_dir / "quicksave.state")
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=3)


if __name__ == "__main__":
    main()
