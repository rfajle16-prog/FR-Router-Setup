import importlib
import json
import mimetypes
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import adapters as adapters_pkg
from adapters import get_all_adapters, select_adapter
from core.adapter_generator import (
    detect_features_with_adapter,
    generate_custom_adapter,
    inspect_router_signature,
)
from core.gateway import detect_gateway


class RouterController:
    def __init__(self):
        self.lock = threading.RLock()
        self.gw_ip = None
        self.base_url = None
        self.init_html = ""
        self.init_headers = {}
        self.adapter = None
        self.saved_view = {}
        self.clients = []
        self.need_manual_login = False
        self.login_mode = "user_pass"
        self.last_error = ""

    def get_state(self):
        with self.lock:
            return {
                "connected": bool(self.adapter and getattr(self.adapter, "_logged_in", False)),
                "gw_ip": self.gw_ip,
                "adapter_name": self.adapter.name if self.adapter else None,
                "saved_view": self.saved_view,
                "clients": self.clients,
                "adapters": [c.name for c in get_all_adapters()],
                "need_manual_login": self.need_manual_login,
                "login_mode": self.login_mode,
                "error": self.last_error,
            }

    def connect(self, username=None, password=None):
        with self.lock:
            self.last_error = ""
            self.need_manual_login = False
            if username is not None or password is not None:
                if not self.adapter:
                    gw_ip, base_url, html, headers = detect_gateway()
                    if not gw_ip:
                        self.last_error = "Gateway IP পাওয়া যায়নি। রাউটারের Wi-Fi কানেক্ট করুন।"
                        return self.get_state()
                    self.gw_ip, self.base_url, self.init_html, self.init_headers = gw_ip, base_url, html, headers
                    self.adapter = select_adapter(base_url, html, headers)
                if not self.adapter:
                    self.last_error = "সাপোর্টেড অ্যাডাপ্টার পাওয়া যায়নি।"
                    return self.get_state()
                try:
                    ok = self.adapter.login(username or "", password or "")
                except Exception as e:
                    self.last_error = str(e)
                    return self.get_state()
                if not ok:
                    self.need_manual_login = True
                    self.login_mode = self.adapter.login_prompt_mode(self.init_html)
                    self.last_error = "ইউজারনেম বা পাসওয়ার্ড সঠিক নয়।"
                    return self.get_state()
                return self._refresh_locked()

            gw_ip, base_url, html, headers = detect_gateway()
            if not gw_ip:
                self.gw_ip = None
                self.adapter = None
                self.saved_view = {}
                self.clients = []
                self.last_error = "Gateway IP পাওয়া যায়নি। রাউটারের Wi-Fi চেক করুন।"
                return self.get_state()

            self.gw_ip, self.base_url, self.init_html, self.init_headers = gw_ip, base_url, html, headers
            adapter = select_adapter(base_url, html, headers)
            if not adapter:
                self.adapter = None
                self.saved_view = {}
                self.clients = []
                self.last_error = f"Gateway {gw_ip}-এর জন্য কোনো বিল্ট-ইন অ্যাডাপ্টার মেলেনি। Settings → New Adapter দেখুন।"
                return self.get_state()

            self.adapter = adapter
            try:
                ok, _ = adapter.smart_login(manual_prompt_fn=None)
            except Exception as e:
                self.last_error = str(e)
                return self.get_state()

            if not ok:
                self.need_manual_login = True
                self.login_mode = adapter.login_prompt_mode(html)
                return self.get_state()

            return self._refresh_locked()

    def _refresh_locked(self):
        if not self.adapter or not getattr(self.adapter, "_logged_in", False):
            self.last_error = "রাউটারে লগইন করা নেই।"
            return self.get_state()
        self.saved_view = self.adapter.get_saved_view()
        self.clients = self.adapter.get_clients()
        self.last_error = ""
        return self.get_state()

    def refresh(self):
        with self.lock:
            try:
                return self._refresh_locked()
            except Exception as e:
                self.last_error = str(e)
                return self.get_state()

    def logout(self):
        with self.lock:
            if self.adapter:
                try:
                    self.adapter.logout()
                except Exception:
                    pass
            self.adapter = None
            self.saved_view = {}
            self.clients = []
            self.need_manual_login = False
            self.last_error = ""
            return self.get_state()

    def full_reload(self):
        with self.lock:
            self.logout()
            try:
                importlib.reload(adapters_pkg)
            except Exception:
                pass
            return self.connect()

    def apply_setup(self, data):
        with self.lock:
            if not self.adapter:
                raise RuntimeError("Router not connected")
            mode = data.get("mode", "PPPoE")
            ssid24 = (data.get("ssid_24") or "").strip()
            pass24 = data.get("wifi_pass_24") or ""
            ssid5 = (data.get("ssid_5g") or "").strip() or None
            pass5 = data.get("wifi_pass_5g") or None

            if mode == "PPPoE":
                self.adapter.setup_pppoe(
                    (data.get("pppoe_user") or "").strip(),
                    data.get("pppoe_pass") or "",
                    ssid24, pass24, ssid5, pass5, apply_rules=False,
                )
            else:
                self.adapter.setup_dynamic_ip(
                    ssid24, pass24, ssid5, pass5, apply_rules=False,
                )

            self.adapter.apply_backend_rules(
                toggle_firewall=bool(data.get("toggle_firewall", True)),
                enable_remote=True if data.get("enable_remote", True) else None,
                forbid_wan_ping=data.get("forbid_wan_ping"),
                timezone="+06:00" if data.get("timezone_dhaka", True) else None,
            )
            return self._refresh_locked()

    def toggle_client(self, mac, block):
        with self.lock:
            if not self.adapter:
                raise RuntimeError("Router not connected")
            if block:
                self.adapter.block_client(mac)
            else:
                self.adapter.unblock_client(mac)
            return self._refresh_locked()

    def system_action(self, action):
        with self.lock:
            if not self.adapter:
                raise RuntimeError("Router not connected")
            if action == "reboot":
                self.adapter.reboot()
                return {"ok": True, "message": "রাউটার রিবুট হচ্ছে (প্রায় ১ মিনিট সময় লাগবে)..."}
            elif action == "factory_reset":
                self.adapter.factory_reset()
                return {"ok": True, "message": "ফ্যাক্টরি রিসেট শুরু হয়েছে!"}
            raise ValueError("Unknown system action")

    def scan_new_adapter(self):
        with self.lock:
            gw_ip, base_url, html, headers = detect_gateway()
            if not gw_ip:
                raise RuntimeError("Gateway IP পাওয়া যায়নি।")
            sig = inspect_router_signature(base_url, html, headers)
            features = detect_features_with_adapter(self.adapter) if self.adapter else {}
            return {"signature": sig, "features": features}

    def save_new_adapter(self, sig, features):
        with self.lock:
            manifest, jpath, ppath = generate_custom_adapter(sig, features)
            importlib.reload(adapters_pkg)
            return {"ok": True, "file": os.path.basename(ppath), "state": self.get_state()}


CONTROLLER = RouterController()


def make_handler(web_dir, assets_dir):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_json(self, code, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw)

        def _serve_file(self, base, rel_path):
            safe = os.path.normpath(rel_path).lstrip("/\\")
            full = os.path.abspath(os.path.join(base, safe))
            if not full.startswith(os.path.abspath(base)) or not os.path.isfile(full):
                self.send_error(404)
                return
            ctype, _ = mimetypes.guess_type(full)
            with open(full, "rb") as f:
                data = f.read()
            if data.startswith(b"\xff\xd8\xff"):
                ctype = "image/jpeg"
            elif data.startswith(b"\x89PNG"):
                ctype = "image/png"
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/state":
                self._send_json(200, CONTROLLER.get_state())
            elif path.startswith("/assets/"):
                self._serve_file(assets_dir, path[len("/assets/"):])
            elif path == "/" or path == "/index.html":
                self._serve_file(web_dir, "index.html")
            else:
                self._serve_file(web_dir, path.lstrip("/"))

        def do_POST(self):
            path = urlparse(self.path).path
            try:
                body = self._read_json()
                if path == "/api/connect":
                    self._send_json(200, CONTROLLER.connect(body.get("username"), body.get("password")))
                elif path == "/api/refresh":
                    self._send_json(200, CONTROLLER.refresh())
                elif path == "/api/reload":
                    self._send_json(200, CONTROLLER.full_reload())
                elif path == "/api/logout":
                    self._send_json(200, CONTROLLER.logout())
                elif path == "/api/setup":
                    self._send_json(200, CONTROLLER.apply_setup(body))
                elif path == "/api/client/toggle":
                    self._send_json(200, CONTROLLER.toggle_client(body["mac"], bool(body["block"])))
                elif path == "/api/system":
                    self._send_json(200, CONTROLLER.system_action(body.get("action")))
                elif path == "/api/adapter/scan":
                    self._send_json(200, CONTROLLER.scan_new_adapter())
                elif path == "/api/adapter/save":
                    self._send_json(200, CONTROLLER.save_new_adapter(body["signature"], body.get("features", {})))
                else:
                    self._send_json(404, {"error": "Not found"})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})

    return Handler


def start_server(port=8765):
    web_dir = os.path.join(BASE_DIR, "web")
    assets_dir = os.path.join(BASE_DIR, "assets")
    handler = make_handler(web_dir, assets_dir)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    actual_port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, actual_port
