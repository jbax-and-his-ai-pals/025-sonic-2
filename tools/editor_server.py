"""Local HTTP server & ROM build bridge for the Barba Sonic 2 World & Tile Studio."""
from __future__ import annotations

import argparse
import json
import mimetypes
import struct
import subprocess
import sys
import webbrowser
import zlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
UI_DIR = TOOLS_DIR / "editor_ui"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from barba_art import GENESIS_PAL0_RGB  # noqa: E402
from sonic_codecs import decompress_nemesis  # noqa: E402
from studio_data import (  # noqa: E402
    ENEMY_CATALOG,
    LEVEL_LIMITS,
    OBJECT_NAMES,
    S2_ZONE_SLOTS,
    ZONE_BY_ID,
    decode_level,
    decode_tileset,
    load_world_config,
    save_level,
    save_tileset,
    save_world_config,
)
from z2_tiles import list_z2_banks, read_z2_bank, read_z2_encounters  # noqa: E402

_ENEMY_SPRITE_CACHE: dict[str, bytes] = {}

# First-frame (cols, rows) in column-major 8x8 tiles for clean enemy thumbnails.
_ENEMY_FRAME_GRID: dict[str, tuple[int, int]] = {
    "ArtNem_Bot.nem": (3, 3),
    "ArtNem_Moblin.nem": (3, 3),
    "ArtNem_Ache.nem": (3, 3),
    "ArtNem_Octorok.nem": (3, 3),
    "ArtNem_Tektite.nem": (3, 3),
    "ArtNem_Acheman.nem": (2, 3),
    "ArtNem_Stalfos.nem": (4, 4),
    "ArtNem_BagoBago.nem": (3, 3),
    "ArtNem_IronKnuckle.nem": (4, 4),
    "ArtNem_DeathHydra.nem": (3, 3),
    "ArtNem_DeathTektite.nem": (3, 3),
    "ArtNem_DeathBubble.nem": (2, 2),
    "ArtNem_MazeSerpent.nem": (2, 2),
    "ArtNem_MazeBubble.nem": (3, 3),
    "ArtNem_DesertOctorok.nem": (3, 3),
    "ArtNem_DesertAche.nem": (3, 3),
    "ArtNem_ThreeEyeFokka.nem": (4, 4),
    "ArtNem_ThreeEyeKnuckle.nem": (4, 4),
    "ArtNem_ThreeEyeBubble.nem": (2, 2),
    "ArtNem_SeaOctorok.nem": (3, 3),
    "ArtNem_SkyTektite.nem": (3, 3),
    "ArtNem_ValleyWizzrobe.nem": (3, 3),
    "ArtNem_EggpodEHZ.nem": (4, 4),
    "ArtNem_Eggpod.nem": (4, 4),
    "ArtNem_HTZBoss.nem": (4, 4),
    "ArtNem_OOZBoss.nem": (4, 4),
}


def _render_enemy_sprite_png(art_name: str, root: Path) -> bytes:
    """Render first frame of a compiled Genesis Nemesis enemy sprite as a transparent PNG."""
    if art_name in _ENEMY_SPRITE_CACHE:
        return _ENEMY_SPRITE_CACHE[art_name]

    # Restrict strictly to known enemy art filenames from ENEMY_CATALOG
    allowed = {e["art"] for e in ENEMY_CATALOG}
    if art_name not in allowed:
        raise FileNotFoundError(f"Unknown enemy sprite: {art_name}")

    nem_path = root / "s2disasm" / "barba" / art_name
    if not nem_path.is_file():
        raise FileNotFoundError(f"Missing sprite file: {nem_path}")

    raw = decompress_nemesis(nem_path.read_bytes())
    n_tiles = len(raw) // 32
    cols, rows = _ENEMY_FRAME_GRID.get(art_name, (3, 3))
    while cols * rows > n_tiles and cols > 1:
        cols -= 1
    while cols * rows > n_tiles and rows > 1:
        rows -= 1

    # Render in column-major order (standard Genesis sprite layout), cropped to non-empty pixels
    w = cols * 8
    h = rows * 8
    pixels = [[(0, 0, 0, 0)] * w for _ in range(h)]
    min_x, min_y, max_x, max_y = w, h, -1, -1

    for tx in range(cols):
        for ty in range(rows):
            tid = tx * rows + ty
            if tid >= n_tiles:
                continue
            off = tid * 32
            for py in range(8):
                for px in range(8):
                    b = raw[off + py * 4 + (px // 2)]
                    idx = (b >> 4) if (px % 2 == 0) else (b & 0x0F)
                    if idx == 0:
                        continue
                    r, g, bl, _ = GENESIS_PAL0_RGB.get(idx, (255, 255, 255, 255))
                    gx = tx * 8 + px
                    gy = ty * 8 + py
                    pixels[gy][gx] = (r, g, bl, 255)
                    if gx < min_x: min_x = gx
                    if gy < min_y: min_y = gy
                    if gx > max_x: max_x = gx
                    if gy > max_y: max_y = gy

    if max_x >= min_x and max_y >= min_y:
        pad = 1
        x0 = max(0, min_x - pad)
        y0 = max(0, min_y - pad)
        x1 = min(w - 1, max_x + pad)
        y1 = min(h - 1, max_y + pad)
        cropped = [row[x0 : x1 + 1] for row in pixels[y0 : y1 + 1]]
    else:
        cropped = pixels

    cw = len(cropped[0])
    ch = len(cropped)
    raw_scan = bytearray()
    for row in cropped:
        raw_scan.append(0)
        for r, g, bl, a in row:
            raw_scan.extend((r, g, bl, a))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", cw, ch, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw_scan), 6)) + _chunk(b"IEND", b"")
    _ENEMY_SPRITE_CACHE[art_name] = png
    return png


def _find_blastem(root: Path) -> Path | None:
    bundled = root / ".tools" / "blastem" / "blastem-win64-1.0.0" / "blastem.exe"
    if bundled.is_file():
        return bundled
    return None


def _launch_emulator(root: Path, slot: int | None = None) -> dict[str, Any]:
    rom = root / "play" / "sonic2-barba.gen"
    if not rom.is_file():
        return {"launched": False, "error": f"ROM not found at {rom}"}

    cmd_file = root / "play" / "Play Barba Sonic 2.cmd"
    blastem = _find_blastem(root)
    if blastem is not None:
        args = [str(blastem), str(rom)]
        subprocess.Popen(
            args,
            cwd=root / "play",
            creationflags=getattr(subprocess, "DETACHED_PROCESS", 0),
        )
        return {"launched": True, "emulator": str(blastem), "rom": str(rom)}

    if cmd_file.is_file():
        args = ["cmd", "/c", str(cmd_file)]
        if slot is not None:
            args.append(str(slot))
        subprocess.Popen(args, cwd=root / "play")
        return {"launched": True, "emulator": "Play Barba Sonic 2.cmd", "rom": str(rom)}

    return {"launched": False, "error": "BlastEm not found"}


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "BarbaStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Any:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/world":
                cfg = load_world_config(ROOT)
                self._send_json({
                    "config": cfg,
                    "object_names": {f"{k:02X}": v for k, v in OBJECT_NAMES.items()},
                    "enemy_catalog": ENEMY_CATALOG,
                    "level_limits": LEVEL_LIMITS,
                    "zone_slots": S2_ZONE_SLOTS,
                    "blastem_available": _find_blastem(ROOT) is not None,
                })
                return

            if path.startswith("/api/level/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    _, _, zone_id, act_s = parts
                    data = decode_level(zone_id, int(act_s), ROOT)
                    self._send_json(data)
                    return

            if path.startswith("/api/tileset/"):
                parts = path.strip("/").split("/")
                if len(parts) == 3:
                    _, _, zone_id = parts
                    data = decode_tileset(zone_id, ROOT)
                    self._send_json(data)
                    return

            if path == "/api/z2/banks":
                self._send_json(list_z2_banks(ROOT))
                return

            if path == "/api/z2/encounters":
                self._send_json(read_z2_encounters(ROOT))
                return

            if path.startswith("/api/enemy-sprite/"):
                parts = path.strip("/").split("/")
                if len(parts) == 3:
                    art_name = parts[2]
                    png = _render_enemy_sprite_png(art_name, ROOT)
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(png)))
                    self.send_header("Cache-Control", "max-age=300")
                    self.end_headers()
                    self.wfile.write(png)
                    return

            if path.startswith("/api/z2/bank/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    bank_id = int(parts[3])
                    self._send_json(read_z2_bank(bank_id, ROOT))
                    return

            # Static files from tools/editor_ui/
            rel = "index.html" if path == "/" else path.lstrip("/")
            target = (UI_DIR / rel).resolve()
            if not str(target).startswith(str(UI_DIR.resolve())) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND, "Not found")
                return

            ctype, _ = mimetypes.guess_type(str(target))
            raw = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json()

            if path == "/api/world":
                save_world_config(body, ROOT)
                self._send_json({"ok": True})
                return

            if path == "/api/zone/add":
                cfg = load_world_config(ROOT)
                avail = cfg.get("available_slots", [])
                slot_id = body.get("slot_id") or (avail[0] if avail else None)
                if not slot_id or slot_id not in ZONE_BY_ID:
                    self._send_json({"error": "No unused Sonic 2 zone slots remaining"}, status=400)
                    return
                if slot_id in avail:
                    avail.remove(slot_id)
                title = str(body.get("title", ZONE_BY_ID[slot_id]["default_title"])).upper()[:24]
                levsel = str(body.get("levsel", title))[:14]
                tileset_source = str(body.get("tileset_source", "EHZ"))
                n_acts = max(1, min(2, int(body.get("acts", 1))))
                acts = [
                    {
                        "act": a,
                        "key": f"{slot_id}_{a}",
                        "name": f"Act {a}",
                        "status": "wip",
                        "modified": False,
                    }
                    for a in range(1, n_acts + 1)
                ]
                new_zone = {
                    "id": slot_id,
                    "s2_id": ZONE_BY_ID[slot_id]["s2_id"],
                    "title": title,
                    "levsel": levsel,
                    "status": "wip",
                    "graphics_status": "wip",
                    "tileset_source": tileset_source,
                    "custom": True,
                    "acts": acts,
                }
                cfg["zones"].append(new_zone)
                for a in acts:
                    cfg["campaign_order"].append(a["key"])
                save_world_config(cfg, ROOT)
                self._send_json({"ok": True, "zone": new_zone, "config": cfg})
                return

            if path.startswith("/api/level/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4:
                    _, _, zone_id, act_s = parts
                    act = int(act_s)
                    save_level(zone_id, act, body, ROOT)
                    cfg = load_world_config(ROOT)
                    key = f"{zone_id}_{act}"
                    for z in cfg["zones"]:
                        if z["id"] == zone_id:
                            for a in z["acts"]:
                                if a["key"] == key:
                                    a["modified"] = True
                    save_world_config(cfg, ROOT)
                    self._send_json({"ok": True, "key": key})
                    return

            if path.startswith("/api/tileset/"):
                parts = path.strip("/").split("/")
                if len(parts) == 3:
                    _, _, zone_id = parts
                    save_tileset(zone_id, body, ROOT)
                    self._send_json({"ok": True, "zone_id": zone_id})
                    return

            if path == "/api/build":
                launch = bool(body.get("launch", False))
                proc = subprocess.run(
                    [sys.executable, str(TOOLS_DIR / "build.py")],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                result: dict[str, Any] = {
                    "ok": proc.returncode == 0,
                    "returncode": proc.returncode,
                    "stdout": proc.stdout,
                    "stderr": proc.stderr,
                }
                if proc.returncode == 0 and launch:
                    result["emulator"] = _launch_emulator(ROOT)
                self._send_json(result, status=200 if proc.returncode == 0 else 500)
                return

            if path == "/api/launch":
                self._send_json(_launch_emulator(ROOT))
                return

            self.send_error(HTTPStatus.NOT_FOUND, "Unknown API endpoint")
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Barba Sonic 2 World & Tile Studio web server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-open", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    UI_DIR.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    url = f"http://{args.host}:{args.port}/"
    print(f"Barba Sonic 2 World & Tile Studio running at {url}")
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down studio server.")
        server.server_close()


if __name__ == "__main__":
    main()
