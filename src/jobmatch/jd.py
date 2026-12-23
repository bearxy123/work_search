"""JD 解析：原始字段 → Job 对象，并切分「必备要求」与「加分项」。"""
from __future__ import annotations

import re
from typing import Any

from . import skills as sk
from . import textutil as tu
from .db import Job

REQ_MARK = ("负责", "熟悉", "精通", "掌握", "具备", "要求", "任职", "岗位职责", "工作内容",
            "能够", "了解", "参与", "承担", "至少", "以上学历", "经验")
BONUS_MARK = ("加分", "优先", "更佳", "更好", "有…更", "nice to have", "preferred", "熟悉者优先")
MIN_JD_LEN = 60


def jd_min_length(cfg: dict | None = None) -> int:
    try:
        return max(1, int(((cfg or {}).get("jd") or {}).get("min_length") or MIN_JD_LEN))
    except (TypeError, ValueError):
        return MIN_JD_LEN


def is_jd_ready(job, cfg: dict | None = None) -> bool:
    """JD 正文是否达到准入门槛（低于门槛视为没抓到，不匹配/不进 Excel/不上看板）。"""
    text = job.get("jd") if isinstance(job, dict) else getattr(job, "jd", "")
    return len((text or "").strip()) >= jd_min_length(cfg)


def split_requirements(jd: str) -> tuple[str, str]:
    """返回 (必备部分, 加分部分) 两段文本，用于给技能加权。"""
    if not jd:
        return "", ""
    req, bonus = [], []
    for line in tu.split_lines(jd):
        low = line.lower()
        if any(m in low for m in BONUS_MARK):
            bonus.append(line)
        elif any(m in line for m in REQ_MARK) or len(line) > 8:
            req.append(line)
    if not req:
        req = tu.split_lines(jd)
    return "\n".join(req), "\n".join(bonus)


def jd_skills(jd: str) -> dict[str, float]:
    """JD 里的技能及权重：必备区出现的基础权重，高频/加分项再调整。"""
    req, bonus = split_requirements(jd)
    in_req = sk.extract_skills(req)
    in_all = sk.extract_skills(jd)
    out: dict[str, float] = {}
    for name, cnt in in_all.items():
        w = sk.skill_weight(name)
        if name in in_req:
            w *= 1.0 + min(cnt, 4) * 0.15
        else:
            w *= 0.6
        out[name] = round(w, 3)
    return out


def build_job(raw: dict[str, Any], source: str, keyword: str = "") -> Job:
    """把采集器返回的原始 dict 转成标准 Job。字段别名在这里统一。"""
    def pick(*keys, default=""):
        for k in keys:
            v = raw.get(k)
            if v not in (None, "", [], {}):
                return v
        return default

    title = str(pick("title", "jobName", "job_name", "jobTitle", "name")).strip()
    company = str(pick("company", "brandName", "compName", "companyName", "comp_name")).strip()
    salary_text = str(pick("salary", "salaryDesc", "salary_text", "salary60")).strip()
    city = str(pick("city", "cityName", "dqName", "city_name")).strip()
    district = str(pick("district", "areaDistrict", "area", "dq")).strip()
    if city and district and district not in city:
        city = f"{city}·{district}"
    jd = str(pick("jd", "postDescription", "jobDescription", "description", "jobDesc")).strip()
    url = str(pick("url", "jobUrl", "link", "href")).strip()

    tags = pick("tags", "jobLabels", "skills", "labels", "welfare", default=[])
    if isinstance(tags, str):
        tags = [t for t in re.split(r"[,，/|、\s]+", tags) if t]
    tags = [str(t).strip() for t in tags if str(t).strip()]

    lo, hi, months = tu.parse_salary(salary_text)
    salary_ok = lo is not None
    if not salary_ok and tags:
        lo, hi, months = tu.parse_salary(" ".join(tags))

    job_id = str(pick("job_id", "encryptJobId", "jobId", "id", "jobIdEnc", "positionId")).strip()
    if not job_id:
        job_id = f"{company}-{title}-{salary_text}"[:120]

    return Job(
        source=source,
        job_id=job_id,
        title=title,
        company=company,
        salary_text=salary_text,
        salary_min=lo,
        salary_max=hi,
        salary_months=months,
        salary_ok=salary_ok,
        city=city,
        district=district if district not in city else "",
        experience=str(pick("experience", "jobExperience", "workYear", "workYearDesc")).strip(),
        degree=str(pick("degree", "jobDegree", "eduLevel", "eduLevelDesc")).strip(),
        tags=tags[:12],
        jd=jd,
        url=url or (f"https://www.zhipin.com/job_detail/{job_id}.html" if source == "boss" else ""),
        hr_name=str(pick("hr_name", "bossName", "hrName")).strip(),
        hr_title=str(pick("hr_title", "bossTitle", "hrTitle")).strip(),
        active_status=str(pick("active_status", "boss_active_status", "bossOnline")).strip(),
        keyword=keyword,
        published_at=str(pick("published_at", "pubTime", "publishTime", "refreshTime")).strip(),
        raw=raw,
    )
