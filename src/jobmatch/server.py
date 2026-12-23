"""本地台账服务：让网页能读写 Excel（浏览器自己不能碰本地文件）。

启动：
    python run.py serve            # http://127.0.0.1:8765 自动打开

只用标准库 http.server，不新增依赖，只监听 127.0.0.1，数据不出本机。
"""
from __future__ import annotations

import json
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import load_config, save_keywords
from .ledger import STATUS_PENDING, Ledger, LedgerLocked, load_ledger
from .site import build_payload, display_map, render_html

_LOCK = threading.Lock()          # Excel 是单文件，写入必须串行
_DEFAULT_PORT = 8765


class _Handler(BaseHTTPRequestHandler):
    server_version = "jobmatch/1.0"

    # ---------- 基础 ----------
    def log_message(self, fmt, *args):
        if "/api/" in str(args[0] if args else ""):
            return
        print(f"  {self.address_string()} {fmt % args}")

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, code: int = 200):
        self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            return {}

    # ---------- 路由 ----------
    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            html = render_html(build_payload())
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if path == "/api/jobs":
            return self._json(build_payload())
        if path == "/api/keywords":
            cfg = load_config()
            return self._json({
                "ok": True,
                "keywords": list(cfg["search"].get("keywords") or []),
                "pages": int(cfg["search"].get("pages") or 2),
            })
        if path == "/api/health":
            led = load_ledger()
            data = led.summary()
            data.update({"ok": True, "ledger_exists": led.exists})
            return self._json(data)
        if path == "/api/ledger.xlsx":
            led = load_ledger()
            if not led.path.exists():
                return self._json({"ok": False, "error": "台账还没生成，先在页面上勾一条"}, 404)
            try:
                blob = led.path.read_bytes()
            except OSError as e:
                return self._json({"ok": False, "error": f"读不到台账：{e}"}, 500)
            return self._send(200, blob,
                              "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                              {"Content-Disposition": 'attachment; filename="ledger.xlsx"'})
        self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        if path == "/api/keywords":
            body = self._read_json()
            try:
                with _LOCK:
                    kws = save_keywords(body.get("keywords") or [])
            except ValueError as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            except OSError as e:
                return self._json({"ok": False, "error": f"写 config.yaml 失败：{e}"}, 500)
            return self._json({"ok": True, "keywords": kws,
                               "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M")})
        if path not in ("/api/mark", "/api/bulk"):
            return self._json({"ok": False, "error": "not found"}, 404)
        body = self._read_json()
        ids = body.get("ids") or ([body["id"]] if body.get("id") else [])
        ids = [str(i) for i in ids if i]
        if not ids:
            return self._json({"ok": False, "error": "缺少 id"}, 400)
        status = body.get("status") or ""
        feedback = body.get("feedback")
        note = body.get("note")

        with _LOCK:
            led = Ledger()
            led.load(force=True)          # 先吃进你在 Excel 里的手改，再合并本次操作
            display = display_map(build_payload(with_ledger=False)["jobs"])
            try:
                if not status and (feedback is not None or note is not None):
                    # 只改反馈/备注，不动状态
                    for jid in ids:
                        led.set_fields(jid, feedback=feedback, note=note, display=display)
                    summary = led.summary()
                else:
                    summary = led.decide(ids, status or "投递区",
                                         feedback=feedback, display=display)
            except LedgerLocked as e:
                return self._json({"ok": False, "error": str(e), "locked": True}, 409)
            except ValueError as e:
                return self._json({"ok": False, "error": str(e)}, 400)

        updates = {jid: led.items[jid].as_dict() for jid in ids if jid in led.items}
        for jid in ids:
            if jid not in updates:
                updates[jid] = {"status": STATUS_PENDING, "feedback": "",
                                "applied_at": "", "note": "", "updated_at": ""}
        self._json({"ok": True, "saved_at": summary["saved_at"], "summary": summary,
                    "updates": updates, "ids": ids})


def serve(port: int = _DEFAULT_PORT, open_browser: bool = True,
          host: str = "127.0.0.1") -> None:
    url = f"http://{host}:{port}/"
    try:
        httpd = ThreadingHTTPServer((host, port), _Handler)
    except OSError as e:
        print(f"[!] 端口 {port} 起不来（{e}）。可能已经开着一个看板服务，"
              f"或换个端口：python run.py serve --port 8766")
        return
    try:
        Ledger().ensure()
    except LedgerLocked as e:
        print(f"[!] {e}")
    print(f"台账服务已启动：{url}")
    print(f"  Excel 台账：{Ledger().path}")
    print("  在这个页面里勾选，就会直接写进上面的 Excel；关窗口或 Ctrl+C 结束。")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        httpd.server_close()