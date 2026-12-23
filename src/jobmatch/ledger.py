"""Excel 台账：你在网页上做的决策（待评估 / 投递区 / 已淘汰）就存在这里。

设计要点
--------
1. **Excel 是唯一真源**。网页勾选立刻回写；你在 Excel 里手改，下次读取自动生效。
2. **只存做过决定的行**。台账里没有的岗位 = 待评估，所以文件不会随岗位池无限膨胀。
3. **原子写**。先写临时文件再替换；Excel 正打开着这个文件时会被系统锁住，
   这里抛 LedgerLocked，由上层提示「请先关闭 Excel」，绝不产生半截文件。
4. **按表头定位列**。你调换列顺序、加自己的列都不会让程序读错。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .config import DATA

SHEET = "投递台账"
FILENAME = "投递台账.xlsx"

STATUS_PENDING = "待评估"
STATUS_APPLY = "投递区"
STATUS_DROP = "已淘汰"
STATUSES = [STATUS_PENDING, STATUS_APPLY, STATUS_DROP]

FEEDBACK_TODO = "待投递"
FEEDBACKS = ["待投递", "已投递", "已回复", "面试中", "已拒绝", "无回应"]

HEADERS = [
    "岗位ID", "状态", "反馈", "投递时间", "备注", "更新时间",
    "匹配分", "岗位", "公司", "薪资", "城市", "经验要求", "学历要求", "来源", "链接",
]
WIDTHS = {
    "岗位ID": 26, "状态": 10, "反馈": 10, "投递时间": 17, "备注": 34, "更新时间": 17,
    "匹配分": 8, "岗位": 32, "公司": 30, "薪资": 12, "城市": 12,
    "经验要求": 11, "学历要求": 10, "来源": 8, "链接": 44,
}


class LedgerLocked(RuntimeError):
    """台账被 Excel 等程序占用，无法写入。"""


@dataclass
class Decision:
    job_id: str
    status: str = STATUS_PENDING
    feedback: str = ""
    applied_at: str = ""
    note: str = ""
    updated_at: str = ""

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "feedback": self.feedback,
            "applied_at": self.applied_at,
            "note": self.note,
            "updated_at": self.updated_at,
        }


@dataclass
class Ledger:
    path: Path = field(default_factory=lambda: default_path())
    items: dict[str, Decision] = field(default_factory=dict)
    mtime: float = 0.0

    # ---------- 读 ----------
    @property
    def exists(self) -> bool:
        return self.path.exists()

    def stamp(self) -> float:
        try:
            return self.path.stat().st_mtime
        except OSError:
            return 0.0

    def changed_on_disk(self) -> bool:
        return self.stamp() != self.mtime

    def load(self, force: bool = False) -> "Ledger":
        """文件没变就直接用内存里的，变了（或 force）才重读。"""
        if not force and self.items and not self.changed_on_disk():
            return self
        self.items = {}
        self.mtime = self.stamp()
        if not self.exists:
            return self
        from openpyxl import load_workbook

        try:
            wb = load_workbook(self.path, data_only=True)
        except Exception:
            # 文件被 Excel 写坏/占用中读到一半：保留上一次的内存结果，下次再试
            return self
        ws = wb[SHEET] if SHEET in wb.sheetnames else wb.active
        rows = list(ws.iter_rows(values_only=True))
        wb.close()
        if not rows:
            return self
        head = [str(c or "").strip() for c in rows[0]]
        idx = {h: i for i, h in enumerate(head) if h}

        def cell(row, name):
            i = idx.get(name)
            if i is None or i >= len(row):
                return ""
            v = row[i]
            return "" if v is None else str(v).strip()

        for row in rows[1:]:
            jid = cell(row, "岗位ID")
            if not jid:
                continue
            status = cell(row, "状态")
            if status not in STATUSES:
                # 手填了不认识的状态：当成待评估，至少不会丢在黑洞里
                status = STATUS_PENDING
            self.items[jid] = Decision(
                job_id=jid,
                status=status,
                feedback=cell(row, "反馈"),
                applied_at=cell(row, "投递时间"),
                note=cell(row, "备注"),
                updated_at=cell(row, "更新时间"),
            )
        return self

    # ---------- 改 ----------
    def ensure(self) -> "Ledger":
        """第一次用时把带表头的空台账建出来，方便你直接打开看/改。"""
        if not self.exists:
            self._write({})
        return self

    def decide(self, job_ids, status: str, feedback: str | None = None,
               note: str | None = None, display: dict[str, dict] | None = None) -> dict:
        """把一批岗位改成指定状态并落盘，返回摘要。"""
        if status not in STATUSES:
            raise ValueError(f"未知状态：{status}")
        self.load()
        now = _now()
        for jid in job_ids:
            d = self.items.get(jid) or Decision(job_id=jid)
            if status == STATUS_APPLY:
                if d.status != STATUS_APPLY or not d.applied_at:
                    d.applied_at = now
                d.feedback = feedback or d.feedback or FEEDBACK_TODO
            elif status == STATUS_DROP:
                d.applied_at = d.applied_at if d.status == STATUS_APPLY else ""
            else:  # 回到待评估：清掉投递痕迹，保留备注
                d.applied_at = ""
                d.feedback = ""
            d.status = status
            if feedback is not None:
                d.feedback = feedback
            if note is not None:
                d.note = note
            d.updated_at = now
            self.items[jid] = d
        self._write(display or {})
        return self.summary()

    def set_fields(self, job_id: str, feedback: str | None = None,
                   note: str | None = None, display: dict[str, dict] | None = None) -> dict:
        """只改反馈/备注，不动状态。"""
        self.load()
        d = self.items.get(job_id)
        if d is None:
            d = Decision(job_id=job_id, status=STATUS_APPLY)
            self.items[job_id] = d
        if feedback is not None:
            d.feedback = feedback
        if note is not None:
            d.note = note
        d.updated_at = _now()
        self._write(display or {})
        return self.summary()

    def drop_pending_rows(self) -> None:
        """待评估且没有备注的行不必留在文件里（清空后等于没有记录）。"""
        self.items = {k: v for k, v in self.items.items()
                      if not (v.status == STATUS_PENDING and not v.note)}

    # ---------- 写 ----------
    def _write(self, display: dict[str, dict]) -> None:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.worksheet.datavalidation import DataValidation

        self.drop_pending_rows()
        order = {STATUS_APPLY: 0, STATUS_DROP: 1, STATUS_PENDING: 2}
        rows = sorted(self.items.values(),
                      key=lambda d: (order.get(d.status, 3),
                                     -_num((display.get(d.job_id) or {}).get("total"))))

        wb = Workbook()
        ws = wb.active
        ws.title = SHEET
        ws.append(HEADERS)

        head_fill = PatternFill("solid", fgColor="EEF3FF")
        for c in ws[1]:
            c.font = Font(bold=True, color="2A5CFF")
            c.fill = head_fill
            c.alignment = Alignment(vertical="center")
        ws.row_dimensions[1].height = 22

        for d in rows:
            info = display.get(d.job_id) or {}
            ws.append([
                d.job_id, d.status, d.feedback, d.applied_at, d.note, d.updated_at,
                info.get("total"), info.get("title", ""), info.get("company", ""),
                info.get("salary", ""), info.get("city", ""), info.get("experience", ""),
                info.get("degree", ""), info.get("source", ""), info.get("url", ""),
            ])

        for name, width in WIDTHS.items():
            if name in HEADERS:
                ws.column_dimensions[_col(name)].width = width
        ws.freeze_panes = "A2"
        if rows:
            ws.auto_filter.ref = f"A1:{_col(HEADERS[-1])}{len(rows) + 1}"
        for row in ws.iter_rows(min_row=2, max_col=len(HEADERS)):
            row[4].alignment = Alignment(wrap_text=False, vertical="top")

        dv_status = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"',
                                   allow_blank=False, showDropDown=False)
        dv_fb = DataValidation(type="list", formula1='"' + ",".join(FEEDBACKS) + '"',
                               allow_blank=True, showDropDown=False)
        ws.add_data_validation(dv_status)
        ws.add_data_validation(dv_fb)
        last = max(2, len(rows) + 1)
        dv_status.add(f"B2:B{max(last, 200)}")
        dv_fb.add(f"C2:C{max(last, 200)}")

        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.stem + ".tmp.xlsx")
        wb.save(tmp)
        wb.close()
        try:
            os.replace(tmp, self.path)
        except PermissionError as e:  # Windows：目标文件正被 Excel 打开
            try:
                tmp.unlink()
            except OSError:
                pass
            raise LedgerLocked(
                f"台账文件正被其他程序占用（多半是 Excel 还开着），请先关闭 "
                f"{self.path.name} 再试。") from e
        self.mtime = self.stamp()

    # ---------- 统计 ----------
    def summary(self) -> dict:
        cnt = {s: 0 for s in STATUSES}
        fb = {f: 0 for f in FEEDBACKS}
        for d in self.items.values():
            cnt[d.status] = cnt.get(d.status, 0) + 1
            if d.status == STATUS_APPLY and d.feedback:
                fb[d.feedback] = fb.get(d.feedback, 0) + 1
        return {"counts": cnt, "feedback": fb, "saved_at": _now(),
                "path": str(self.path)}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def default_path() -> Path:
    """默认台账位置；JOBMATCH_LEDGER 可指向别处（自动化测试用，避免污染真账）。"""
    override = os.environ.get("JOBMATCH_LEDGER")
    return Path(override) if override else DATA / FILENAME


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def _col(name: str) -> str:
    from openpyxl.utils import get_column_letter

    return get_column_letter(HEADERS.index(name) + 1)


def load_ledger(path: Path | None = None) -> Ledger:
    return Ledger(path=path or default_path()).load(force=True)


def apply_decision(job_ids, status: str, feedback: str | None = None,
                   display: dict[str, dict] | None = None) -> dict:
    """一次性接口：改状态并落盘。"""
    return Ledger().decide(job_ids, status, feedback=feedback, display=display)