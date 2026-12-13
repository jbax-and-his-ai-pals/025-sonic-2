"""Local HTTP server & ROM build bridge for the Barba Sonic 2 World & Tile Studio."""
from __future__ import annotations

import argparse
import json
import mimetypes
import subprocess
import sys
import webbrowser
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

from studio_data import (  # noqa: E402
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
