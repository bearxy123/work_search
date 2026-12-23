"""简历读取与结构化：docx / pdf / txt / md → 纯文本 + 技能画像。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import skills as sk
from . import textutil as tu
from .config import RESUME_JSON, RESUME_DIR

SUPPORTED = {".docx", ".doc", ".pdf", ".txt", ".md", ".markdown"}

SECTION_KEYS = [
    ("求职意向", ["求职意向", "期望职位", "目标岗位"]),
    ("个人优势", ["个人优势", "自我评价", "个人简介", "核心优势", "专业技能"]),
    ("工作经历", ["工作经历", "工作经验", "职业经历", "任职经历"]),
    ("项目经历", ["项目经历", "项目经验", "核心项目"]),
    ("教育背景", ["教育背景", "教育经历", "学历"]),
    ("技能证书", ["技能证书", "证书", "专业技能", "技能清单"]),
    ("其他", ["其他", "附加信息", "兴趣爱好"]),
]


def _read_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts: list[str] = []
    for p in doc.paragraphs:
        if p.text.strip():
            parts.append(p.text.strip())
    for tb in doc.tables:
        for row in tb.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            cells = [c for c in cells if c]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    out = []
    for page in reader.pages:
        out.append(page.extract_text() or "")
    return "\n".join(out)


def read_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _read_docx(path)
    if suffix == ".pdf":
        return _read_pdf(path)
    if suffix in (".txt", ".md", ".markdown"):
        for enc in ("utf-8", "utf-8-sig", "gbk"):
            try:
                return path.read_text(encoding=enc)
            except UnicodeDecodeError:
                continue
        return path.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".doc":
        raise RuntimeError("不支持旧版 .doc，请在 Word 里另存为 .docx 或导出 PDF")
    raise RuntimeError(f"不支持的简历格式：{suffix}")


def _headings(lines: list[str]) -> list[tuple[int, str]]:
    heads: list[tuple[int, str]] = []
    for i, ln in enumerate(lines):
        plain = ln.strip(" *#【】[]:：\t")
        if not plain or len(plain) > 14:
            continue
        for canon, keys in SECTION_KEYS:
            if any(k == plain or (k in plain and len(plain) <= len(k) + 4) for k in keys):
                heads.append((i, canon))
                break
    return heads


def split_sections(text: str) -> dict[str, str]:
    lines = text.split("\n")
    heads = _headings(lines)
    sections: dict[str, str] = {}
    for idx, (i, canon) in enumerate(heads):
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        body = "\n".join(lines[i + 1:end]).strip()
        if body:
            sections[canon] = (sections.get(canon, "") + "\n" + body).strip()
    return sections


def strip_sections(text: str, drop: set[str]) -> str:
    """去掉指定章节（如教育背景），避免把在校时间算成工作年限。"""
    lines = text.split("\n")
    heads = _headings(lines)
    if not heads:
        return text
    out: list[str] = []
    pos = 0
    for idx, (i, canon) in enumerate(heads):
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        if canon in drop:
            out.extend(lines[pos:i])
            pos = end
    out.extend(lines[pos:])
    return "\n".join(out)


def _context_snippets(text: str, skill: str, limit: int = 2) -> list[str]:
    """抓技能在简历里的上下文，用于"这条技能你写在哪"的核对。"""
    aliases = [skill.lower()]
    for s in sk.SKILLS:
        if s.name == skill:
            aliases += [a.lower() for a in s.aliases]
    low = text.lower()
    out: list[str] = []
    for a in aliases:
        start = 0
        while len(out) < limit:
            pos = low.find(a, start)
            if pos < 0:
                break
            ls = low.rfind("\n", 0, pos) + 1
            le = low.find("\n", pos)
            le = len(low) if le < 0 else le
            seg = text[ls:le].strip()
            if 4 <= len(seg) <= 160 and seg not in out:
                out.append(seg)
            start = pos + len(a)
        if len(out) >= limit:
            break
    return out


def _guess_name(text: str) -> str:
    for ln in [x.strip() for x in text.split("\n")[:3] if x.strip()]:
        m = re.fullmatch(r"(?:姓名[:：]\s*)?([\u4e00-\u9fa5]{2,4})", ln)
        if m:
            return m.group(1)
        m = re.match(r"^([\u4e00-\u9fa5]{2,4})\s*[|｜/·\s]", ln)
        if m:
            return m.group(1)
    return ""


def build_profile(path: Path, name: str | None = None) -> dict:
    text = tu.clean(read_text(path))
    if len(text) < 80:
        raise RuntimeError(
            f"简历正文只读到 {len(text)} 个字符，可能是扫描版 PDF 或表格排版。"
            "请换成 docx 或文字版 PDF 再试。"
        )
    sections = split_sections(text)
    found = sk.extract_skills(text)
    years = tu.parse_experience_spans(strip_sections(text, {"教育背景"}))
    if years <= 0:
        years = tu.parse_experience_spans(text)
    degree = ""
    for k in ("博士", "硕士", "研究生", "本科", "大专"):
        if k in text:
            degree = k
            break
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)
    phone = re.search(r"1[3-9]\d{9}", text)

    ranked = sorted(found.items(), key=lambda kv: (-sk.skill_weight(kv[0]), -kv[1]))
    skill_detail = []
    for nm, cnt in ranked:
        skill_detail.append({
            "name": nm,
            "cat": sk.skill_cat(nm),
            "weight": sk.skill_weight(nm),
            "count": cnt,
            "evidence": _context_snippets(text, nm),
        })

    profile = {
        "file": str(path),
        "name": name or _guess_name(text),
        "chars": len(text),
        "years_experience": years,
        "degree": degree,
        "email": (email.group(0) if email else ""),
        "phone_mask": (phone.group(0)[:3] + "****" + phone.group(0)[-2:] if phone else ""),
        "sections": list(sections.keys()),
        "skills": skill_detail,
        "skill_names": [s["name"] for s in skill_detail],
        "text": text,
    }
    RESUME_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESUME_JSON.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    return profile


def find_resume_file(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            raise FileNotFoundError(f"简历文件不存在：{p}")
        return p
    RESUME_DIR.mkdir(parents=True, exist_ok=True)
    cands = [p for p in RESUME_DIR.iterdir() if p.suffix.lower() in SUPPORTED]
    if not cands:
        raise FileNotFoundError(
            f"{RESUME_DIR} 里没有简历文件。把简历（docx/pdf）放进去，"
            "或运行：python run.py resume --file \"D:\\我的简历.docx\""
        )
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def load_profile() -> dict:
    if not RESUME_JSON.exists():
        raise FileNotFoundError("还没有解析过简历，先运行：python run.py resume")
    return json.loads(RESUME_JSON.read_text(encoding="utf-8"))
