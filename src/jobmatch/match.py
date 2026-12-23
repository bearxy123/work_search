"""匹配打分：技能覆盖 + 语义相似 + 标题/年限/学历/薪资/城市 多维加权。"""
from __future__ import annotations

import re
from typing import Any

from . import cities as citymod
from . import skills as sk
from . import textutil as tu

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    _HAS_SK = True
except Exception:  # pragma: no cover
    _HAS_SK = False


def _cos(a: str, b: str) -> float:
    if not a or not b or not _HAS_SK:
        return 0.0
    try:
        vec = TfidfVectorizer(analyzer="char", ngram_range=(2, 3), min_df=1)
        m = vec.fit_transform([a, b])
        return float(cosine_similarity(m[0:1], m[1:2])[0][0])
    except ValueError:
        return 0.0


def _title_score(job_title: str, targets: list[str]) -> float:
    if not job_title or not targets:
        return 0.4
    t = job_title.lower()
    best = 0.0
    for tg in targets:
        tg_l = tg.lower()
        if tg_l in t or t in tg_l:
            best = max(best, 1.0)
        else:
            best = max(best, min(1.0, _cos(t, tg_l) * 2.2))
    # 岗位名里带"高级/资深"通常意味着更高要求，不额外加分
    return max(0.0, min(1.0, best))


def _exp_score(years: float, lo: float, hi: float) -> float:
    if hi >= 90:
        return 1.0 if years >= lo else max(0.0, 1 - (lo - years) / max(lo, 1) * 0.9)
    if years < lo:
        return max(0.0, 1 - (lo - years) / max(lo, 1) * 0.9)
    if years > hi + 3:
        return 0.75
    return 1.0


def _edu_score(mine: int, need: int) -> float:
    if need <= 0 or mine >= need:
        return 1.0
    return 0.35 if need - mine == 1 else 0.0


def _salary_score(expect: float, lo: float | None, hi: float | None) -> float:
    if not expect or not lo or not hi:
        return 0.6
    if expect <= hi and expect >= lo * 0.8:
        return 1.0
    if expect > hi:
        gap = (expect - hi) / max(expect, 1)
        return max(0.0, 1 - gap * 1.4)
    return 0.9  # 岗位给的比自己期望高


def _city_score(job_city: str, cfg: dict, jd: str = "") -> float:
    """城市分按求职范围分级：T1 武汉 1.0 / T2 武汉周边 0.9 / T3 长沙合肥南昌 0.78 / T4 0.66。"""
    score, _tier, _name = citymod.city_score(job_city, jd, cfg)
    return score


def excluded_by_city(job: dict, cfg: dict) -> bool:
    """严格城市范围：不在 city_plan 且非远程的岗位不参与匹配。"""
    if not (cfg.get("match") or {}).get("strict_city_scope"):
        return False
    return not citymod.city_in_scope(job.get("city") or "", job.get("jd") or "", cfg)


def _top_jd_terms(jd: str, n: int = 8) -> list[str]:
    import jieba

    text = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9+#/\.]+", " ", jd or "")
    words = [w.strip() for w in jieba.lcut(text) if len(w.strip()) >= 2]
    stop = set("负责 熟悉 精通 掌握 具备 要求 任职 岗位 职责 工作 内容 能够 了解 参与 相关 "
               "以上 优先 加分 经验 能力 良好 优秀 以及 具有 公司 团队 支持 完成 进行 我们 你们".split())
    freq: dict[str, int] = {}
    for w in words:
        if w in stop or w.isdigit():
            continue
        freq[w] = freq.get(w, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    return [w for w, _ in ranked[:n]]


def _pitch(profile: dict, job: dict, matched: list[str], cfg: dict | None = None) -> str:
    name = profile.get("name") or ((cfg or {}).get("profile", {}) or {}).get("name") or "我"
    years = profile.get("years_experience") or 0
    yrs = f"{years:g}年" if years else ""
    title = job.get("title") or "该岗位"
    if matched:
        focus = f"主要负责{'、'.join(matched[:2])}方向的方案落地与现场实施"
    else:
        focus = "长期做基础设施方向的方案落地、现场实施与验收交付"
    return (
        f"您好，我是{name}，{yrs}一线项目交付经验，{focus}，"
        f"做过从环境部署、联调测试到验收交付的全流程。看到贵司「{title}」的需求，"
        f"和我的经历比较对口，方便的话想跟您聊两分钟，我把项目细节发您看看。"
    )


def score_job(job: dict, profile: dict, cfg: dict) -> dict:
    mcfg = cfg["match"]
    w = mcfg["weights"]
    p = cfg["profile"]

    resume_text = profile.get("text", "")
    jd_text = job.get("jd") or " ".join([job.get("title", "")] + job.get("tags", []))
    have = set(profile.get("skill_names", []))
    jd_sk = _jd_skills_cached(jd_text)

    # 1) 技能覆盖
    total_w = sum(jd_sk.values()) or 1.0
    matched = [s for s in jd_sk if s in have]
    missing = [s for s in jd_sk if s not in have]
    matched.sort(key=lambda s: -jd_sk[s])
    missing.sort(key=lambda s: -jd_sk[s])
    if jd_sk:
        skills_score = sum(jd_sk[s] for s in matched) / total_w
    else:
        skills_score = 0.5  # JD 里没抽到已知技能，给中性分，靠其他维度判

    # 2) 语义
    semantic = min(1.0, _cos(resume_text, jd_text) / 0.42)

    # 3) 标题
    title_score = _title_score(job.get("title", ""), p.get("target_titles") or [])

    # 4) 年限
    years = p.get("years_experience")
    if years is None:
        years = profile.get("years_experience") or 0
    lo, hi = tu.parse_years(job.get("experience", ""))
    exp_score = _exp_score(float(years or 0), lo, hi)

    # 5) 学历
    edu_score = _edu_score(tu.degree_rank(profile.get("degree") or p.get("degree")),
                           tu.degree_rank(job.get("degree", "")))

    # 6) 薪资
    sal_score = _salary_score(float(p.get("expected_monthly_salary") or 0),
                              job.get("salary_min"), job.get("salary_max"))

    # 7) 城市（按求职范围分级）
    city_score = _city_score(job.get("city", ""), cfg, jd_text)
    _c_score, _c_tier, _c_name = citymod.city_score(job.get("city", ""), jd_text, cfg)

    subs = {
        "skills": round(skills_score, 3),
        "semantic": round(semantic, 3),
        "title": round(title_score, 3),
        "experience": round(exp_score, 3),
        "education": round(edu_score, 3),
        "salary": round(sal_score, 3),
        "city": round(city_score, 3),
    }
    total = 100 * sum(w[k] * subs[k] for k in w)

    flags: list[str] = []
    for kw in mcfg.get("exclude_company_keywords", []):
        if kw and kw in (job.get("company") or ""):
            total *= 0.55
            flags.append(f"公司名含「{kw}」")
            break
    if not job.get("jd"):
        flags.append("无JD正文")
        total *= 0.93
    if not _c_tier and _c_name != "远程":
        flags.append("城市不在求职范围")
    if exp_score < 0.6:
        flags.append("年限不足")
    if edu_score < 1.0:
        flags.append("学历不达标")
    if not job.get("salary_ok", True):
        flags.append("薪资未解析")

    # ---- 建议 ----
    advice: list[str] = []
    if missing:
        top = "、".join(missing[:3])
        advice.append(
            f"JD 重点提到 {top}，简历里没有明确体现。若你确有相关经验，"
            f"请在工作/项目经历中写成「场景 + 你的动作 + 量化结果」，不要只堆名词；"
            f"如果没有，这条岗位命中率会打折，别强投。"
        )
    if semantic < 0.55 and total >= 60:
        jd_terms = _top_jd_terms(jd_text, 6)
        gap = [t for t in jd_terms if t not in resume_text]
        if gap:
            advice.append(
                f"简历和这条 JD 的用词差异较大，建议把 JD 里的说法（{'、'.join(gap[:4])}）"
                f"替换进简历的对应段落，让筛选方一眼看到匹配点。"
            )
    if title_score < 0.6 and total >= 60:
        advice.append(
            f"简历开头的求职意向里加上「{job.get('title')}」或同类岗位名，"
            "标题命中是 HR 初筛的第一道关。"
        )
    if exp_score < 0.85:
        advice.append(f"岗位要求 {job.get('experience') or '相关经验'}，你约 {years:g} 年。"
                      "投递时在招呼语里主动说明项目复杂度，而不是年限。")
    if job.get("salary_max") and float(p.get("expected_monthly_salary") or 0) > job["salary_max"]:
        advice.append(
            f"岗位上限约 {job['salary_max']:g}K，低于你的期望 "
            f"{p.get('expected_monthly_salary')}K，可作为保底或练手面试。"
        )
    if not advice:
        advice.append("匹配度较高，直接投；招呼语用生成的版本，把最相关的项目一句话说清。")
    if not job.get("jd"):
        advice = [a for a in advice if "匹配度较高" not in a]
        advice.insert(0, "还没抓到 JD 正文，当前分数只按岗位名/薪资/城市估算，"
                         "先跑 `python run.py enrich --max 30` 补全再决策。")

    return {
        "total": round(min(100.0, total), 1),
        "subs": subs,
        "matched": matched,
        "missing": missing[:8],
        "advice": advice,
        "pitch": _pitch(profile, job, matched, cfg),
        "flags": flags,
    }


_CACHE: dict[str, dict[str, float]] = {}


def _jd_skills_cached(jd_text: str) -> dict[str, float]:
    from .jd import jd_skills

    key = str(hash(jd_text))
    if key not in _CACHE:
        _CACHE[key] = jd_skills(jd_text) or {k: 1.0 for k in sk.extract_skills(jd_text)}
    return _CACHE[key]


def excluded_by_title(title: str, cfg: dict) -> bool:
    return any(k and k in (title or "") for k in cfg["match"].get("exclude_title_keywords", []))
