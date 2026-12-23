"""浏览器会话层：复用本机真实 Chrome 的登录态（CDP），不做指纹伪造。

核心思路：不模拟浏览器，而是**真的用你的浏览器**。
- 独立 user-data-dir → 登录一次，长期复用，减少"异地/多次登录"触发风控
- 页面内 fetch → 请求由浏览器自己发出，自带真实 UA / TLS 指纹 / 签名 cookie
"""
from __future__ import annotations

import base64
import json
import os
import random
import socket
import struct
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlparse

from .config import ROOT, env_no_proxy, profile_dir

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


class BrowserError(RuntimeError):
    pass


def find_browser(kind: str = "chrome") -> str:
    paths = EDGE_PATHS if kind == "edge" else CHROME_PATHS
    for p in paths:
        if Path(p).exists():
            return p
    alt = CHROME_PATHS if kind == "edge" else EDGE_PATHS
    for p in alt:
        if Path(p).exists():
            return p
    raise BrowserError("没找到 Chrome 或 Edge，请先安装其中一个。")


def port_open(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.6)
        return s.connect_ex((host, port)) == 0


def instance_is_headless(port: int) -> bool | None:
    """探测 9222 端口上那个 Chrome 是不是无头模式。None = 探测不到。"""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/json/version", timeout=3) as r:
            info = json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        return None
    blob = f"{info.get('Browser', '')} {info.get('User-Agent', '')}".lower()
    return "headless" in blob


def kill_instance(profile: Path) -> None:
    """只关掉使用本项目 profile 的那只浏览器，不动你日常用的 Chrome。"""
    if os.name != "nt":
        return
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='chrome.exe' or Name='msedge.exe'\" | "
        f"Where-Object {{ $_.CommandLine -like '*{profile}*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, timeout=30)
    except Exception:
        pass


def wait_port_closed(port: int, timeout: float = 12.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout:
        if not port_open(port):
            return True
        time.sleep(0.4)
    return not port_open(port)


def site_profile(cfg: dict, site: str | None = None) -> tuple[int, Path]:
    """按站点取 (调试端口, 配置目录)。

    为什么要分开：BOSS 必须登录才能拿到明文薪资（它自己就是这么设计的），
    而猎聘在**登录态 + CDP** 下会触发 lp-security 检测、页面自我跳转到 about:blank；
    未登录的独立 profile 反而能正常渲染。所以两站各用一套 profile 和端口。
    """
    c = cfg["collector"]
    profiles = c.get("profiles") or {}
    p = (profiles.get(site) if site else None) or {}
    port = int(p.get("port") or c.get("port") or 9222)
    raw = p.get("dir") or c.get("profile_dir") or ".browser-profile"
    pdir = Path(raw)
    if not pdir.is_absolute():
        pdir = ROOT / pdir
    return port, pdir


def launch_browser(cfg: dict, url: str = "about:blank", site: str | None = None) -> None:
    """后台拉起一个带调试端口的独立 Chrome（不影响你日常用的 Chrome）。"""
    port, pdir = site_profile(cfg, site)
    want_headless = bool(cfg["collector"].get("headless"))

    if port_open(port):
        running_headless = instance_is_headless(port)
        if running_headless is not None and running_headless != want_headless:
            print(f"[browser] 端口 {port} 上跑的是"
                  f"{'无头' if running_headless else '有界面'}实例，与本次要求不符，先关掉它…")
            kill_instance(pdir)
            wait_port_closed(port)
        if port_open(port):
            return

    exe = find_browser(cfg["collector"].get("browser", "chrome"))
    pdir.mkdir(parents=True, exist_ok=True)
    args = [
        exe,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={pdir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-blink-features=AutomationControlled",
        "--disable-features=Translate",
        "--lang=zh-CN",
    ]
    if cfg["collector"].get("headless"):
        args.append("--headless=new")
        args.append("--window-size=1600,1200")
    else:
        args.append("--start-maximized")
    args.append(url)
    flags = 0
    if os.name == "nt":
        flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen(args, creationflags=flags, close_fds=True)
    for _ in range(40):
        if port_open(port):
            return
        time.sleep(0.5)
    raise BrowserError(
        f"浏览器调试端口 {port} 未就绪。若已有 Chrome 占用了该 profile，"
        "请先关掉它再重试。"
    )


CHALLENGE_MARKERS = (
    "请进行安全验证", "行为异常", "滑动验证", "人机验证", "点击验证",
    "访问频繁", "检测到异常", "操作过于频繁", "安全中心发现",
    "环境异常", "存在异常", "完成验证后",
)


def body_text(page, limit: int = 3000) -> str:
    try:
        return page.evaluate("(n) => (document.body.innerText || '').slice(0, n)", limit) or ""
    except Exception:
        return ""


def is_challenge(page) -> bool:
    t = body_text(page)
    return any(m in t for m in CHALLENGE_MARKERS)


class CdpPage:
    """最小页面包装：全部走原始 CDP Runtime.evaluate / Page.navigate。

    为什么需要：BOSS 网页脚本会检测 Playwright 的 evaluate 注入（绑定脚本），
    一旦发现就把页面自己跳成 about:blank（用户看到的就是白页/环境异常）。
    改用原始 CDP 通道后页面能正常渲染，人机验证和扫码登录也就能正常显示。
    """

    def __init__(self, raw_page, cdp):
        self._raw = raw_page
        self._cdp = cdp
        self._url = ""
        try:
            self._url = raw_page.url or ""
        except Exception:
            pass

    @property
    def url(self) -> str:
        try:
            v = self.evaluate("() => location.href")
            if isinstance(v, str) and v:
                self._url = v
        except Exception:
            pass
        return self._url

    def title(self) -> str:
        try:
            return str(self.evaluate("() => document.title") or "")
        except Exception:
            return ""

    def evaluate(self, script: str, arg: Any = None):
        if arg is not None:
            expr = f"({script})({json.dumps(arg, ensure_ascii=False)})"
        else:
            expr = f"({script})()"
        res = self._cdp.send("Runtime.evaluate", {
            "expression": expr,
            "returnByValue": True,
            "awaitPromise": True,
            "userGesture": True,
        })
        if res.get("exceptionDetails"):
            ed = res["exceptionDetails"]
            desc = ((ed.get("exception") or {}).get("description")
                    or ed.get("text") or "CDP evaluate error")
            raise RuntimeError(str(desc))
        return (res.get("result") or {}).get("value")

    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 45000):
        self._cdp.send("Page.navigate", {"url": url})
        self._url = url
        time.sleep(0.4)
        t0 = time.time()
        while time.time() - t0 < timeout / 1000.0:
            try:
                state = self.evaluate("() => document.readyState")
                if state in ("interactive", "complete"):
                    return self
            except Exception:
                pass
            time.sleep(0.3)
        return self

    def bring_to_front(self):
        try:
            self._cdp.send("Page.bringToFront")
        except Exception:
            pass

    def close(self):
        try:
            self._raw.close()
        except Exception:
            pass


class RawCDP:
    """极简原生 CDP WebSocket 客户端（Boss 专用，完全不经过 Playwright）。

    背景：BOSS 网页脚本会检测 Playwright 注入的绑定脚本，发现后把页面自己跳成
    about:blank（表现就是「环境异常」/白屏、看不到扫码和验证界面）。
    直接用原生 CDP 发 Page.navigate / Runtime.evaluate，页面表现和真人 Chrome 一致。
    """

    def __init__(self, port: int, timeout: float = 30.0):
        import urllib.request

        self.timeout = timeout
        self._id = 0
        self._buf = b""
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/json", timeout=5) as r:
            targets = json.loads(r.read().decode("utf-8", "ignore"))
        page = next((t for t in targets if t.get("type") == "page"), None)
        if page is None:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT")
            with opener.open(req, timeout=5) as r:
                page = json.loads(r.read().decode("utf-8", "ignore"))
        u = urlparse(page["webSocketDebuggerUrl"])
        self._sock = socket.create_connection((u.hostname, u.port), timeout=10)
        key = base64.b64encode(os.urandom(16)).decode()
        path = u.path + (("?" + u.query) if u.query else "")
        req_txt = (f"GET {path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\n"
                   "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self._sock.sendall(req_txt.encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = self._sock.recv(4096)
            if not chunk:
                raise BrowserError("CDP WebSocket 握手失败")
            resp += chunk
        self._buf = resp.split(b"\r\n\r\n", 1)[1]

    def _send_frame(self, payload: bytes, opcode: int = 1) -> None:
        mask = os.urandom(4)
        n = len(payload)
        head = bytearray([0x80 | opcode])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        head += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self._sock.sendall(bytes(head) + masked)

    def _read_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self._sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                raise BrowserError("CDP 连接已断开")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _recv_message(self) -> str:
        data = b""
        while True:
            h = self._read_exact(2)
            fin = h[0] & 0x80
            opcode = h[0] & 0x0F
            masked = h[1] & 0x80
            ln = h[1] & 0x7F
            if ln == 126:
                ln = struct.unpack(">H", self._read_exact(2))[0]
            elif ln == 127:
                ln = struct.unpack(">Q", self._read_exact(8))[0]
            mask = self._read_exact(4) if masked else None
            payload = self._read_exact(ln)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 9:      # ping
                self._send_frame(payload, 10)
                continue
            if opcode == 10:     # pong
                continue
            if opcode == 8:      # close
                raise BrowserError("CDP 连接被关闭")
            data += payload
            if fin:
                return data.decode("utf-8", "ignore")

    def send(self, method: str, params: dict | None = None, timeout: float | None = None) -> dict:
        self._id += 1
        mid = self._id
        self._send_frame(json.dumps({"id": mid, "method": method, "params": params or {}}).encode())
        deadline = time.time() + (timeout or self.timeout)
        while True:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise BrowserError(f"CDP 超时：{method}")
            self._sock.settimeout(remaining)
            msg = json.loads(self._recv_message())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise BrowserError(f"CDP {method} 失败：{msg['error']}")
                return msg.get("result") or {}

    def close(self) -> None:
        try:
            self._send_frame(b"", 8)
        except Exception:
            pass
        try:
            self._sock.close()
        except Exception:
            pass


class Session:
    """一次命令一个会话；退出时只断开连接，浏览器窗口保留（登录态持续）。"""

    def __init__(self, cfg: dict, site: str | None = None):
        self.cfg = cfg
        self.site = site
        self._pw = None
        self.browser = None
        self.page = None

    def __enter__(self) -> "Session":
        env_no_proxy()
        launch_browser(self.cfg, site=self.site)
        port, _ = site_profile(self.cfg, self.site)
        self._pw = None
        self.browser = None
        self._raw = None
        self._rawcdp = None
        self._cdp = None
        self._reused = False
        if self.site == "boss":
            # BOSS 全程走原生 CDP（不接 Playwright），避免其反自动化脚本把页面跳成 about:blank
            self._rawcdp = RawCDP(port)
            self.page = CdpPage(None, self._rawcdp)
            return self

        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self.browser = self._pw.chromium.connect_over_cdp(
            f"http://127.0.0.1:{port}", timeout=20000
        )
        ctx = self.browser.contexts[0] if self.browser.contexts else self.browser.new_context()
        # 自动化用独立标签页，避免把你正在手动操作的页面导航走
        self._raw = ctx.new_page()
        self._raw.set_default_timeout(30000)
        self.page = self._raw
        self._install_blocker()
        return self

    def _install_blocker(self) -> None:
        """按站点拦掉风控/检测脚本。

        猎聘的 lp-security（fe-lib-pc/v6/security/*.js + tencent-device-sdk）是纯前端判定：
        它一旦认为当前是自动化，就让页面自己跳 about:blank，业务接口一个都不发。
        把这段脚本在请求阶段直接 abort 掉，页面就恢复正常，列表数据照常渲染。
        """
        patterns = list(self.cfg["collector"].get("block_scripts") or {})
        by_site = (self.cfg["collector"].get("block_scripts_by_site") or {})
        keys = patterns + list(by_site.get(self.site or "", []) or [])
        if not keys:
            return
        keys = [k.lower() for k in keys]

        def handler(route):
            u = route.request.url.lower()
            try:
                if any(k in u for k in keys):
                    route.abort()
                else:
                    route.continue_()
            except Exception:
                pass

        try:
            target = getattr(self, "_raw", None) or self.page
            if target:
                target.route("**/*", handler)
        except Exception:
            pass

    def __exit__(self, *exc) -> None:
        if getattr(self, "_rawcdp", None):
            try:
                self._rawcdp.close()
            except Exception:
                pass
            return
        try:
            if getattr(self, "_raw", None) and not getattr(self, "_reused", False):
                self._raw.close()
        except Exception:
            pass
        try:
            if self.browser:
                self.browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass

    # ---------- 基础动作 ----------
    def goto(self, url: str, wait_until: str = "domcontentloaded", timeout: int = 45000):
        self.page.goto(url, wait_until=wait_until, timeout=timeout)
        return self.page

    def sleep(self, lo: float | None = None, hi: float | None = None) -> None:
        c = self.cfg["collector"]
        lo = lo if lo is not None else float(c.get("min_delay", 3))
        hi = hi if hi is not None else float(c.get("max_delay", 7))
        time.sleep(random.uniform(lo, hi))

    def body_len(self) -> int:
        try:
            return int(self.page.evaluate(
                "() => document.body ? (document.body.innerText || '').length : 0") or 0)
        except Exception:
            return 0

    def settle(self, seconds: float = 1.5, min_len: int = 200, timeout: float = 20.0) -> bool:
        """等页面正文稳定下来再取数据。

        不能只看 URL：猎聘搜索页 hydrate 后会自己改写一次 URL，
        BOSS 首页会二次跳城市站，盯 URL 会正好卡在跳转的那一帧取到空页面。
        """
        t0 = time.time()
        last = -1
        stable = 0
        while time.time() - t0 < timeout:
            n = self.body_len()
            if n > 0 and n == last and n >= min_len:
                stable += 1
                if stable >= 2:
                    break
            else:
                stable = 0
            last = n
            time.sleep(0.8)
        if seconds:
            time.sleep(seconds)
        return self.body_len() >= min_len

    def wait_body(self, min_len: int = 300, timeout: float = 15.0) -> str:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.body_len() >= min_len:
                break
            time.sleep(0.7)
        try:
            return self.page.evaluate("() => document.body ? document.body.innerText : ''") or ""
        except Exception:
            return ""

    def js(self, script: str, arg: Any = None, retries: int = 3) -> Any:
        last = None
        for i in range(retries):
            try:
                return self.page.evaluate(script, arg)
            except Exception as e:
                last = e
                if "Execution context was destroyed" in str(e) or "navigat" in str(e):
                    time.sleep(1.5)
                    self.settle(1.0)
                    continue
                raise
        raise last  # type: ignore[misc]

    def fetch_json(self, path_or_url: str, params: dict | None = None,
                   headers: dict | None = None) -> dict:
        """在页面上下文里发 GET，请求自动带上登录 cookie 和浏览器指纹。"""
        url = path_or_url
        if params:
            sep = "&" if "?" in url else "?"
            url = f"{url}{sep}{urlencode(params)}"
        script = """
        async ({url, headers}) => {
          const r = await fetch(url, {
            method: 'GET',
            credentials: 'include',
            headers: Object.assign({
              'accept': 'application/json, text/plain, */*',
              'x-requested-with': 'XMLHttpRequest'
            }, headers || {})
          });
          const text = await r.text();
          let data = null;
          try { data = JSON.parse(text); } catch (e) { data = {__raw: text.slice(0, 2000)}; }
          return {status: r.status, data};
        }
        """
        out = self.js(script, {"url": url, "headers": headers or {}})
        if out["status"] >= 400:
            raise BrowserError(f"HTTP {out['status']} for {url}: {json.dumps(out['data'], ensure_ascii=False)[:300]}")
        return out["data"]

    def fetch_json_post(self, url: str, payload: dict, headers: dict | None = None) -> dict:
        script = """
        async ({url, payload, headers}) => {
          const r = await fetch(url, {
            method: 'POST',
            credentials: 'include',
            headers: Object.assign({
              'accept': 'application/json, text/plain, */*',
              'content-type': 'application/json'
            }, headers || {}),
            body: JSON.stringify(payload)
          });
          const text = await r.text();
          let data = null;
          try { data = JSON.parse(text); } catch (e) { data = {__raw: text.slice(0, 2000)}; }
          return {status: r.status, data};
        }
        """
        out = self.js(script, {"url": url, "payload": payload, "headers": headers or {}})
        if out["status"] >= 400:
            raise BrowserError(f"HTTP {out['status']} for {url}")
        return out["data"]

    def bring_to_front(self) -> None:
        try:
            self.page.bring_to_front()
        except Exception:
            pass

    def pass_challenge(self, timeout: int | None = None) -> bool:
        """遇到安全验证时，把窗口送到前台，等你手动点一下，程序自动继续。"""
        if self.cfg["collector"].get("headless"):
            return False
        timeout = timeout or int(self.cfg["collector"].get("captcha_timeout", 180))
        self.bring_to_front()
        print("\n[!] 站点弹出了安全验证。请在弹出的浏览器窗口里点击「点击验证」/ 拖动滑块，"
              f"通过后程序会自动继续（最多等 {timeout}s）。")
        t0 = time.time()
        while time.time() - t0 < timeout:
            time.sleep(3)
            if not is_challenge(self.page):
                print("[ok] 验证已通过，继续抓取")
                return True
        print("[warn] 等待超时，本次抓取停止（已抓到的数据都已入库）")
        return False

    def goto_json(self, url: str, timeout: int = 45000) -> dict:
        """直接导航到返回 JSON 的接口地址再读 body。

        比页面内 fetch 更稳：浏览器正常发起文档请求，cookie/指纹/CSP 都不会拦，
        站点自己的 SPA 也不会把上下文销毁掉。
        """
        self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        raw = self.page.evaluate(
            "() => document.body ? (document.body.innerText || document.body.textContent || '') : ''"
        )
        raw = (raw or "").strip()
        if not raw:
            time.sleep(1.0)
            raw = (self.page.evaluate(
                "() => document.body ? (document.body.innerText || document.body.textContent || '') : ''"
            ) or "").strip()
        try:
            return json.loads(raw)
        except Exception:
            return {"__raw": raw[:2000]}

    def wait_for_login(self, check_js: str, hint: str, timeout: int | None = None) -> bool:
        """轮询页面判断是否已登录；期间你可以在弹出的真实浏览器里完成扫码/验证码。"""
        cfg = self.cfg["collector"]
        timeout = timeout or int(cfg.get("captcha_timeout", 180))
        print(f"\n[hint] {hint}")
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.js(check_js):
                    print("[ok] 登录状态已确认")
                    return True
            except Exception:
                pass
            time.sleep(3)
        print(f"[warn] 等待 {timeout}s 仍未确认登录，继续尝试（可能失败）")
        return False

    def save_probe(self, name: str, payload: dict) -> Path:
        from .config import PROBE

        PROBE.mkdir(parents=True, exist_ok=True)
        path = PROBE / f"{name}_{int(time.time())}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
