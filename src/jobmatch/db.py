"""SQLite 存储层：岗位、打分、抓取运行记录。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Iterable, Iterator

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id        TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    title         TEXT,
    company       TEXT,
    salary_text   TEXT,
    salary_min    REAL,
    salary_max    REAL,
    salary_months INTEGER DEFAULT 12,
    salary_ok     INTEGER DEFAULT 1,
    city          TEXT,
    district      TEXT,
    experience    TEXT,
    degree        TEXT,
    tags          TEXT,
    jd            TEXT,
    url           TEXT,
    hr_name       TEXT,
    hr_title      TEXT,
    active_status TEXT,
    keyword       TEXT,
    published_at  TEXT,
    collected_at  TEXT,
    is_demo       INTEGER DEFAULT 0,
    raw           TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);
CREATE INDEX IF NOT EXISTS idx_jobs_city ON jobs(city);

CREATE TABLE IF NOT EXISTS scores (
    job_id      TEXT PRIMARY KEY,
    total       REAL,
    subs        TEXT,
    matched     TEXT,
    missing     TEXT,
    advice      TEXT,
    pitch       TEXT,
    flags       TEXT,
    scored_at   TEXT
);

CREATE TABLE IF NOT EXISTS runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source       TEXT,
    keyword      TEXT,
    page         INTEGER,
    pages_total  INTEGER,
    collected    INTEGER,
    status       TEXT,
    note         TEXT,
    created_at   TEXT,
    city         TEXT DEFAULT ''
);
"""


@dataclass
class Job:
    source: str
    job_id: str
    title: str = ""
    company: str = ""
    salary_text: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_months: int = 12
    salary_ok: bool = True          # False = 薪资未能解析（如字体加密）
    city: str = ""
    district: str = ""
    experience: str = ""
    degree: str = ""
    tags: list[str] = field(default_factory=list)
    jd: str = ""
    url: str = ""
    hr_name: str = ""
    hr_title: str = ""
    active_status: str = ""
    keyword: str = ""
    published_at: str = ""
    collected_at: str = ""
    is_demo: bool = False
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def uid(self) -> str:
        return f"{self.source}:{self.job_id}"

    def to_row(self) -> tuple:
        d = asdict(self)
        return (
            self.uid, self.source, self.title, self.company, self.salary_text,
            self.salary_min, self.salary_max, self.salary_months, int(self.salary_ok),
            self.city, self.district, self.experience, self.degree,
            json.dumps(self.tags, ensure_ascii=False), self.jd, self.url,
            self.hr_name, self.hr_title, self.active_status, self.keyword,
            self.published_at, self.collected_at or now_str(), int(self.is_demo),
            json.dumps(d["raw"], ensure_ascii=False)[:200000],
        )


COLS = [
    "job_id", "source", "title", "company", "salary_text", "salary_min", "salary_max",
    "salary_months", "salary_ok", "city", "district", "experience", "degree", "tags",
    "jd", "url", "hr_name", "hr_title", "active_status", "keyword", "published_at",
    "collected_at", "is_demo", "raw",
]


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def conn(path=None) -> Iterator[sqlite3.Connection]:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(path))
    c.row_factory = sqlite3.Row
    try:
        c.executescript(SCHEMA)
        # 兼容旧库：runs 表补 city 列（城市优先级计划要按 城市+关键词 查最近采集时间）
        cols = {r["name"] for r in c.execute("PRAGMA table_info(runs)").fetchall()}
        if "city" not in cols:
            c.execute("ALTER TABLE runs ADD COLUMN city TEXT DEFAULT ''")
        yield c
        c.commit()
    finally:
        c.close()


def upsert_jobs(jobs: Iterable[Job]) -> tuple[int, int]:
    sql = (
        f"INSERT INTO jobs ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))}) "
        "ON CONFLICT(job_id) DO UPDATE SET "
        "title=excluded.title, company=excluded.company, salary_text=excluded.salary_text, "
        "salary_min=excluded.salary_min, salary_max=excluded.salary_max, "
        "salary_months=excluded.salary_months, salary_ok=excluded.salary_ok, "
        "city=excluded.city, district=excluded.district, experience=excluded.experience, "
        "degree=excluded.degree, tags=excluded.tags, "
        "jd=CASE WHEN length(excluded.jd) > length(jobs.jd) THEN excluded.jd ELSE jobs.jd END, "
        "url=excluded.url, hr_name=excluded.hr_name, hr_title=excluded.hr_title, "
        "active_status=excluded.active_status, collected_at=excluded.collected_at, "
        "raw=excluded.raw"
    )
    new = upd = 0
    with conn() as c:
        for job in jobs:
            cur = c.execute("SELECT 1 FROM jobs WHERE job_id=?", (job.uid,)).fetchone()
            c.execute(sql, job.to_row())
            if cur:
                upd += 1
            else:
                new += 1
    return new, upd


def all_job_ids(source: str | None = None) -> set[str]:
    """库里已有岗位的 uid 集合（形如 boss:xxx），用于采集时的增量过滤。"""
    q = "SELECT job_id FROM jobs"
    args: list[Any] = []
    if source:
        q += " WHERE source=?"
        args.append(source)
    with conn() as c:
        return {r["job_id"] for r in c.execute(q, args).fetchall()}


def insert_new_jobs(jobs: Iterable[Job]) -> tuple[int, int]:
    """增量入库：只插入库里没有的岗位；已存在的完全不改（保留原 collected_at / keyword / jd / 台账状态）。"""
    sql = f"INSERT INTO jobs ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})"
    new = skipped = 0
    with conn() as c:
        for job in jobs:
            cur = c.execute("SELECT 1 FROM jobs WHERE job_id=?", (job.uid,)).fetchone()
            if cur:
                skipped += 1
                continue
            c.execute(sql, job.to_row())
            new += 1
    return new, skipped


def load_jobs(source: str | None = None, include_demo: bool = True) -> list[dict]:
    q = "SELECT * FROM jobs WHERE 1=1"
    args: list[Any] = []
    if source:
        q += " AND source=?"
        args.append(source)
    if not include_demo:
        q += " AND is_demo=0"
    q += " ORDER BY collected_at DESC"
    with conn() as c:
        rows = [dict(r) for r in c.execute(q, args).fetchall()]
    for r in rows:
        r["tags"] = json.loads(r["tags"] or "[]")
        r["raw"] = json.loads(r["raw"] or "{}")
        r["salary_ok"] = bool(r["salary_ok"])
        r["is_demo"] = bool(r["is_demo"])
    return rows


def save_score(job_id: str, total: float, subs: dict, matched: list, missing: list,
               advice: list, pitch: str, flags: list) -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO scores (job_id,total,subs,matched,missing,advice,pitch,flags,scored_at) "
            "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET "
            "total=excluded.total, subs=excluded.subs, matched=excluded.matched, "
            "missing=excluded.missing, advice=excluded.advice, pitch=excluded.pitch, "
            "flags=excluded.flags, scored_at=excluded.scored_at",
            (job_id, total, json.dumps(subs, ensure_ascii=False),
             json.dumps(matched, ensure_ascii=False), json.dumps(missing, ensure_ascii=False),
             json.dumps(advice, ensure_ascii=False), pitch,
             json.dumps(flags, ensure_ascii=False), now_str()),
        )


def load_scored() -> list[dict]:
    sql = ("SELECT j.*, s.total, s.subs, s.matched, s.missing, s.advice, s.pitch, s.flags "
           "FROM jobs j JOIN scores s ON j.job_id = s.job_id ORDER BY s.total DESC")
    with conn() as c:
        rows = [dict(r) for r in c.execute(sql).fetchall()]
    for r in rows:
        for k in ("tags", "subs", "matched", "missing", "advice", "flags"):
            r[k] = json.loads(r[k] or ("[]" if k in ("matched", "missing", "advice", "flags") else "{}"))
        r["raw"] = json.loads(r["raw"] or "{}")
        r["salary_ok"] = bool(r["salary_ok"])
        r["is_demo"] = bool(r["is_demo"])
    return rows


ENRICH_KEYWORD = "__enrich__"


def log_run(source: str, keyword: str, page: int, pages_total: int,
            collected: int, status: str, note: str = "", city: str = "") -> None:
    with conn() as c:
        c.execute(
            "INSERT INTO runs (source,keyword,page,pages_total,collected,status,note,created_at,city)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (source, keyword, page, pages_total, collected, status, note, now_str(), city or ""),
        )


def log_enrich(source: str, job_id: str, ok: bool, note: str = "jd") -> None:
    """记录一条 JD 详情补抓；keyword='__enrich__'，不占用列表页额度。"""
    with conn() as c:
        c.execute(
            "INSERT INTO runs (source,keyword,page,pages_total,collected,status,note,created_at,city)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (source, ENRICH_KEYWORD, 1, 1, 1 if ok else 0, "ok" if ok else "miss",
             f"{job_id} {note}".strip()[:200], now_str(), ""),
        )


def pages_collected_today(source: str) -> int:
    today = datetime.now().strftime("%Y-%m-%d")
    with conn() as c:
        row = c.execute(
            "SELECT COALESCE(SUM(page),0) AS n FROM runs "
            "WHERE source=? AND substr(created_at,1,10)=? AND status='ok' AND keyword != ?",
            (source, today, ENRICH_KEYWORD),
        ).fetchone()
    return int(row["n"] or 0)


def details_fetched_today(source: str) -> int:
    today = datetime.now().strftime("%Y-%m-%d")
    with conn() as c:
        row = c.execute(
            "SELECT COUNT(*) AS n FROM runs WHERE source=? AND keyword=? "
            "AND status='ok' AND substr(created_at,1,10)=?",
            (source, ENRICH_KEYWORD, today),
        ).fetchone()
    return int(row["n"] or 0)


def enrich_missed() -> set[str]:
    """之前补抓过但没取到有效 JD 的岗位 uid（job_id 形如 boss:xxx），用于排到队尾。"""
    with conn() as c:
        rows = c.execute(
            "SELECT note FROM runs WHERE keyword=? AND status='miss'", (ENRICH_KEYWORD,)
        ).fetchall()
    out: set[str] = set()
    for r in rows:
        uid = (r["note"] or "").split(" ")[0].strip()
        if uid:
            out.add(uid)
    return out


def last_collected(source: str) -> dict[tuple[str, str], str]:
    """{(城市名, 关键词): 最近一次成功抓取时间}，用于城市优先级轮转。"""
    with conn() as c:
        rows = c.execute(
            "SELECT city, keyword, MAX(created_at) AS last FROM runs "
            "WHERE source=? AND status='ok' AND keyword != ? AND city IS NOT NULL AND city != '' "
            "GROUP BY city, keyword",
            (source, ENRICH_KEYWORD),
        ).fetchall()
    return {(r["city"], r["keyword"]): r["last"] for r in rows}


def stats() -> dict:
    with conn() as c:
        total = c.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"]
        demo = c.execute("SELECT COUNT(*) n FROM jobs WHERE is_demo=1").fetchone()["n"]
        by_src = {r["source"]: r["n"] for r in c.execute(
            "SELECT source, COUNT(*) n FROM jobs GROUP BY source").fetchall()}
        scored = c.execute(
            "SELECT COUNT(*) n FROM scores s JOIN jobs j ON j.job_id = s.job_id "
            "WHERE length(trim(coalesce(j.jd,''))) >= 60").fetchone()["n"]
    return {"total": total, "demo": demo, "by_source": by_src, "scored": scored}


def set_cooldown(source: str, minutes: int) -> None:
    """被风控后进入冷却期，期间不再请求该站，避免把账号/ip 拖进小黑屋。"""
    path = DB_PATH.parent / ".cooldown.json"
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[source] = (datetime.now() + __import__("datetime").timedelta(minutes=minutes)).strftime(
        "%Y-%m-%d %H:%M:%S")
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def cooldown_remaining(source: str) -> int:
    """返回剩余冷却分钟数，0 表示可正常抓取。"""
    path = DB_PATH.parent / ".cooldown.json"
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        until = datetime.strptime(data[source], "%Y-%m-%d %H:%M:%S")
    except Exception:
        return 0
    delta = (until - datetime.now()).total_seconds() / 60
    return max(0, int(delta))
