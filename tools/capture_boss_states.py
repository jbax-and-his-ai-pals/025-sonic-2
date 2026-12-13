"""Capture genuine BlastEm save states (slots 0..9 + quicksave) at all 10 Link boss fights."""
from __future__ import annotations

import argparse
import ctypes
import shutil
import struct
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLASTEM = ROOT / ".tools" / "blastem" / "blastem-win64-1.0.0" / "blastem.exe"
ROM = ROOT / "play" / "sonic2-barba.gen"
STATES_DIR = ROOT / "play" / "states"
SHOTS_DIR = ROOT / "build" / "boss_shots"
BASE_STATE = ROOT / "build" / "ehz1_base.state"

user32 = ctypes.windll.user32

# (slot, name, zone_act, x, y, cam_x, cam_y, max_y, dyn_routine, water_lvl, wait_s, teleport_after)
# teleport_after: optional (wait_before_s, dst_x, dst_y, dst_cam_x, dst_cam_y, dst_max_y, wait_after_s)
BOSS_SPECS = [
    (0, "EHZ2_GrassEncounter", 0x0001, 0x29A0, 0x03F0, 0x2900, 0x0390, 0x0390, 0, 0x0600, 8.0, None),
    (1, "CPZ2_ChemicalPlant",  0x0D01, 0x2AD0, 0x04A0, 0x2A30, 0x0450, 0x0450, 0, 0x0710, 8.0, None),
    (2, "HTZ2_HillTop",        0x0701, 0x2FA0, 0x04D0, 0x2F00, 0x0480, 0x0480, 0, 0x0600, 8.5, None),
    (3, "ARZ2_AquaticRuin",    0x0F01, 0x0060, 0x037E, 0x0000, 0x0300, 0x0500, 0, 0x0510, 4.0, (4.0, 0x2AF0, 0x0470, 0x2A50, 0x0400, 0x0400, 4.0, None)),
    (4, "MCZ2_MysticCave",     0x0B01, 0x21A0, 0x0620, 0x2100, 0x05D0, 0x05D0, 0, 0x0600, 8.0, None),
    (5, "CNZ2_CasinoNight",    0x0C01, 0x2930, 0x0660, 0x2890, 0x062E, 0x062E, 0, 0x0600, 8.0, None),
    (6, "MTZ3_Metropolis",     0x0500, 0x2B20, 0x04A0, 0x2AA0, 0x0400, 0x0400, 0, 0x0600, 7.4, None),
    (7, "OOZ2_OilOcean",       0x0A01, 0x2998, 0x0230, 0x28C0, 0x01E0, 0x01E0, 0, 0x0600, 12.0, None),
    (8, "WFZ1_WingFortress",   0x0600, 0x0060, 0x04CC, 0x0000, 0x0442, 0x0442, 0, 0x0600, 4.0, (4.0, 0x2B80, 0x04A0, 0x2B30, 0x0442, 0x0442, 1.8, (0x2BE0, 0x04E8, 0x2B50, 0x0442, 0x0442, 1.5))),
    (9, "DEZ1_DeathEgg",       0x0E00, 0x03D0, 0x0158, 0x0350, 0x00E0, 0x00E0, 4, 0x0600, 6.0, None),
]

RAM_OFF = 0x10941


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
    for _ in range(16):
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
    buf[RAM_OFF + 0xF76C] = 0                              # Obj_placement_routine = 0 (rescan objects)
    return bytes(buf)


def _apply_teleport(hwnd: int, qs: Path, dx: int, dy: int, dcam_x: int, dcam_y: int, dmax_y: int, wait_s: float) -> bytes:
    mid = _save_qs(hwnd, qs)
    tele = _teleport_in_level(mid, dx, dy, dcam_x, dcam_y, dmax_y)
    for _ in range(4):
        qs.write_bytes(tele)
        time.sleep(0.25)
        _post_key(hwnd, 0x4C, 0x26, 0.2)
        time.sleep(0.7)
        check = _save_qs(hwnd, qs)
        bx = struct.unpack_from(">H", check, RAM_OFF + 0xB008)[0]
        if abs(bx - dx) <= 64:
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
    for attempt in range(4):
        qs.write_bytes(patched)
        time.sleep(0.25)
        _post_key(hwnd, 0x4C, 0x26, 0.2)  # L -> ui.load_state
        # Poll briefly to verify BlastEm actually switched zones before waiting the full wait_s
        time.sleep(1.5)
        probe = _save_qs(hwnd, qs)
        za = struct.unpack_from(">H", probe, RAM_OFF + 0xFE10)[0]
        if za == zone_act:
            if teleport_after is not None:
                wait_before, dx, dy, dcam_x, dcam_y, dmax_y, wait_after, nudge = teleport_after
                rem_before = max(0.0, wait_before - 1.5)
                if rem_before > 0:
                    time.sleep(rem_before)
                res = _apply_teleport(hwnd, qs, dx, dy, dcam_x, dcam_y, dmax_y, wait_after)
                if nudge is not None:
                    nx, ny, ncam_x, ncam_y, nmax_y, nwait = nudge
                    res = _apply_teleport(hwnd, qs, nx, ny, ncam_x, ncam_y, nmax_y, nwait)
                return res
            rem = max(0.0, min_wait - 1.5)
            if rem > 0:
                time.sleep(rem)
            return _save_qs(hwnd, qs)
    raise RuntimeError(f"BlastEm failed to load zone_act=0x{zone_act:04X}; got 0x{za:04X}")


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


def main() -> None:
    import os

    parser = argparse.ArgumentParser()
    parser.add_argument("--slots", type=int, nargs="*", help="Only capture the listed slots (0-9)")
    args = parser.parse_args()
    wanted = set(args.slots) if args.slots is not None else None

    save_dir = Path(os.environ["LOCALAPPDATA"]) / "blastem" / "sonic2-barba"
    save_dir.mkdir(parents=True, exist_ok=True)
    qs = save_dir / "quicksave.state"

    STATES_DIR.mkdir(parents=True, exist_ok=True)
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)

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

        for slot, name, zone_act, x, y, cam_x, cam_y, max_y, dyn_r, water_lvl, wait_s, teleport_after in BOSS_SPECS:
            if wanted is not None and slot not in wanted:
                continue
            patched = _patch_base_for_boss(base_bytes, zone_act, x, y, cam_x, cam_y, max_y, dyn_r, water_lvl)
            data = _load_qs_and_verify(hwnd, qs, patched, zone_act, wait_s, teleport_after)

            # Give 20 rings cleanly and reload briefly to refresh HUD rings
            qs.write_bytes(_give_rings(data, 20))
            time.sleep(0.12)
            _post_key(hwnd, 0x4C, 0x26, 0.16)
            time.sleep(0.5)
            state_data = _save_qs(hwnd, qs)

            (save_dir / f"slot_{slot}.state").write_bytes(state_data)
            (STATES_DIR / f"slot_{slot}.state").write_bytes(state_data)

            existing_shots = set(Path.home().glob("blastem_*.png"))
            _post_key(hwnd, 0x50, 0x19, 0.16)  # P -> ui.screenshot
            for _ in range(25):
                new_shots = sorted(set(Path.home().glob("blastem_*.png")) - existing_shots)
                if new_shots:
                    time.sleep(0.15)
                    shutil.move(str(new_shots[-1]), str(SHOTS_DIR / f"slot_{slot}_{name}.png"))
                    break
                time.sleep(0.05)

            ram = state_data[RAM_OFF : RAM_OFF + 0x10000]
            za = struct.unpack_from(">H", ram, 0xFE10)[0]
            bx = struct.unpack_from(">H", ram, 0xB008)[0]
            by = struct.unpack_from(">H", ram, 0xB00C)[0]
            bd = ram[0xF73A]
            print(f"slot_{slot} ({name}): ZA=0x{za:04X} Barba=({bx:#x},{by:#x}) bossDelay=0x{bd:02X}")

        shutil.copyfile(STATES_DIR / "slot_0.state", STATES_DIR / "quicksave.state")
        shutil.copyfile(STATES_DIR / "slot_0.state", qs)
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=3)


if __name__ == "__main__":
    main()
