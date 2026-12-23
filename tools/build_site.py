"""把库里的岗位 + 打分 + 台账状态渲染成一个自包含网页（离线也能看）。

用法：
    .\\.venv\\Scripts\\python.exe tools\\build_site.py
产出：
    求职匹配看板.html（单文件，双击即开；要看最新状态建议用 python run.py serve）
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from jobmatch.site import build_payload, render_html  # noqa: E402

OUT = ROOT / "求职匹配看板.html"


def main() -> None:
    payload = build_payload()
    OUT.write_text(render_html(payload), encoding="utf-8")
    jobs = payload["jobs"]
    by = {}
    for j in jobs:
        by[j["status"]] = by.get(j["status"], 0) + 1
    print(f"已生成：{OUT}")
    print(f"岗位 {len(jobs)} 条｜文件 {OUT.stat().st_size / 1024:.0f} KB｜状态分布 {by}")


if __name__ == "__main__":
    main()