"""猎聘采集器。

猎聘没有 BOSS 那种字体加密，但列表页是 SPA + 服务端渲染混排，class 名常改版。
策略（双通道，任一可用即可）：
  A. 结构化：解析页面内嵌 JSON（__NEXT_DATA__ / __INITIAL_STATE__）
  B. 通用卡片解析：定位所有 /job/<id>.shtml 链接，向上找"含薪资文本"的祖先节点，
     从文本行里做字段归位。不依赖 class 名，改版也不容易全挂。
详情页 JD 走 job 详情页 SSR 正文，同样不依赖签名参数。
"""
from __future__ import annotations

import re
import time
from typing import Iterator
from urllib.parse import quote

from .. import jd as jdmod
from .. import textutil as tu
from ..browser import Session, body_text, is_challenge
from ..db import Job
from .base import Blocked, deep_find_list

SEARCH = "https://www.liepin.com/zhaopin/"
DETAIL = "https://www.liepin.com/job/{}.shtml"
LOGIN_MARK = "https://www.liepin.com/user/login"
LOGIN_JS = r"""
() => {
  const t = (document.body.innerText || '').slice(0, 4000);
  if (/安全验证|行为异常/.test(t.slice(0, 300))) return false;
  if (document.querySelector('[class*="userName"], [class*="user-name"], [class*="headerUser"], [class*="header-user"], img[class*="avatar"]')) return true;
  if (/我的简历|我的主页|退出登录|我的收藏/.test(t)) return true;
  return false;
}
"""


def check_login(session: Session) -> bool:
    """需要在猎聘页面上调用。"""
    try:
        return bool(session.js(LOGIN_JS))
    except Exception:
        return False

CARD_JS = r"""
() => {
  const SAL_RE = /(\d+(\.\d+)?\s*[-~至]\s*\d+(\.\d+)?\s*[kK万](·\d+薪)?|\d+\s*[kK]以上|面议)/;
  const out = [];
  const seen = new Set();
  const cards = Array.from(document.querySelectorAll(
    '[class*="jobCardPcContainer"], li[class*="jobCard"], [class*="job-card-pc-container"]'));

  const txt = (root, sels) => {
    for (const s of sels) {
      const el = root.querySelector(s);
      const t = el && (el.innerText || '').trim();
      if (t) return t.split('\n')[0].trim();
    }
    return '';
  };

  for (const card of cards) {
    const a = card.querySelector('a[href*="/job/"]');
    if (!a) continue;
    const m = (a.href || '').match(/\/job\/(\d+)\.shtml/);
    if (!m || seen.has(m[1])) continue;
    const box = card.querySelector('[class*="jobTitleBox"]');
    let loc = '';
    if (box) {
      const sp = Array.from(box.querySelectorAll('span'))
        .map(s => (s.innerText || '').trim())
        .filter(s => s && s !== '【' && s !== '】');
      loc = sp[0] || '';
    }
    const body = (card.innerText || '');
    const sm = body.match(SAL_RE);
    seen.add(m[1]);
    out.push({
      job_id: m[1],
      href: (a.href || '').split('?')[0],
      title: box ? txt(box, ['.ellipsis-1', 'div', 'a']) : (a.innerText || '').split('\n')[0].trim(),
      loc: loc,
      salary: sm ? sm[0] : '',
      company: txt(card, ['[class*="companyName"]', '.companyName', '[data-nick="job-detail-company-info"] [class*="company"]']),
      industry: txt(card, ['[class*="jobCompanyInfoBox"] div']),
      hr: txt(card, ['[class*="recruiterName"]']),
      active: /在线|活跃|刚刚/.test(body) ? (body.match(/(\d+\s*分钟前在线|在线|刚刚活跃|今日活跃)/) || [''])[0] : '',
      lines: body.split('\n').map(s => s.trim()).filter(Boolean)
    });
  }
  if (out.length) return out;

  // 兜底：按详情链接向上找"含薪资文本"的祖先
  for (const a of Array.from(document.querySelectorAll('a[href*="/job/"], a[href*="job_detail"]'))) {
    const href = (a.href || '').split('?')[0];
    const m = href.match(/\/job\/(\d+)\.shtml/);
    if (!m || seen.has(m[1])) continue;
    let node = a, card = null;
    for (let i = 0; i < 7 && node; i++) {
      const t = node.innerText || '';
      if (t.split('\n').filter(Boolean).length >= 3 && SAL_RE.test(t)) { card = node; break; }
      node = node.parentElement;
    }
    if (!card) continue;
    seen.add(m[1]);
    const body = card.innerText || '';
    out.push({
      job_id: m[1], href: href, title: '', loc: '', salary: (body.match(SAL_RE) || [''])[0],
      company: txt(card, ['[class*="companyName"]', '.companyName']), industry: '', hr: '', active: '',
      lines: body.split('\n').map(s => s.trim()).filter(Boolean)
    });
  }
  return out;
}
"""

JSON_JS = r"""
() => {
  const pickScript = (id) => {
    const el = document.getElementById(id);
    if (el && el.textContent) { try { return JSON.parse(el.textContent); } catch (e) {} }
    return null;
  };
  return {
    next: pickScript('__NEXT_DATA__'),
    hasInitState: typeof window.__INITIAL_STATE__ !== 'undefined'
      ? window.__INITIAL_STATE__ : null
  };
}
"""

SAL_RE = re.compile(r"(\d+(?:\.\d+)?\s*[-~至]\s*\d+(?:\.\d+)?\s*[kK万])|(\d+\s*[kK]以上)|面议")
YEAR_RE = re.compile(r"^(?:\d+\s*[-~至]\s*\d+\s*年|\d+\s*年以上|经验不限|应届\S*|在校\S*)$")
EDU_RE = re.compile(r"^(大专|本科|硕士|博士|中专|高中|学历不限|统招本科|统招大专)$")
CITY_FULL = re.compile(
    r"^(北京|上海|天津|重庆|武汉|长沙|南昌|杭州|南京|苏州|成都|西安|郑州|合肥|"
    r"深圳|广州|东莞|佛山|厦门|福州|济南|青岛|宁波|无锡|常州|株洲|襄阳|宜昌|黄石"
    r")(-[^\s]{2,10})?$"
)
CITY_ANY = re.compile(r"(北京|上海|天津|重庆|武汉|长沙|南昌|杭州|南京|苏州|成都|西安|郑州|合肥|"
                      r"深圳|广州|东莞|佛山|厦门|福州|济南|青岛|宁波|无锡|常州|株洲|襄阳|宜昌)")
COMPANY_HINT = ("公司", "集团", "科技", "有限", "股份", "银行", "研究院", "医院",
                "大学", "中心", "事务所", "工作室", "厂", "局")
NOISE = {"【", "】", "|", "/", "·", "-", "急聘", "最新", "热招", "hot", "HOT"}


def _params(keyword: str, city: str, page: int) -> dict:
    """page 从 0 开始。"""
    return {"key": keyword, "city": city, "dq": city, "currentPage": page}


def search_url(keyword: str, city: str, page: int) -> str:
    # city 与 dq 必须同时给，否则猎聘会返回全国结果（实测）
    return f"{SEARCH}?key={quote(keyword)}&city={city}&dq={city}&currentPage={page}"


def _city_code(cfg: dict, city: dict | None = None) -> str:
    """城市计划条目里的猎聘城市码；没传则退回旧配置的单城市码。"""
    return str((city or {}).get("liepin") or cfg["search"]["city_code_liepin"])


def ensure_login(session: Session, cfg: dict, city: dict | None = None) -> None:
    """猎聘列表公开可见：登录只影响字段完整度，不阻塞抓取。"""
    session.goto(search_url("系统集成", _city_code(cfg, city), 0))
    time.sleep(2)
    if check_login(session):
        return
    print("[hint] 猎聘未登录（不阻塞）：想抓更全的字段就跑 `python run.py login --site liepin`。")


def _parse_card(entry: dict, keyword: str, city_name: str) -> Job | None:
    lines = [l.strip() for l in entry.get("lines", [])
             if l and l.strip() and l.strip() not in NOISE]
    title = (entry.get("title") or "").strip()
    salary = (entry.get("salary") or "").strip()
    loc = (entry.get("loc") or "").strip()
    company = (entry.get("company") or "").strip()

    exp = edu = ""
    for l in lines:
        if not salary and SAL_RE.search(l) and len(l) <= 20:
            salary = l
        elif not loc and CITY_FULL.match(l):
            loc = l
        elif not exp and YEAR_RE.match(l):
            exp = l
        elif not edu and EDU_RE.match(l):
            edu = l
    if not title:
        for l in lines:
            if (not SAL_RE.search(l) and not CITY_FULL.match(l)
                    and not YEAR_RE.match(l) and not EDU_RE.match(l)
                    and not any(h in l for h in COMPANY_HINT) and 2 <= len(l) <= 40):
                title = l
                break
    if not company:
        company = next((l for l in lines if l != title and len(l) <= 40
                        and any(h in l for h in COMPANY_HINT)), "")
    if not title:
        return None

    raw = dict(entry)
    raw.update({"title": title, "company": company, "salary": salary,
                "experience": exp, "degree": edu})
    job = jdmod.build_job(raw, "liepin", keyword)
    job.city = loc or city_name
    job.hr_name = (entry.get("hr") or "").strip()
    job.active_status = (entry.get("active") or "").strip()
    tags = []
    if entry.get("industry"):
        tags.append(str(entry["industry"]).strip())
    for l in lines:
        if not (2 <= len(l) <= 14):
            continue
        if any(h in l for h in COMPANY_HINT) or l in (title, company, salary, exp, edu, loc):
            continue
        if "在线" in l or "·" in l or "招聘" in l:
            continue
        tags.append(l)
    job.tags = list(dict.fromkeys(tags))[:10]
    job.url = DETAIL.format(entry["job_id"])
    return job


def _jobs_from_json(data: dict, keyword: str, city_name: str) -> list[Job]:
    raw_list = deep_find_list(data, ("jobTitle", "jobName", "title", "compName", "companyName"))
    jobs: list[Job] = []
    for raw in raw_list:
        if not (raw.get("jobTitle") or raw.get("jobName") or raw.get("title")):
            continue
        job = jdmod.build_job(raw, "liepin", keyword)
        jid = str(raw.get("jobId") or raw.get("job_id") or raw.get("id") or "")
        if jid:
            job.job_id = jid
            job.url = DETAIL.format(jid)
        if not job.city:
            job.city = city_name
        jobs.append(job)
    return jobs


def collect(session: Session, cfg: dict, keyword: str, pages: int,
            city: dict | None = None) -> Iterator[list[Job]]:
    city_code = _city_code(cfg, city)
    city_name = str((city or {}).get("name") or cfg["profile"].get("current_city") or "")
    for page in range(pages):
        url = search_url(keyword, city_code, page)
        cards, jobs = [], []
        for attempt in (1, 2):
            session.goto(url, wait_until="domcontentloaded")
            # 猎聘搜索页 hydrate 后会改写 URL 并重渲染，等正文稳定再取
            ok = session.settle(1.5, min_len=800, timeout=20)
            if not ok:
                session.settle(2.0, min_len=400, timeout=10)
            if is_challenge(session.page):
                print(f"  [liepin] 第 {page + 1} 页触发安全验证（第 {attempt} 次）")
                if not session.pass_challenge():
                    raise Blocked(
                        "猎聘要求安全验证。请用非无头模式重跑（会弹出真实浏览器）："
                        "python run.py collect --site liepin --keyword <关键词>"
                    )
                continue
            cards = session.js(CARD_JS) or []
            jobs = [j for j in (_parse_card(c, keyword, city_name) for c in cards) if j]
            if jobs:
                break

        if not jobs:
            payload = session.js(JSON_JS) or {}
            jobs = _jobs_from_json(payload, keyword, city_name)
        if not jobs:
            body = body_text(session.page, 600)
            print(f"  [liepin] 第 {page + 1} 页没解析到岗位，保存现场供排查")
            session.save_probe("liepin_empty", {"url": url, "cards": cards[:5], "body": body})
            return
        print(f"  [liepin] 第 {page + 1} 页 {len(jobs)} 条")
        yield jobs
        if page < pages - 1:
            session.sleep()


def fetch_detail(session: Session, job: Job) -> str:
    """详情页 SSR 正文。命中安全验证时送前台人工过一下再重试 1 次，仍不行抛 Blocked。"""
    url = job.url or DETAIL.format(job.job_id)
    for attempt in (1, 2):
        try:
            session.goto(url)
            time.sleep(1.0)
            if is_challenge(session.page):
                if attempt == 1 and session.pass_challenge():
                    continue
                raise Blocked("猎聘详情页触发安全验证，本轮先停")
            text = session.js(
                r"""
                () => {
                  const okLen = (t) => t.length > 80 && t.length < 20000;
                  const sels = ['.job-intro-container', '[class*="job-intro"]', '.job-description',
                                '[class*="job-description"]', '.paragraph', '.content.content-word'];
                  for (const s of sels) {
                    const el = document.querySelector(s);
                    const t = el ? (el.innerText || '').trim() : '';
                    if (okLen(t)) return t;
                  }
                  // 内嵌 JSON 兜底（__NEXT_DATA__ / __INITIAL_STATE__）
                  for (const id of ['__NEXT_DATA__']) {
                    const el = document.getElementById(id);
                    if (el && el.textContent) {
                      const m = el.textContent.match(/"(?:jobDescription|jobDesc|description|content)":"([\s\S]{80,20000}?)"/);
                      if (m) {
                        try { return JSON.parse('"' + m[1] + '"'); } catch (e) { return m[1]; }
                      }
                    }
                  }
                  // 泛化兜底：找"含职责/要求关键词"的最小够用文本块，避免把整页带进来
                  const cands = [];
                  document.querySelectorAll('div, section, article').forEach(el => {
                    const t = (el.innerText || '').trim();
                    if (t.length > 200 && t.length < 8000 &&
                        /(岗位职责|职位描述|工作职责|任职要求|任职资格|工作内容)/.test(t)) {
                      cands.push([t.length, t]);
                    }
                  });
                  cands.sort((a, b) => a[0] - b[0]);
                  return cands.length ? cands[0][1] : '';
                }
                """
            )
            text = (text or "").strip()
            if text:
                return text
            if attempt == 1:
                time.sleep(1.5)
                continue
            return ""
        except Blocked:
            raise
        except Exception:
            if attempt == 1:
                time.sleep(1.5)
                continue
            return ""
    return ""
