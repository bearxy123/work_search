"""采集器公共工具。"""
from __future__ import annotations

from typing import Any


def deep_find(obj: Any, key: str, max_depth: int = 8) -> Any:
    """在嵌套 JSON 里递归找第一个匹配 key 的值（接口改版时非常有用）。"""
    stack = [(obj, 0)]
    while stack:
        cur, depth = stack.pop(0)
        if depth > max_depth:
            continue
        if isinstance(cur, dict):
            if key in cur and cur[key] not in (None, "", [], {}):
                return cur[key]
            stack.extend((v, depth + 1) for v in cur.values())
        elif isinstance(cur, list):
            stack.extend((v, depth + 1) for v in cur[:50])
    return None


def deep_find_list(obj: Any, keys: tuple[str, ...], max_depth: int = 8) -> list[dict]:
    """找第一个"元素是 dict 且命中 keys 之一"的列表。"""
    stack = [(obj, 0)]
    while stack:
        cur, depth = stack.pop(0)
        if depth > max_depth:
            continue
        if isinstance(cur, dict):
            for v in cur.values():
                stack.append((v, depth + 1))
        elif isinstance(cur, list):
            if cur and isinstance(cur[0], dict) and any(k in cur[0] for k in keys):
                return [x for x in cur if isinstance(x, dict)]
            stack.extend((v, depth + 1) for v in cur[:50])
    return []


class Blocked(RuntimeError):
    """命中风控 / 未登录 / 验证码。"""
