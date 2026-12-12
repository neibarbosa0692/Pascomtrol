#!/usr/bin/env python3
"""Pascomtrol local server.

HTTP:
  GET  /, /controle.html, /tela.html
  GET  /api/health, /api/state, /events
  POST /api/command

The server keeps the latest visual state in memory and replays it to every
new SSE subscriber. This lets OBS recover its overlays after a reconnect.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import queue
import re
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_FILE = APP_DIR / "config" / "config.json"
MOMENTS_FILE = APP_DIR / "config" / "moments_state.json"
WEB_DIR = APP_DIR / "web"
DEFAULT_CONFIG = {
    "nome": "Paróquia São João Batista",
    "cidade": "Bragança - PA",
    "logo": "",
    "host": "0.0.0.0",
    "porta": 8787,
    "nome_local": "pascomtrol",
}
MAX_COMMAND_BYTES = 64 * 1024
MAX_SSE_QUEUE = 100
MOMENTS_STATE_LOCK = threading.RLock()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("pascomtrol")


class EventHub:
    """Thread-safe SSE fan-out with a replayable current visual state."""

    def __init__(self) -> None:
        self._clients: set[queue.Queue[str]] = set()
        self._lock = threading.RLock()
        self._color: dict | None = {"type": "SET_COLOR", "color": "verde"}
        self._lower_third: dict | None = None
        self._reading: dict | None = None
        self._animation_settings: dict | None = None
        self._moments_state: dict = {"active_index": -1, "completed_indices": [], "active_title": "", "active_subtitle": "", "updated_at": 0}

    def _snapshot_locked(self) -> list[dict]:
        snapshot = []
        if self._color:
            snapshot.append(dict(self._color))
        if self._animation_settings:
            snapshot.append(dict(self._animation_settings))
        if self._lower_third:
            snapshot.append(dict(self._lower_third))
        if self._reading:
            snapshot.append(dict(self._reading))
        snapshot.append({"type": "MOMENTS_STATE", **self._moments_state})
        return snapshot

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "color": self._color.get("color", "verde") if self._color else "verde",
                "lower_third": dict(self._lower_third) if self._lower_third else None,
                "reading": dict(self._reading) if self._reading else None,
                "animation_settings": dict(self._animation_settings) if self._animation_settings else None,
                "connected_screens": len(self._clients),
                "moments": dict(self._moments_state),
            }

    def subscribe(self) -> queue.Queue[str]:
        client: queue.Queue[str] = queue.Queue(maxsize=MAX_SSE_QUEUE)
        with self._lock:
            # Queue the snapshot before registering the client. This prevents a
            # live command from overtaking the initial replay.
            for message in self._snapshot_locked():
                client.put_nowait(json.dumps(message, ensure_ascii=False, separators=(",", ":")))
            self._clients.add(client)
        return client

    def unsubscribe(self, client: queue.Queue[str]) -> None:
        with self._lock:
            self._clients.discard(client)

    def publish(self, payload: dict) -> None:
        message = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            kind = payload.get("type")
            if kind == "SET_COLOR":
                self._color = dict(payload)
            elif kind == "SHOW_LOWER_THIRD":
                self._lower_third = dict(payload)
                if payload.get("color"):
                    self._color = {"type": "SET_COLOR", "color": payload["color"]}
            elif kind == "HIDE_LOWER_THIRD":
                self._lower_third = None
            elif kind == "SHOW_READING":
                self._reading = dict(payload)
                if payload.get("color"):
                    self._color = {"type": "SET_COLOR", "color": payload["color"]}
            elif kind == "HIDE_READING":
                self._reading = None
            elif kind == "SET_ANIMATION_SETTINGS":
                self._animation_settings = dict(payload)
            elif kind == "MOMENTS_STATE":
                self._moments_state = {
                    "active_index": int(payload.get("active_index", -1)),
                    "completed_indices": sorted({int(i) for i in payload.get("completed_indices", []) if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < 100}),
                    "active_title": str(payload.get("active_title", ""))[:200],
                    "active_subtitle": str(payload.get("active_subtitle", ""))[:300],
                    "updated_at": int(payload.get("updated_at", time.time())),
                }

            clients = list(self._clients)
            for client in clients:
                try:
                    client.put_nowait(message)
                except queue.Full:
                    # Discard one stale queued event rather than blocking the
                    # control panel. The newest state is also replayable.
                    try:
                        client.get_nowait()
                        client.put_nowait(message)
                    except (queue.Empty, queue.Full):
                        log.warning("Fila SSE cheia; evento descartado para uma tela lenta.")


HUB = EventHub()


def save_config(config: dict) -> None:
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def load_config() -> dict:
    config = dict(DEFAULT_CONFIG)
    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as stream:
            stored = json.load(stream)
        if isinstance(stored, dict):
            config.update(stored)
    except FileNotFoundError:
        save_config(config)
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("Não foi possível ler config.json; usando padrões: %s", exc)

    try:
        port = int(config.get("porta", 8787))
        config["porta"] = port if 1 <= port <= 65535 else 8787
    except (TypeError, ValueError):
        config["porta"] = 8787
    host = config.get("host", "0.0.0.0")
    config["host"] = host if isinstance(host, str) and host else "0.0.0.0"
    local_name = str(config.get("nome_local", "pascomtrol")).strip().lower().removesuffix(".local")
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", local_name):
        log.warning("Nome local inválido; usando pascomtrol.local")
        local_name = "pascomtrol"
    config["nome_local"] = local_name
    return config


def load_moments_state() -> dict:
    default = {"active_index": -1, "completed_indices": [], "active_title": "", "active_subtitle": "", "updated_at": 0}
    try:
        raw = json.loads(MOMENTS_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict): return default
        active = raw.get("active_index", -1)
        completed = raw.get("completed_indices", [])
        if not isinstance(active, int) or isinstance(active, bool) or active < -1 or active >= 100: active = -1
        if not isinstance(completed, list): completed = []
        clean = sorted({i for i in completed if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < 100})
        if active in clean: active = -1
        return {"active_index": active, "completed_indices": clean, "active_title": str(raw.get("active_title", ""))[:200], "active_subtitle": str(raw.get("active_subtitle", ""))[:300], "updated_at": int(raw.get("updated_at", 0) or 0)}
    except FileNotFoundError:
        return default
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        log.warning("Não foi possível carregar o roteiro salvo: %s", exc)
        return default

def save_moments_state(state: dict) -> None:
    MOMENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = MOMENTS_FILE.with_suffix(".tmp")
    temp_file.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_file.replace(MOMENTS_FILE)

def lan_ipv4() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 80))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


def start_mdns(name: str, ip: str, port: int):
    """Announce the server hostname and HTTP service on the local network."""
    try:
        from zeroconf import IPVersion, ServiceInfo, Zeroconf
    except ImportError:
        log.warning("mDNS indisponível: instale as dependências de requirements.txt.")
        return None

    hostname = name + ".local."
    service_type = "_http._tcp.local."
    service_name = "Pascomtrol HTTP (" + name + ")." + service_type
    zeroconf = None
    try:
        info = ServiceInfo(
            service_type,
            service_name,
            addresses=[socket.inet_aton(ip)],
            port=port,
            properties={"path": "/", "app": "Pascomtrol"},
            server=hostname,
        )
        zeroconf = Zeroconf(ip_version=IPVersion.V4Only)
        zeroconf.register_service(info)
        log.info("Endereço na rede: http://%s:%s", hostname.rstrip("."), port)
        return zeroconf, info
    except Exception as exc:
        log.warning("Não foi possível anunciar o endereço mDNS %s: %s", hostname, exc)
        if zeroconf is not None:
            zeroconf.close()
        return None


class PascomHandler(BaseHTTPRequestHandler):
    server_version = "Pascomtrol/1.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        log.info("%s - %s", self.address_string(), fmt % args)

    def send_bytes(self, status: int, body: bytes, content_type: str = "application/json; charset=utf-8", headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_bytes(status, body)

    def do_GET(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path in ("/api/health", "/health"):
            return self.send_json(200, {
                "ok": True,
                "service": "Pascomtrol",
                "transport": "SSE",
                "connected_screens": HUB.snapshot()["connected_screens"],
            })
        if path == "/api/state":
            return self.send_json(200, HUB.snapshot())
        if path == "/api/moments":
            return self.send_json(200, HUB.snapshot()["moments"])
        if path == "/events":
            return self.stream_events()
        if path in ("", "/"):
            path = "/controle.html"
        self.serve_static(path)

    def serve_static(self, url_path: str) -> None:
        candidate = (WEB_DIR / url_path.lstrip("/")).resolve()
        try:
            candidate.relative_to(WEB_DIR.resolve())
        except ValueError:
            return self.send_json(403, {"ok": False, "error": "forbidden"})
        if not candidate.is_file():
            return self.send_json(404, {"ok": False, "error": "not_found"})

        content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
            content_type += "; charset=utf-8"
        try:
            self.send_bytes(
                200,
                candidate.read_bytes(),
                content_type,
                {"Cache-Control": "no-cache" if candidate.suffix.lower() in (".html", ".js", ".css") else "public, max-age=300"},
            )
        except OSError:
            self.send_json(500, {"ok": False, "error": "read_error"})

    def stream_events(self) -> None:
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

    def do_POST(self) -> None:
        request_path = urlparse(self.path).path
        if request_path not in ("/api/command", "/api/moments"):
            return self.send_json(404, {"ok": False, "error": "not_found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0:
            return self.send_json(400, {"ok": False, "error": "empty_body"})
        if length > MAX_COMMAND_BYTES:
            return self.send_json(413, {"ok": False, "error": "invalid_body_size"})

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return self.send_json(400, {"ok": False, "error": "invalid_json"})
        if not isinstance(payload, dict):
            return self.send_json(400, {"ok": False, "error": "invalid_payload"})

        if request_path == "/api/moments":
            active = payload.get("active_index", -1)
            completed = payload.get("completed_indices", [])
            if not isinstance(active, int) or isinstance(active, bool) or active < -1 or active >= 100:
                return self.send_json(400, {"ok": False, "error": "invalid_active_index"})
            if not isinstance(completed, list) or any(not isinstance(i, int) or isinstance(i, bool) or i < 0 or i >= 100 for i in completed):
                return self.send_json(400, {"ok": False, "error": "invalid_completed_indices"})
            clean_completed = sorted(set(completed))
            if active in clean_completed:
                return self.send_json(400, {"ok": False, "error": "active_moment_already_completed"})
            title = payload.get("active_title", "")
            subtitle = payload.get("active_subtitle", "")
            if not isinstance(title, str) or not isinstance(subtitle, str):
                return self.send_json(400, {"ok": False, "error": "invalid_active_text"})
            state = {"active_index": active, "completed_indices": clean_completed, "active_title": title[:200], "active_subtitle": subtitle[:300], "updated_at": int(time.time())}
            try:
                with MOMENTS_STATE_LOCK:
                    save_moments_state(state)
                    HUB.publish({"type": "MOMENTS_STATE", **state})
            except OSError as exc:
                log.exception("Falha ao salvar roteiro dos momentos")
                return self.send_json(500, {"ok": False, "error": "save_failed", "detail": str(exc)})
            return self.send_json(200, {"ok": True, **state})

        if not isinstance(payload.get("type"), str) or not payload["type"].strip():
            return self.send_json(400, {"ok": False, "error": "invalid_command"})
        HUB.publish(payload)
        return self.send_json(200, {"ok": True})

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()


def main() -> None:
    config = load_config()
    saved_moments = load_moments_state()
    HUB.publish({"type": "MOMENTS_STATE", **saved_moments})
    if saved_moments["active_index"] >= 0 and saved_moments.get("active_title"):
        HUB.publish({"type": "SHOW_LOWER_THIRD", "title": saved_moments["active_title"], "subtitle": saved_moments.get("active_subtitle", "")})
    host, port = config["host"], config["porta"]
    if not WEB_DIR.is_dir():
        log.error("Pasta web não encontrada: %s", WEB_DIR)
        raise SystemExit(2)

    try:
        httpd = ThreadingHTTPServer((host, port), PascomHandler)
    except OSError as exc:
        log.error("Não foi possível iniciar o servidor em %s:%s: %s", host, port, exc)
        raise SystemExit(1) from exc

    httpd.daemon_threads = True
    ip = lan_ipv4()
    mdns = start_mdns(config["nome_local"], ip, port)
    print("=" * 58)
    print(" PASCOMTROL — SERVIDOR LOCAL")
    print("=" * 58)
    print(f" Computador: http://localhost:{port}")
    print(f" Rede local: http://{ip}:{port}")
    print(" Nome fixo:  http://" + config["nome_local"] + ".local:" + str(port) if mdns else " Nome fixo:  mDNS indisponível")
    print(f" Tela OBS:   http://localhost:{port}/tela.html")
    print(" API estado: /api/state")
    print(" Para encerrar: Ctrl+C")
    print("=" * 58, flush=True)
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\nEncerrando Pascomtrol...")
    finally:
        httpd.server_close()
        if mdns:
            try:
                mdns[0].unregister_service(mdns[1])
                mdns[0].close()
            except Exception as exc:
                log.warning("Falha ao encerrar anúncio mDNS: %s", exc)


if __name__ == "__main__":
    main()
