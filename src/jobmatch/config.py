"""配置加载与路径管理。"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
EXPORTS = DATA / "exports"
PROBE = DATA / "probe"
RESUME_DIR = DATA / "resume"
DB_PATH = DATA / "jobs.db"
RESUME_JSON = DATA / "resume.json"
CONFIG_PATH = ROOT / "config.yaml"

DEFAULT: dict[str, Any] = {
    "profile": {
        "name": "我",
        "target_titles": [],
        "current_city": "武汉",
        "cities": [],
        "acceptable_remote": True,
        "expected_monthly_salary": 15,
        "min_monthly_salary": 10,
        "years_experience": None,
        "degree": "本科",
    },
    "search": {
        "keywords": ["运维", "实施", "系统集成", "智算", "服务器"],
        "pages": 1,
        "city_code_boss": "101200100",
        "city_code_liepin": "170020",
        "city_plan": [
            {"name": "武汉", "tier": 1, "boss": "101200100", "liepin": "170020"},
        ],
        "tier_daily_pages": [5, 4, 3, 3],
    },
    "jd": {
        "min_length": 60,
    },
    "collector": {
        "port": 9222,
        "browser": "chrome",
        "profile_dir": ".browser-profile",
        "headless": False,
        "daily_page_limit": 15,
        "min_delay": 3.0,
        "max_delay": 7.5,
        "page_size": 30,
        "captcha_timeout": 180,
        "cooldown_minutes": 30,
        "enrich": {
            "daily_limit": 100,
            "min_delay": 2.5,
            "max_delay": 6.0,
            "batch_size": 8,
            "batch_pause_min": 12,
            "batch_pause_max": 25,
        },
    },
    "match": {
        "city_tier_scores": [1.0, 0.9, 0.78, 0.66],
        "city_out_of_scope_score": 0.2,
        "strict_city_scope": True,
        "weights": {
            "skills": 0.40,
            "semantic": 0.20,
            "title": 0.12,
            "experience": 0.12,
            "education": 0.06,
            "salary": 0.06,
            "city": 0.04,
        },
        "min_score": 55,
        "exclude_company_keywords": [],
        "exclude_title_keywords": [],
    },
}


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, val in (override or {}).items():
        if isinstance(val, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], val)
        else:
            out[key] = val
    return out


def load_config(path: Path | None = None) -> dict[str, Any]:
    path = path or CONFIG_PATH
    raw = {}
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    cfg = _merge(DEFAULT, raw)
    cfg["_root"] = str(ROOT)
    return cfg


KEYWORD_MAX_LEN = 24
KEYWORD_MAX_COUNT = 30
_KEYWORDS_LINE_RE = re.compile(r"^(?P<indent>[ \t]*)keywords\s*:(?P<rest>.*)$")


def normalize_keywords(raw) -> list[str]:
    """清洗关键词：去首尾/多余空白、去重、去换行等控制字符，并做数量/长度校验。"""
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise ValueError("keywords 必须是列表")
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if item is None:
            continue
        s = "".join(ch for ch in str(item) if ch.isprintable()).strip()
        s = " ".join(s.split())
        if not s:
            continue
        if len(s) > KEYWORD_MAX_LEN:
            raise ValueError(f"关键词太长（最多 {KEYWORD_MAX_LEN} 个字）：{s[:KEYWORD_MAX_LEN]}…")
        if s in seen:
            continue
        seen.add(s)
        out.append(s)
    if not out:
        raise ValueError("至少保留一个关键词")
    if len(out) > KEYWORD_MAX_COUNT:
        raise ValueError(f"关键词最多 {KEYWORD_MAX_COUNT} 个")
    return out


def save_keywords(keywords, path: Path | None = None) -> list[str]:
    """把搜索关键词写回 config.yaml 的 search.keywords。

    只替换这一段，其余配置和注释原样保留（不整份 yaml.dump，避免注释丢失）。
    返回清洗后的关键词列表。
    """
    path = Path(path or CONFIG_PATH)
    clean = normalize_keywords(keywords)
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    lines = text.splitlines()

    start = None
    for i, line in enumerate(lines):
        if re.match(r"^search\s*:\s*(#.*)?$", line):
            start = i
            break

    if start is not None:
        end = len(lines)
        for j in range(start + 1, len(lines)):
            ln = lines[j]
            if ln.strip() and not ln[0].isspace() and not ln.lstrip().startswith("#"):
                end = j
                break
        kidx = None
        for i in range(start + 1, end):
            m = _KEYWORDS_LINE_RE.match(lines[i])
            if m:
                kidx = i
                indent = m.group("indent") or "  "
                break
        if kidx is not None:
            stop = kidx + 1
            while stop < end:
                ln = lines[stop]
                if not ln.strip():
                    break
                cur_indent = len(ln) - len(ln.lstrip())
                if cur_indent > len(indent) and ln.lstrip().startswith("-"):
                    stop += 1
                    continue
                break
            block = [f"{indent}keywords:"] + [
                f"{indent}  - {json.dumps(k, ensure_ascii=False)}" for k in clean
            ]
            lines[kidx:stop] = block
        else:
            # search 段里没有 keywords 键：插在 search: 行后面
            block = ["  keywords:"] + [f"    - {json.dumps(k, ensure_ascii=False)}" for k in clean]
            lines[start + 1:start + 1] = block
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines += ["search:", "  keywords:"] + [
            f"    - {json.dumps(k, ensure_ascii=False)}" for k in clean
        ]

    new_text = "\n".join(lines) + "\n"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(new_text, encoding="utf-8")
    os.replace(tmp, path)
    return clean


def ensure_dirs() -> None:
    for d in (DATA, EXPORTS, PROBE, RESUME_DIR):
        d.mkdir(parents=True, exist_ok=True)


def profile_dir(cfg: dict) -> Path:
    p = Path(cfg["collector"].get("profile_dir") or ".browser-profile")
    return p if p.is_absolute() else ROOT / p


def env_no_proxy() -> None:
    """本地 CDP 连接不能被系统代理劫持。"""
    for key in ("NO_PROXY", "no_proxy"):
        cur = os.environ.get(key, "")
        for host in ("127.0.0.1", "localhost"):
            if host not in cur:
                os.environ[key] = (cur + "," + host).strip(",")
