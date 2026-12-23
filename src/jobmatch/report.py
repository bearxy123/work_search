"""报告输出：Markdown 匹配报告 + Excel 明细 + 市场画像。"""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import jd as jdmod
from . import skills as sk
from .config import EXPORTS

BUCKETS = [(80, "强匹配·优先投"), (70, "匹配良好·可投"), (55, "有差距·保底"), (0, "不建议投")]


def bucket(total: float) -> str:
    for th, label in BUCKETS:
        if total >= th:
            return label
    return "不建议投"


def _salary_str(j: dict) -> str:
    if j.get("salary_text"):
        return j["salary_text"]
    if j.get("salary_min"):
        return f"{j['salary_min']:g}-{j['salary_max']:g}K"
    return "面议"


def _esc(s: str) -> str:
    return (s or "").replace("|", "／").replace("\n", " ")


def market_analysis(jobs: list[dict], profile: dict) -> dict:
    from .jd import jd_skills

    have = set(profile.get("skill_names", []))
    skill_counter: Counter = Counter()
    for j in jobs:
        jd_sk = j.get("_jd_skills")
        if jd_sk is None:
            jd_sk = jd_skills(j.get("jd") or " ".join([j.get("title") or ""] + (j.get("tags") or [])))
            j["_jd_skills"] = jd_sk
        for s, w in jd_sk.items():
            skill_counter[s] += 1

    have_counter = Counter({s: c for s, c in skill_counter.items() if s in have})
    gap_counter = Counter({s: c for s, c in skill_counter.items() if s not in have})

    # 薪资分布（按月薪上限）
    sal: dict[str, list[float]] = {}
    for j in jobs:
        c = (j.get("city") or "未知").split("·")[0]
        if j.get("salary_min") and j.get("salary_max"):
            sal.setdefault(c, []).append((j["salary_min"] + j["salary_max"]) / 2)

    sal_stat = {}
    for c, vals in sal.items():
        vals.sort()
        sal_stat[c] = {
            "n": len(vals),
            "min": round(vals[0], 1),
            "median": round(vals[len(vals) // 2], 1),
            "max": round(vals[-1], 1),
        }

    exp_counter: Counter = Counter()
    for j in jobs:
        exp_counter[(j.get("experience") or "不限").strip()] += 1

    return {
        "total": len(jobs),
        "top_skills": skill_counter.most_common(20),
        "have_skills": have_counter.most_common(20),
        "gap_skills": gap_counter.most_common(20),
        "salary_by_city": sal_stat,
        "experience_dist": exp_counter.most_common(),
        "companies": Counter([j.get("company") or "未知" for j in jobs]).most_common(10),
    }


def render_markdown(scored: list[dict], profile: dict, cfg: dict,
                    market: dict, top: int = 15) -> str:
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    p = cfg["profile"]
    # 有 JD 正文的岗位分数更可信，统一排前面
    scored = sorted(scored, key=lambda j: (bool((j.get("jd") or "").strip()), j.get("total", 0)),
                    reverse=True)
    real = [j for j in scored if not j.get("is_demo")]
    demo_note = ""
    if len(real) != len(scored):
        demo_note = (f"\n> ⚠️ 其中 {len(scored) - len(real)} 条是**演示数据**（is_demo=1），"
                     "只用于验证流程，正式决策请以真实抓取结果为准。\n")

    good = [j for j in scored if j["total"] >= 80]
    ok = [j for j in scored if 70 <= j["total"] < 80]
    mid = [j for j in scored if 55 <= j["total"] < 70]

    L: list[str] = []
    L.append("# 求职匹配报告\n")
    L.append(f"- 生成时间：{now}")
    L.append(f"- 简历：{Path(profile.get('file', '')).name or '未提供'}"
             f"（{profile.get('chars', 0)} 字，识别 {len(profile.get('skill_names', []))} 项技能）")
    L.append(f"- 参评岗位：{len(scored)} 条（真实 {len(real)} 条）")
    no_jd = sum(1 for j in scored if not (j.get("jd") or "").strip())
    if no_jd:
        L.append(f"- ⚠️ 其中 {no_jd} 条还没抓到 JD 正文，分数只基于标题/标签，"
                 "建议先跑 `python run.py enrich` 补全再决策")
    L.append(f"- 目标：{'、'.join(p.get('target_titles', [])[:3])} · "
             f"城市 {'、'.join(p.get('cities') or ['不限'])} · "
             f"期望 {p.get('expected_monthly_salary')}K")
    if demo_note:
        L.append(demo_note)
    L.append("")
    L.append("## 一、总体分布\n")
    L.append("| 分档 | 数量 | 含义 |")
    L.append("|---|---|---|")
    L.append(f"| ≥80 | {len(good)} | 强匹配，优先投，当天投完 |")
    L.append(f"| 70-79 | {len(ok)} | 匹配良好，改一版简历就投 |")
    L.append(f"| 55-69 | {len(mid)} | 有明确缺口，保底或练手 |")
    L.append(f"| <55 | {len(scored) - len(good) - len(ok) - len(mid)} | 不建议投 |")
    L.append("")

    L.append("## 二、推荐投递清单\n")
    L.append("> 排序规则：**已抓到 JD 正文的排前面**（分数可信），缺 JD 的排在后面仅供参考。\n")
    L.append("| # | 匹配分 | JD | 岗位 | 公司 | 薪资 | 城市 | 经验 | 命中 | 缺口 | 来源 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for i, j in enumerate(scored[:top], 1):
        has_jd = "✓" if (j.get("jd") or "").strip() else "✗"
        L.append(
            f"| {i} | **{j['total']:g}** | {has_jd} | {_esc(j.get('title'))} | {_esc(j.get('company'))} "
            f"| {_esc(_salary_str(j))} | {_esc((j.get('city') or '').split('·')[0])} "
            f"| {_esc(j.get('experience') or '-')} "
            f"| {len(j.get('matched') or [])} | {_esc('、'.join((j.get('missing') or [])[:3])) or '-'} "
            f"| {j.get('source')} |"
        )
    L.append("")

    L.append(f"## 三、逐条分析（前 {min(top, len(scored))} 条）\n")
    for i, j in enumerate(scored[:top], 1):
        subs = j.get("subs") or {}
        L.append(f"### {i}. {j.get('title')} · {j.get('company')} · {j['total']:g} 分\n")
        L.append(f"- 薪资：{_salary_str(j)} ｜ 城市：{j.get('city') or '-'} ｜ "
                 f"经验：{j.get('experience') or '-'} ｜ 学历：{j.get('degree') or '-'}")
        if j.get("url"):
            L.append(f"- 链接：{j['url']}")
        if j.get("flags"):
            L.append(f"- 提示：{'；'.join(j['flags'])}")
        L.append("- 维度得分：" + " ｜ ".join(
            f"{k} {v:.2f}" for k, v in subs.items()))
        if j.get("matched"):
            L.append(f"- 命中技能：{'、'.join((j.get('matched') or [])[:10])}")
        if j.get("missing"):
            L.append(f"- 缺口技能：{'、'.join(j.get('missing') or [])}")
        for a in (j.get("advice") or [])[:3]:
            L.append(f"- 建议：{a}")
        L.append(f"- 打招呼：\"{j.get('pitch', '')}\"")
        L.append("")

    L.append("## 四、市场画像\n")
    L.append(f"共 {market['total']} 条岗位。\n")
    L.append("**招聘方最常提的技能（你已具备的）**\n")
    L.append("| 技能 | 出现次数 | 类别 |")
    L.append("|---|---|---|")
    for s, n in market["have_skills"][:12]:
        L.append(f"| {s} | {n} | {sk.skill_cat(s)} |")
    L.append("")
    L.append("**市场高频但简历缺失的技能（优先补）**\n")
    L.append("| 技能 | 出现次数 | 类别 |")
    L.append("|---|---|---|")
    for s, n in market["gap_skills"][:12]:
        L.append(f"| {s} | {n} | {sk.skill_cat(s)} |")
    L.append("")
    if market["salary_by_city"]:
        L.append("**薪资分布（按岗位月薪中位值，单位 K）**\n")
        L.append("| 城市 | 样本 | 最低 | 中位 | 最高 |")
        L.append("|---|---|---|---|---|")
        for c, st in market["salary_by_city"].items():
            L.append(f"| {c} | {st['n']} | {st['min']} | {st['median']} | {st['max']} |")
        L.append("")
    if market["experience_dist"]:
        L.append("**经验要求分布**：" + "；".join(f"{k} {v} 条" for k, v in market["experience_dist"]))
        L.append("")

    L.append("## 五、下一步动作\n")
    gaps = [s for s, _ in market["gap_skills"][:5]]
    steps = [f"先投 ≥80 分的 {len(good)} 条，招呼语直接用报告里的版本，不要群发同一句。"]
    if gaps:
        steps.append(f"简历补强优先级：{'、'.join(gaps)}。有过相关经历就写进项目，"
                     "没做过就在面试里主动说明替代方案。")
    steps.append("70-79 分的那批，按每条下面的「建议」改完再投，改完重跑 `python run.py match` 看分数变化。")
    steps.append("隔 2-3 天重跑 `collect` 抓新岗位（增量去重），别一次抓太多页。")
    for i, s in enumerate(steps, 1):
        L.append(f"{i}. {s}")
    L.append("")
    return "\n".join(L)


def write_report(text: str, out_dir: Path | None = None) -> Path:
    out_dir = out_dir or EXPORTS
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"匹配报告_{datetime.now():%Y%m%d_%H%M%S}.md"
    path.write_text(text, encoding="utf-8")
    latest = out_dir / "匹配报告_最新.md"
    latest.write_text(text, encoding="utf-8")
    return path


def write_excel(scored: list[dict], market: dict, out_dir: Path | None = None,
                cfg: dict | None = None) -> Path:
    """写 Excel 明细：兜底过滤，只输出抓到 JD 正文（≥ jd.min_length）的岗位。"""
    import pandas as pd

    scored = [j for j in scored if jdmod.is_jd_ready(j, cfg)]
    out_dir = out_dir or EXPORTS
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"岗位匹配明细_{datetime.now():%Y%m%d_%H%M%S}.xlsx"

    rows = []
    for i, j in enumerate(scored, 1):
        subs = j.get("subs") or {}
        rows.append({
            "排名": i,
            "匹配分": j["total"],
            "分档": bucket(j["total"]),
            "岗位": j.get("title"),
            "公司": j.get("company"),
            "薪资": _salary_str(j),
            "月薪下限K": j.get("salary_min"),
            "月薪上限K": j.get("salary_max"),
            "城市": j.get("city"),
            "经验要求": j.get("experience"),
            "学历要求": j.get("degree"),
            "技能分": subs.get("skills"),
            "语义分": subs.get("semantic"),
            "标题分": subs.get("title"),
            "年限分": subs.get("experience"),
            "命中技能": "、".join(j.get("matched") or []),
            "缺口技能": "、".join(j.get("missing") or []),
            "提示": "；".join(j.get("flags") or []),
            "来源": j.get("source"),
            "链接": j.get("url"),
            "演示数据": "是" if j.get("is_demo") else "否",
            "抓取时间": j.get("collected_at"),
        })
    df = pd.DataFrame(rows)

    mrows = [{"类型": "你的优势技能", "技能": s, "岗位提及数": n, "类别": sk.skill_cat(s)}
             for s, n in market["have_skills"][:20]]
    mrows += [{"类型": "市场缺口技能", "技能": s, "岗位提及数": n, "类别": sk.skill_cat(s)}
              for s, n in market["gap_skills"][:20]]
    mdf = pd.DataFrame(mrows)

    srows = [{"城市": c, "样本数": st["n"], "月薪最低K": st["min"],
              "月薪中位K": st["median"], "月薪最高K": st["max"]}
             for c, st in market["salary_by_city"].items()]
    sdf = pd.DataFrame(srows)

    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="岗位匹配明细", index=False)
        mdf.to_excel(xw, sheet_name="技能画像", index=False)
        if srows:
            sdf.to_excel(xw, sheet_name="薪资分布", index=False)
        for ws in xw.book.worksheets:
            for col in ws.columns:
                width = max((len(str(c.value or "")) for c in col), default=8)
                ws.column_dimensions[col[0].column_letter].width = min(48, max(10, width * 1.5))
            ws.freeze_panes = "A2"
    return path


def dump_json(data, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path
