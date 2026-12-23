"""城市优先级计划：T1 武汉 → T2 武汉周边 → T3 长沙/合肥/南昌 → T4 深圳/上海/珠海/广州/南京/杭州。

配置来源：config.yaml → search.city_plan（有序列表，tier 越小越优先）。
所有城市码都写在配置里，缺某站城市码时该站跳过这个城市，不影响其它站点。
"""
from __future__ import annotations

import re

TIER_LABELS = {1: "武汉", 2: "武汉周边", 3: "长沙/合肥/南昌", 4: "深圳/上海/珠海/广州/南京/杭州"}

# 判断远程岗位的关键词（城市不在范围内时兜底）
REMOTE_MARKS = ("远程", "remote", "在家办公", "居家", "兼职远程")


def city_plan(cfg: dict) -> list[dict]:
    """返回规范化的城市计划列表（保持配置顺序）。"""
    search = cfg.get("search") or {}
    raw = search.get("city_plan") or []
    if not raw:
        # 兼容旧配置：只有单城市码
        profile = cfg.get("profile") or {}
        name = str(profile.get("current_city") or "武汉").strip()
        return [{
            "name": name, "tier": 1,
            "boss": str(search.get("city_code_boss") or "").strip(),
            "liepin": str(search.get("city_code_liepin") or "").strip(),
            "order": 0,
        }]
    out: list[dict] = []
    for i, item in enumerate(raw):
        if isinstance(item, str):
            item = {"name": item}
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        try:
            tier = int(item.get("tier") or 1)
        except (TypeError, ValueError):
            tier = 1
        out.append({
            "name": name,
            "tier": max(1, tier),
            "boss": str(item.get("boss") or "").strip(),
            "liepin": str(item.get("liepin") or "").strip(),
            "order": i,
        })
    return out


def tier_budgets(cfg: dict) -> dict[int, int]:
    """每个 tier 每天分到的页数预算；缺省按 [5, 4, 3, 3] 对齐 tier 序号。"""
    raw = (cfg.get("search") or {}).get("tier_daily_pages") or []
    defaults = [5, 4, 3, 3]
    tiers = sorted({c["tier"] for c in city_plan(cfg)}) or [1]
    out: dict[int, int] = {}
    for idx, tier in enumerate(tiers):
        val = raw[idx] if idx < len(raw) else defaults[min(idx, len(defaults) - 1)]
        try:
            out[tier] = max(0, int(val))
        except (TypeError, ValueError):
            out[tier] = 0
    return out


def tier_labels(cfg: dict) -> dict[int, str]:
    return {c["tier"]: TIER_LABELS.get(c["tier"], f"T{c['tier']}") for c in city_plan(cfg)}


def match_city(job_city: str, cfg: dict) -> dict | None:
    """岗位城市文本（如「武汉·洪山区」）命中的城市计划条目；没命中返回 None。"""
    text = job_city or ""
    if not text:
        return None
    for c in city_plan(cfg):
        if c["name"] and c["name"] in text:
            return c
    return None


def is_remote_city(job_city: str, jd: str = "") -> bool:
    blob = f"{job_city or ''} {jd or ''}".lower()
    return any(k in blob for k in REMOTE_MARKS)


def city_in_scope(job_city: str, jd: str, cfg: dict) -> bool:
    """岗位城市是否在求职范围内（范围外但标注远程的算在范围内）。"""
    if match_city(job_city, cfg):
        return True
    profile = cfg.get("profile") or {}
    if profile.get("acceptable_remote", True) and is_remote_city(job_city, jd):
        return True
    return False


def city_score(job_city: str, jd: str, cfg: dict) -> tuple[float, int | None, str]:
    """返回 (城市分, tier, 命中城市名)。

    城市分按 tier 给：T1 1.0、T2 0.9、T3 0.78、T4 0.66；
    范围外但明确远程的给 0.85；范围外的给 city_out_of_scope_score（默认 0.2）。
    """
    mcfg = cfg.get("match") or {}
    tier_scores = mcfg.get("city_tier_scores") or [1.0, 0.9, 0.78, 0.66]
    out_score = float(mcfg.get("city_out_of_scope_score", 0.2))
    hit = match_city(job_city, cfg)
    if hit:
        tier = hit["tier"]
        idx = tier - 1
        if 0 <= idx < len(tier_scores):
            return float(tier_scores[idx]), tier, hit["name"]
        # 超出配置的更高 tier：按最后一名处理
        return float(tier_scores[-1]), tier, hit["name"]
    if (cfg.get("profile") or {}).get("acceptable_remote", True) and is_remote_city(job_city, jd):
        return 0.85, None, "远程"
    return out_score, None, ""


_CITY_STRIP_RE = re.compile(r"[·\-－/|].*$")


def city_short(job_city: str) -> str:
    return _CITY_STRIP_RE.sub("", (job_city or "").strip())