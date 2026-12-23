"""文本清洗、薪资 / 年限 / 学历解析。"""
from __future__ import annotations

import re
from datetime import date

NUM = r"(\d+(?:\.\d+)?)"

# 学历等级，用于比较
DEGREE_RANK = {
    "不限": 0, "学历不限": 0, "初中": 1, "中专": 1, "中技": 1, "高中": 1,
    "大专": 2, "专科": 2, "本科": 3, "学士": 3, "硕士": 4, "研究生": 4,
    "mba": 4, "emba": 4, "博士": 5, "博士后": 5,
}


def clean(text: str | None) -> str:
    if not text:
        return ""
    t = str(text).replace("\u3000", " ").replace("\xa0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\r\n?", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def parse_salary(text: str | None) -> tuple[float | None, float | None, int]:
    """把各种薪资写法统一成 (月薪下限K, 月薪上限K, 年薪月数)。

    支持：15-25K·14薪 / 20-40万/年 / 1.5-2万 / 300-500元/天 / 15K-25K / 面议
    """
    if not text:
        return None, None, 12
    t = clean(text).lower().replace(" ", "")
    months = 12
    m = re.search(r"[·*x×]?\s*(\d{2})\s*薪", t)
    if m:
        months = int(m.group(1))
    else:
        m = re.search(r"(\d{1,2})\s*薪", t)
        if m:
            months = int(m.group(1))

    if "面议" in t or "薪资面议" in t:
        return None, None, months

    # 元/天
    m = re.search(NUM + r"-" + NUM + r"元?/天", t)
    if m:
        lo, hi = float(m.group(1)) * 21.75 / 1000, float(m.group(2)) * 21.75 / 1000
        return round(lo, 1), round(hi, 1), months

    # 万/年
    m = re.search(NUM + r"-" + NUM + r"万/?年", t)
    if m:
        lo, hi = float(m.group(1)) * 10 / 12, float(m.group(2)) * 10 / 12
        return round(lo, 1), round(hi, 1), months

    # 万/月 或 万
    m = re.search(NUM + r"-" + NUM + r"万", t)
    if m:
        return round(float(m.group(1)) * 10, 1), round(float(m.group(2)) * 10, 1), months

    # k / 千
    m = re.search(NUM + r"-" + NUM + r"k", t)
    if m:
        return float(m.group(1)), float(m.group(2)), months

    # 元/月
    m = re.search(NUM + r"-" + NUM + r"元?/?月", t)
    if m:
        return round(float(m.group(1)) / 1000, 1), round(float(m.group(2)) / 1000, 1), months

    # 单个数字 + k
    m = re.search(NUM + r"k", t)
    if m:
        v = float(m.group(1))
        return v, v, months
    return None, None, months


def parse_years(text: str | None) -> tuple[float, float]:
    """把经验要求解析成 (下限, 上限)，上限 99 表示不限。"""
    if not text:
        return 0.0, 99.0
    t = clean(text)
    if any(k in t for k in ("不限", "无经验", "应届", "在校")):
        return 0.0, 99.0
    m = re.search(NUM + r"\s*[-~到]\s*" + NUM + r"\s*年", t)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(NUM + r"\s*年以[上内]", t)
    if m:
        v = float(m.group(1))
        return (v, 99.0) if "上" in t else (0.0, v)
    m = re.search(NUM + r"\s*年", t)
    if m:
        v = float(m.group(1))
        return v, v + 3
    if "1年以内" in t:
        return 0.0, 1.0
    return 0.0, 99.0


def degree_rank(text: str | None) -> int:
    if not text:
        return 0
    t = clean(text).lower()
    for key in ("博士后", "博士", "研究生", "mba", "emba", "硕士", "本科", "学士", "大专", "专科", "中专", "高中"):
        if key in t:
            return DEGREE_RANK.get(key, 0)
    return 0


def parse_experience_spans(text: str) -> float:
    """从简历正文里估算工作年限（年）。

    抓 "2019.07-2022.03" / "2019年7月—至今" 这类时间区间，合并重叠后求和。
    教育经历里的时间段会被剔除（同一区间出现在"教育"附近时跳过）。
    """
    if not text:
        return 0.0
    spans: list[tuple[date, date]] = []
    today = date.today()

    pat = re.compile(
        r"((?:19|20)\d{2})\s*[.\-/年]\s*(\d{1,2})?\s*[.\-/月]?\s*"
        r"(?:-|~|—|–|至|到|－)\s*"
        r"((?:19|20)\d{2})?\s*[.\-/年]?\s*(\d{1,2})?\s*[.\-/月]?\s*(至今|今|现在)?"
    )
    for m in pat.finditer(text):
        s_year = int(m.group(1))
        s_mon = int(m.group(2) or 7)
        if m.group(5):
            e_year, e_mon = today.year, today.month
        else:
            if not m.group(3):
                continue
            e_year = int(m.group(3))
            e_mon = int(m.group(4) or 6)
        if not (1 <= s_mon <= 12 and 1 <= e_mon <= 12):
            continue
        start = date(s_year, s_mon, 1)
        end = date(e_year, e_mon, 1)
        if end < start or (end - start).days < 60:
            continue
        spans.append((start, end))

    if not spans:
        return 0.0

    spans.sort()
    merged: list[list[date]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    total_days = sum((e - s).days for s, e in merged)
    years = total_days / 365.25
    # 教育经历常与工作经历时段重叠，总额不会超过"最早开始到现在"
    earliest = min(s for s, _ in merged)
    span_years = (today - earliest).days / 365.25
    return round(min(years, span_years), 1)


def extract_city(text: str, known: list[str] | None = None) -> str:
    cities = known or ["武汉", "北京", "上海", "深圳", "广州", "杭州", "南京", "成都",
                       "西安", "长沙", "郑州", "合肥", "苏州", "南昌", "重庆", "天津"]
    for c in cities:
        if c in (text or ""):
            return c
    return ""


def split_lines(text: str) -> list[str]:
    return [ln.strip(" ·-—\t") for ln in clean(text).split("\n") if ln.strip(" ·-—\t")]
