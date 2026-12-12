#!/usr/bin/env python3
"""Pascomtrol local server - source reconstruction compatible with current SSE web UI.

HTTP endpoints:
  GET  /, /controle.html, /tela.html, /api/health, /events
  POST /api/command

Uses only Python standard library. Designed for LAN use on a trusted private network.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import queue
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config" / "config.json"
WEB_DIR = APP_DIR / "web"
DEFAULT_CONFIG = {"nome": "Paróquia São João Batista", "cidade": "Bragança - PA", "logo": "", "host": "0.0.0.0", "porta": 8787, "nome_local": "pascom"}

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("pascomtrol")

class EventHub:
    """Fan-out SSE broadcaster. Each connected OBS browser gets its own queue."""
    def __init__(self):
        self._clients: set[queue.Queue[str]] = set()
        self._lock = threading.Lock()

    def subscribe(self) -> queue.Queue[str]:
        q: queue.Queue[str] = queue.Queue(maxsize=100)
        with self._lock:
            self._clients.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[str]) -> None:
        with self._lock:
            self._clients.discard(q)

    def publish(self, payload: dict) -> None:
        message = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(message)
            except queue.Full:
                # A slow/disconnected browser should not block operator controls.
                try:
                    q.get_nowait()
                    q.put_nowait(message)
                except (queue.Empty, queue.Full):
                    pass

HUB = EventHub()


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            cfg.update(raw)
    except FileNotFoundError:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        save_config(cfg)
    except Exception as exc:
        log.warning("Não foi possível ler config.json; usando padrões: %s", exc)
    try:
        cfg["porta"] = int(cfg.get("porta", 8787))
        if not (1 <= cfg["porta"] <= 65535):
            cfg["porta"] = 8787
    except (TypeError, ValueError):
        cfg["porta"] = 8787
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def lan_ipv4() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))
        return s.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        s.close()

class PascomHandler(BaseHTTPRequestHandler):
    server_version = "PascomtrolSource/1.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        log.info("%s - %s", self.address_string(), fmt % args)

    def _send(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8", extra: dict | None = None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict):
        self._send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path in ("/api/health", "/health"):
            return self._json(200, {"ok": True, "service": "Pascomtrol", "transport": "SSE"})
        if path == "/events":
            return self._events()
        if path in ("/", ""):
            path = "/controle.html"
        return self._static(path)

    def _static(self, url_path: str):
        relative = url_path.lstrip("/")
        candidate = (WEB_DIR / relative).resolve()
        try:
            candidate.relative_to(WEB_DIR.resolve())
        except ValueError:
            return self._json(403, {"ok": False, "error": "forbidden"})
        if not candidate.is_file():
            return self._json(404, {"ok": False, "error": "not_found"})
        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"
        try:
            data = candidate.read_bytes()
            self._send(200, data, content_type, {"Cache-Control": "no-cache" if candidate.suffix in (".html", ".js", ".css") else "public, max-age=300"})
        except OSError:
            self._json(500, {"ok": False, "error": "read_error"})

    def _events(self):
        client = HUB.subscribe()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            self.wfile.write(b": Pascomtrol SSE conectado\n\n")
            self.wfile.flush()
            while True:
                try:
                    message = client.get(timeout=15)
                    packet = ("data: " + message + "\n\n").encode("utf-8")
                except queue.Empty:
                    packet = b": keep-alive\n\n"
                self.wfile.write(packet)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            HUB.unsubscribe(client)

    def do_POST(self):
        if urlparse(self.path).path != "/api/command":
            return self._json(404, {"ok": False, "error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > 64 * 1024:
            return self._json(413, {"ok": False, "error": "invalid_body_size"})
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self._json(400, {"ok": False, "error": "invalid_json"})
        if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
            return self._json(400, {"ok": False, "error": "invalid_command"})
        HUB.publish(payload)
        return self._json(200, {"ok": True})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()


def main():
    cfg = load_config()
    host, port = str(cfg.get("host", "0.0.0.0")), int(cfg["porta"])
    if not WEB_DIR.is_dir():
        log.error("Pasta web não encontrada: %s", WEB_DIR)
        raise SystemExit(2)
    httpd = ThreadingHTTPServer((host, port), PascomHandler)
    httpd.daemon_threads = True
    httpd.timeout = 1
    ip = lan_ipv4()
    print("=" * 58)
    print(" PASCOMTROL — SERVIDOR LOCAL (CÓDIGO-FONTE)")
    print("=" * 58)
    print(f" Computador: http://localhost:{port}")
    print(f" Rede local: http://{ip}:{port}")
    print(f" Tela OBS:   http://localhost:{port}/tela.html")
    print(" API SSE:    /events")
    print(" Para encerrar: Ctrl+C")
    print("=" * 58, flush=True)
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nEncerrando Pascomtrol...")
    finally:
        httpd.server_close()

if __name__ == "__main__":
    main()
