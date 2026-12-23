"""把「岗位 + 打分 + 台账状态」装配成前端要的一份 payload。

build_site.py（静态导出）和 server.py（本地服务）都用它，保证两条路径看到的数据一致。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import db
from . import jd as jdmod
from .config import DATA, ROOT, load_config
from .ledger import STATUS_PENDING, load_ledger

TEMPLATE = ROOT / "web" / "template.html"


def split_list(v) -> list[str]:
    if not v:
        return []
    if isinstance(v, list):
        return [str(x) for x in v]
    txt = str(v)
    for sep in ("|", ",", "、", ";"):
        if sep in txt:
            return [t.strip() for t in txt.split(sep) if t.strip()]
    return [txt.strip()] if txt.strip() else []


def collect_jobs(cfg: dict | None = None, stats: dict | None = None) -> list[dict]:
    """库里全部「有 JD 正文」的真实岗位（含未打分的），合并分数后按匹配分降序。

    JD 门禁：正文未达到 jd.min_length 的岗位不上看板（stats['no_jd'] 记被隐藏条数）。
    """
    cfg = cfg or load_config()
    scores = {r["job_id"]: r for r in db.load_scored()}
    out: list[dict] = []
    for j in db.load_jobs(include_demo=False):
        if not jdmod.is_jd_ready(j, cfg):
            if stats is not None:
                stats["no_jd"] = stats.get("no_jd", 0) + 1
            continue
        s = scores.get(j["job_id"]) or {}
        jd = j.get("jd") or ""
        total = s.get("total")
        out.append({
            "id": j["job_id"],
            "source": j.get("source") or "",
            "title": j.get("title") or "",
            "company": j.get("company") or "",
            "city": _norm_city(j.get("city") or ""),
            "district": j.get("district") or "",
            "salary_text": j.get("salary_text") or "",
            "salary_min": j.get("salary_min") or 0,
            "salary_max": j.get("salary_max") or 0,
            "experience": j.get("experience") or "",
            "degree": j.get("degree") or "",
            "keyword": j.get("keyword") or "",
            "url": j.get("url") or "",
            "total": round(float(total), 1) if total is not None else None,
            "subs": s.get("subs") or {},
            "matched": split_list(s.get("matched")),
            "missing": split_list(s.get("missing")),
            "advice": split_list(s.get("advice")),
            "pitch": s.get("pitch") or "",
            "flags": split_list(s.get("flags")),
            "tags": j.get("tags") or [],
            "jd": jd[:6000],
            "has_jd": len(jd) >= 60,
            "collected_at": j.get("collected_at") or "",
        })
    out.sort(key=lambda x: (x["total"] is None, -(x["total"] or 0)))
    return out


def _norm_city(s: str) -> str:
    """「武汉-江夏区」「武汉·江夏区」「武汉/江夏区」统一成一种写法，否则图表会拆成好几条。"""
    s = (s or "").strip()
    for sep in ("-", "－", "/", "|"):
        s = s.replace(sep, "·")
    return s


def display_map(jobs: list[dict]) -> dict[str, dict]:
    """给台账的「可读列」用：Excel 里能直接看懂是哪条岗位。"""
    return {
        j["id"]: {
            "total": j["total"],
            "title": j["title"],
            "company": j["company"],
            "salary": j["salary_text"] or "面议",
            "city": j["city"],
            "experience": j["experience"],
            "degree": j["degree"],
            "source": j["source"],
            "url": j["url"],
        }
        for j in jobs
    }


def build_payload(with_ledger: bool = True) -> dict:
    cfg = load_config()
    stats = {"no_jd": 0}
    jobs = collect_jobs(cfg, stats)
    ledger = load_ledger() if with_ledger else None
    decisions = ledger.items if ledger else {}
    for j in jobs:
        d = decisions.get(j["id"])
        j["status"] = d.status if d else STATUS_PENDING
        j["feedback"] = d.feedback if d else ""
        j["applied_at"] = d.applied_at if d else ""
        j["note"] = d.note if d else ""
        j["updated_at"] = d.updated_at if d else ""

    return {
        "meta": {
            "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "resume": _resume_label(),
            "city": cfg["profile"].get("current_city") or "武汉",
            "total": len(jobs),
            "no_jd": stats["no_jd"],
            "jd_min_length": jdmod.jd_min_length(cfg),
            "keywords": list(cfg["search"].get("keywords") or []),
            "pages": int(cfg["search"].get("pages") or 2),
            "ledger": str(ledger.path) if ledger else "",
            "ledger_exists": bool(ledger and ledger.exists),
        },
        "jobs": jobs,
    }


def render_html(payload: dict, template: Path | None = None) -> str:
    tpl = (template or TEMPLATE).read_text(encoding="utf-8")
    return tpl.replace("__PAYLOAD__", json.dumps(payload, ensure_ascii=False))


def _resume_label() -> str:
    from .config import RESUME_JSON

    if not RESUME_JSON.exists():
        return "简历画像：未解析"
    try:
        data = json.loads(RESUME_JSON.read_text(encoding="utf-8"))
    except Exception:
        return "简历画像：未解析"
    name = data.get("source_name") or data.get("name") or "未解析"
    return "简历画像：%s（%d 项技能）" % (name, len(data.get("skills") or []))


LEDGER_FILE = DATA / "投递台账.xlsx"