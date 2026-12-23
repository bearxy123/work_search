"""BOSS 直聘采集器。

反爬应对方式（不逆向 JS 加密）：
1. 复用你真实 Chrome 的登录态（独立 profile，一次登录长期有效）
2. 在页面上下文里调站内搜索 JSON 接口 → 请求由浏览器发出，签名 cookie 自动携带
3. 直接取接口返回的 salaryDesc 明文 → 绕开 DOM 上的字体加密
4. 串行 + 随机间隔 + 每日页数上限；命中验证码就停下，交给人工
5. 只读不写：不自动打招呼、不自动投递（这才是封号主因）
"""
from __future__ import annotations

import html
import re
import time
from typing import Iterator
from urllib.parse import urlencode

from .. import jd as jdmod
from ..browser import Session, body_text, is_challenge
from ..db import Job
from .base import Blocked, deep_find, deep_find_list

LIST_API = "https://www.zhipin.com/wapi/zpgeek/search/joblist.json"
DETAIL_APIS = [
    "https://www.zhipin.com/wapi/zpgeek/job/detail.json",
    "https://www.zhipin.com/wapi/zpjob/job/data/detail",
]
SEARCH_PAGE = "https://www.zhipin.com/web/geek/job"

CODE_HINT = {
    0: "成功",
    7: "未登录 / 登录失效：请在打开的浏览器窗口里登录 zhipin.com",
    17: "请求过于频繁：停 10 分钟或换到第二天",
    31: "需要完成安全验证：在浏览器里手动搜索一次并通过验证",
    35: "需要完成安全验证：在浏览器里手动搜索一次并通过验证",
    37: "触发风控（账号需验证）：请在浏览器里手动操作一次",
}


def _params(keyword: str, city: str, page: int, page_size: int = 30) -> dict:
    return {
        "scene": "1",
        "query": keyword,
        "city": city,
        "experience": "",
        "payType": "",
        "partTime": "",
        "degree": "",
        "industry": "",
        "scale": "",
        "stage": "",
        "position": "",
        "jobType": "",
        "salary": "",
        "multiBusinessDistrict": "",
        "multiSubway": "",
        "page": str(page),
        "pageSize": str(page_size),
    }


def _api_url(api: str, params: dict) -> str:
    return f"{api}?{urlencode(params)}"


def _city_code(cfg: dict, city: dict | None = None) -> str:
    """城市计划条目里的 BOSS 城市码；没传则退回旧配置的单城市码。"""
    return str((city or {}).get("boss") or cfg["search"]["city_code_boss"])


def _probe(session: Session, cfg: dict, city: dict | None = None) -> dict:
    """在已打开的 zhipin.com 页面里 fetch 列表接口。

    不导航到 JSON 地址：否则命中风控（code=37）时浏览器里只剩一行「环境异常」JSON，
    既看不到验证入口也没法扫码。留在 HTML 页面里，页面自己的验证 UI / 登录框才能出来。
    """
    city_code = _city_code(cfg, city)
    try:
        return session.fetch_json(_api_url(LIST_API, _params("系统集成", city_code, 1, 5))) or {}
    except Exception:
        return {}


LOGIN_COOKIE_NAMES = {"geek_zp_token"}


def _has_login_cookie(session: Session) -> bool:
    """用 CDP 读全部 cookie（含 HttpOnly）。

    注意：匿名访问时也会种下 zp_at / bst / wt2，不能用它们判断登录；
    只有 geek_zp_token 是扫码登录后才有的。
    """
    try:
        cks = session.page._cdp.send("Network.getAllCookies").get("cookies", [])
        return any(c.get("name") in LOGIN_COOKIE_NAMES for c in cks)
    except Exception:
        return False


def check_login(session: Session, cfg: dict, city: dict | None = None) -> bool:
    return _has_login_cookie(session)


COOKIE_JS = "() => /geek_zp_token=/.test(document.cookie)"


def has_login_cookie(session: Session) -> bool:
    """轻量判断（不打接口）：轮询登录状态时用这个，避免请求过多。"""
    if _has_login_cookie(session):
        return True
    try:
        return bool(session.js(COOKIE_JS))
    except Exception:
        return False


def _page_shows_login_entry(session: Session) -> bool:
    """页面右上角还是「登录/注册」= 未登录。"""
    try:
        return "登录/注册" in body_text(session.page, 6000)
    except Exception:
        return False


def _wait_login(session: Session, timeout: int) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if has_login_cookie(session):
            return True
        if is_challenge(session.page):
            session.bring_to_front()
            session.pass_challenge()
            continue
        try:
            url = session.page.url or ""
            txt = body_text(session.page, 6000)
            if "/web/user" not in url and "登录/注册" not in txt and "扫码登录" not in txt:
                return True
        except Exception:
            pass
        time.sleep(1.5)
    return False


def _prompt_login(session: Session, cfg: dict) -> bool:
    """打开登录页扫码；登录成功返回 True。"""
    login = "https://www.zhipin.com/web/user/?ka=header-login"
    session.goto(login)
    session.settle(1.5, min_len=80)
    if is_challenge(session.page):
        session.bring_to_front()
        if not session.pass_challenge():
            return False
        session.goto(login)
        session.settle(1.5, min_len=80)
    session.bring_to_front()
    timeout = int(cfg.get("collector", {}).get("captcha_timeout", 180))
    print("[hint] 请在弹出的 Chrome 窗口里用 BOSS APP 扫码登录；登录成功会自动继续 "
          f"（最多等 {timeout} 秒）。", flush=True)
    ok = _wait_login(session, timeout)
    if ok:
        print("[boss] BOSS 登录成功。", flush=True)
    return ok


def _open_verify_page(session: Session, cfg: dict, city: dict | None = None) -> bool:
    """遇到 31/35/37（安全验证/环境异常）时回到 HTML 搜索页，让页面验证 UI 真正显示出来。

    API 的 JSON 页面里只有一行「环境异常」，没有可点的验证/扫码入口，
    必须先导航回 zhipin.com 的 HTML 页面，人才能操作。
    """
    city_code = _city_code(cfg, city)
    search = f"{SEARCH_PAGE}?query=%E7%B3%BB%E7%BB%9F%E9%9B%86%E6%88%90&city={city_code}"
    session.bring_to_front()
    session.goto(search)
    session.settle(2.0)
    if is_challenge(session.page):
        session.bring_to_front()
        return session.pass_challenge()
    return True


def ensure_login(session: Session, cfg: dict, city: dict | None = None) -> None:
    """确保 BOSS 已登录且当前环境没被风控。需要人机验证时把窗口送到前台等你点一下。"""
    city_code = _city_code(cfg, city)
    search = f"{SEARCH_PAGE}?query=%E7%B3%BB%E7%BB%9F%E9%9B%86%E6%88%90&city={city_code}"
    login = "https://www.zhipin.com/web/user/?ka=header-login"

    def open_search() -> None:
        session.goto(search)
        session.settle(2.5)
        if is_challenge(session.page):
            session.bring_to_front()
            if not session.pass_challenge():
                raise Blocked("BOSS 安全验证超时未通过，请稍后重试")
            session.goto(search)
            session.settle(2.0)

    open_search()
    data = _probe(session, cfg, city)
    code = data.get("code")

    # code 31/35/37 = 安全验证 / 环境异常：浏览器停留在 BOSS 页面上，便于你点验证
    if code in (31, 35, 37):
        session.bring_to_front()
        if is_challenge(session.page):
            if not session.pass_challenge():
                raise Blocked(f"BOSS 环境异常（code={code}），验证超时未通过")
            open_search()
            data = _probe(session, cfg, city)
            code = data.get("code")
        if code in (31, 35, 37):
            raise Blocked(f"BOSS 环境异常（code={code}）：{CODE_HINT.get(code, '账号/网络环境被风控')}；"
                          "浏览器窗口已打开 zhipin.com，请在里面完成页面验证或稍后再试")

    if code == 0 or (data.get("zpData") or {}).get("jobList"):
        # 匿名也能拿到列表（code=0），必须看页面登录态 / 登录 cookie 才能判断是否真的登录
        if has_login_cookie(session) or not _page_shows_login_entry(session):
            return
        print("[boss] 检测到未登录（匿名只能看列表，抓 JD 建议登录），打开扫码登录页…", flush=True)
        if not _prompt_login(session, cfg):
            raise Blocked("等待 BOSS 扫码登录超时，请重新运行并完成扫码")
        open_search()
        data = _probe(session, cfg, city)
        code = data.get("code")
        if code in (31, 35, 37):
            raise Blocked(f"BOSS 环境异常（code={code}）：登录后仍被风控，"
                          "请在浏览器里完成页面验证或稍后再试")
        return

    # 其它情况（如 code=7）：去登录页扫码
    if not _prompt_login(session, cfg):
        raise Blocked("等待 BOSS 扫码登录超时，请重新运行并完成扫码")
    data = _probe(session, cfg, city)
    if data.get("code") in (31, 35, 37):
        raise Blocked(f"BOSS 环境异常（code={data.get('code')}）：登录后仍被风控，"
                      "请在浏览器里完成页面验证或稍后再试")
    if data.get("code") == 0 or (data.get("zpData") or {}).get("jobList"):
        return
    raise Blocked(CODE_HINT.get(7, "BOSS 登录状态未确认"))


def collect(session: Session, cfg: dict, keyword: str, pages: int,
            city: dict | None = None) -> Iterator[list[Job]]:
    """逐页产出 Job 列表，调用方负责落库（便于增量与中断续抓）。

    city 为 config.yaml → search.city_plan 的条目（含 name / boss 城市码）；
    不传则用旧配置的单城市码。
    """
    city_code = _city_code(cfg, city)
    page_size = int(cfg["collector"].get("page_size", 30))
    # 先落到一个稳定的同源页面（首页会二次跳城市站，settle 等它跳完再发请求）
    # 同一会话连续抓多个城市/关键词时，已经在该站就不用反复回首页
    if "zhipin.com" not in (session.page.url or ""):
        session.goto("https://www.zhipin.com/")
        session.settle(2.5)
    for page in range(1, pages + 1):
        data = {}
        for attempt in (1, 2):
            try:
                # 用页面内 fetch，不导航到 JSON 地址：命中风控时浏览器仍停在 HTML 页，能显示验证界面
                data = session.fetch_json(_api_url(LIST_API, _params(keyword, city_code, page, page_size))) or {}
            except Exception as exc:
                data = {"__err": str(exc)}
            code = data.get("code")
            if code == 0:
                break
            if code == 7 and attempt == 1:
                if _prompt_login(session, cfg) and _open_verify_page(session, cfg, city):
                    continue
            # 31/35/37：需要人机验证 → 回到 HTML 搜索页把验证界面亮出来，等你点完重试
            if code in (31, 35, 37) and attempt == 1:
                if _open_verify_page(session, cfg, city):
                    continue
            session.save_probe("boss_error", {"code": code, "message": data.get("message"), "page": page,
                                              "keyword": keyword, "data": data})
            hint = CODE_HINT.get(code, data.get("message") or "未知错误")
            raise Blocked(f"BOSS 第 {page} 页失败（code={code}）：{hint}")
        code = data.get("code")
        if code != 0:
            raise Blocked(f"BOSS 第 {page} 页失败（code={code}）")
        zp = data.get("zpData") or {}
        raw_list = zp.get("jobList") or deep_find_list(data, ("jobName", "encryptJobId", "salaryDesc"))
        if not raw_list:
            print(f"  [boss] 第 {page} 页无数据，停止")
            return
        jobs = []
        for raw in raw_list:
            job = jdmod.build_job(raw, "boss", keyword)
            job.url = f"https://www.zhipin.com/job_detail/{raw.get('encryptJobId') or job.job_id}.html"
            job.city = (raw.get("cityName") or "").strip()
            d = (raw.get("areaDistrict") or "").strip()
            b = (raw.get("businessDistrict") or "").strip()
            if d:
                job.city = f"{job.city}·{d}"
            job.district = b
            job.active_status = str(raw.get("bossOnline") or raw.get("bossActiveStatus") or "")
            job.tags = list(dict.fromkeys((raw.get("jobLabels") or []) + (raw.get("skills") or [])))
            job.raw = raw
            jobs.append(job)
        print(f"  [boss] 「{keyword}」第 {page} 页 {len(jobs)} 条")
        yield jobs
        has_more = zp.get("hasMore")
        if has_more is False:
            return
        if page < pages:
            session.sleep()


_TAG_RE = re.compile(r"<[^>]+>")


def _clean_jd(text: str) -> str:
    """详情接口有时返回带 <br>/<p> 的富文本，统一清成纯文本再入库。"""
    s = html.unescape(str(text or ""))
    s = re.sub(r"(?i)<\s*br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</\s*(p|div|li|tr|h\d)\s*>", "\n", s)
    s = _TAG_RE.sub("", s)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def fetch_detail(session: Session, job: Job) -> str:
    """拿 JD 正文：先试两个详情接口，再降级到详情页 DOM。

    风控处理：
    - code=7（登录失效）→ 抛 Blocked，调用方本轮直接停；
    - code=31/35/37（安全验证）→ 送前台等你点一下，重试 1 次，仍不行抛 Blocked；
    - 详情页停在验证页同理。绝不无限重试轰炸。
    """
    jid = job.job_id
    sid = str((job.raw or {}).get("securityId") or "")
    params_base = {"securityId": sid, "encryptJobId": jid}
    cfg = session.cfg
    for api in DETAIL_APIS:
        for attempt in (1, 2):
            try:
                # 页面内 fetch，保持页面停在 HTML 页（验证界面/扫码框才显示得出来）
                data = session.fetch_json(_api_url(api, params_base)) or {}
            except Exception:
                break
            code = data.get("code")
            if code == 0:
                text = (deep_find(data, "postDescription") or deep_find(data, "jobDescription")
                        or deep_find(data, "jobDesc"))
                clean = _clean_jd(text or "")
                if clean:
                    return clean
                break
            if code == 7 and attempt == 1:
                if _prompt_login(session, cfg) and _open_verify_page(session, cfg):
                    continue
                raise Blocked(CODE_HINT.get(7, "BOSS 登录失效"))
            if code in (31, 35, 37):
                if attempt == 1 and _open_verify_page(session, cfg):
                    continue
                raise Blocked(f"BOSS 详情接口触发安全验证（code={code}）：{CODE_HINT.get(code, '')}")
            break
    # 降级：详情页 DOM / __NEXT_DATA__
    try:
        session.goto(job.url)
        time.sleep(1.2)
        if is_challenge(session.page):
            if not session.pass_challenge():
                raise Blocked("BOSS 详情页停在安全验证页，本轮先停")
            session.goto(job.url)
            time.sleep(1.2)
        dom = session.js(
            """
            () => {
              const sels = ['.job-sec-text', '.job-detail-section .text', '.job-detail-content', '.desc',
                            '[class*="job-sec-text"]', '[class*="job-detail"] .text'];
              for (const s of sels) {
                const el = document.querySelector(s);
                if (el && (el.innerText || '').trim().length > 40) return el.innerText.trim();
              }
              const nd = document.getElementById('__NEXT_DATA__');
              if (nd) {
                const m = nd.textContent.match(/"postDescription":"([\\s\\S]{40,20000}?)"/);
                if (m) return m[1].replace(/\\\\n/g, '\\n');
              }
              return '';
            }
            """
        )
        return _clean_jd(dom or "")
    except Blocked:
        raise
    except Exception:
        return ""
