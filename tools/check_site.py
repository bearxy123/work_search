"""看板冒烟测试：起本地服务 → 浏览器里真勾几下 → 回头验 Excel 台账。

用法：
    .\\.venv\\Scripts\\python.exe tools\\check_site.py

测试用独立的临时台账（data/probe/_test_ledger.xlsx），不会动你的真账。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
if not PY.exists():
    PY = Path(sys.executable)
PORT = 8799
BASE = f"http://127.0.0.1:{PORT}"
TEST_LEDGER = ROOT / "data" / "probe" / "_test_ledger.xlsx"
SHOT = ROOT / "data" / "probe"

errors: list[str] = []


def wait_health(timeout: float = 40.0) -> dict:
    # 本机有代理时，urllib 会把 127.0.0.1 也走代理，这里显式直连
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with opener.open(BASE + "/api/health", timeout=2) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"服务 {timeout:g} 秒内没起来")


def ledger_rows() -> list[dict]:
    from openpyxl import load_workbook

    if not TEST_LEDGER.exists():
        return []
    wb = load_workbook(TEST_LEDGER, data_only=True)
    ws = wb["投递台账"]
    rows = list(ws.iter_rows(values_only=True))
    head = [str(c or "") for c in rows[0]]
    out = [dict(zip(head, r)) for r in rows[1:]]
    wb.close()
    return out


def main() -> int:
    import shutil

    SHOT.mkdir(parents=True, exist_ok=True)
    if TEST_LEDGER.exists():
        TEST_LEDGER.unlink()

    env = dict(os.environ, JOBMATCH_LEDGER=str(TEST_LEDGER), PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen([str(PY), "run.py", "serve", "--port", str(PORT), "--no-open"],
                            cwd=str(ROOT), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    ok = True
    try:
        print("health:", wait_health())

        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch(channel="chrome", args=["--no-proxy-server"])
            page = b.new_page(viewport={"width": 1440, "height": 1000})
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: errors.append("PAGEERROR: " + str(e)))
            page.goto(BASE + "/")
            page.wait_for_timeout(1200)

            print("同步状态：", page.inner_text("#syncText"))
            n_pending = page.eval_on_selector_all("#pendingList .row", "els => els.length")
            print("待评估行数：", n_pending)
            if n_pending == 0:
                raise RuntimeError("待评估区是空的，测试前提不成立")

            first = page.eval_on_selector("#pendingList .row .ttl a", "el => el.textContent")
            print("第一条：", first)

            # ① 单条「满意 · 投递」
            page.click('#pendingList .row button[data-act="apply"]')
            page.wait_for_timeout(900)
            print("提示：", page.inner_text("#toast"))
            print("投递区角标：", page.inner_text("#cntApply"))
            rows = ledger_rows()
            print("台账行数：", len(rows), "| 状态：", {r.get("岗位ID"): r.get("状态") for r in rows})
            if not rows or rows[0].get("状态") != "投递区":
                ok = False
                print("✗ 勾选后 Excel 里没有「投递区」记录")

            # ② 批量：勾两条 → 批量不合适
            page.fill("#fQuery", "")
            page.click("#btnCheckAll")
            page.wait_for_timeout(300)
            print("批量提示：", page.inner_text("#toast"))
            page.click("#batchDrop")
            page.wait_for_timeout(900)
            dropped = sum(1 for r in ledger_rows() if r.get("状态") == "已淘汰")
            print("已淘汰条数：", dropped)
            if dropped == 0:
                ok = False
                print("✗ 批量淘汰没写进 Excel")

            # ③ 投递区改反馈 + 备注
            page.click('.tabs button[data-view="apply"]')
            page.wait_for_timeout(500)
            print("投递区行数：", page.eval_on_selector_all("#applyList .row", "els => els.length"))
            page.select_option("#applyList .row select.fb-sel", "已投递")
            page.wait_for_timeout(700)
            page.fill("#applyList .row input.note-inp", "HR 王工，约周三下午电话")
            page.wait_for_timeout(1400)
            row = next((r for r in ledger_rows() if r.get("状态") == "投递区"), {})
            print("回写后的行：", {k: row.get(k) for k in ("状态", "反馈", "备注", "投递时间")})
            if row.get("反馈") != "已投递" or "王工" not in str(row.get("备注") or ""):
                ok = False
                print("✗ 反馈/备注没回写台账")

            page.screenshot(path=str(SHOT / "site_apply.png"), full_page=False)
            page.click('.tabs button[data-view="pending"]')
            page.wait_for_timeout(500)
            page.screenshot(path=str(SHOT / "site_pending.png"), full_page=False)

            # ④ Excel 手改 → 网页认（模拟：直接改台账文件再刷新）
            from openpyxl import load_workbook

            wb = load_workbook(TEST_LEDGER)
            ws = wb["投递台账"]
            head = [c.value for c in ws[1]]
            i_status = head.index("状态") + 1
            for r in range(2, ws.max_row + 1):
                if ws.cell(r, i_status).value == "已淘汰":
                    ws.cell(r, i_status).value = "投递区"
                    wb.save(TEST_LEDGER)
                    break
            wb.close()
            page.reload()
            page.wait_for_timeout(1200)
            print("Excel 手改后 投递区角标：", page.inner_text("#cntApply"))
            if int(page.inner_text("#cntApply") or 0) < 2:
                ok = False
                print("✗ 在 Excel 里手改状态，网页没同步")

            b.close()
    finally:
        proc.terminate()
        try:
            out = proc.communicate(timeout=8)[0].decode("utf-8", "replace")
            print("\n--- 服务端输出 ---\n" + out.strip()[:2000])
        except Exception:
            proc.kill()

    print("\n控制台报错：", errors[:5] or "none")
    if errors:
        ok = False
    print("结果：", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())