"""统一入口。

系统 python 一般没装这个项目的依赖（yaml / openpyxl / playwright…），直接 `python run.py xxx`
会报 ModuleNotFoundError。这里会自动检测并切到项目自带的 .venv 再跑，所以你用哪个 python
敲命令都行，不用记解释器路径。
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def venv_python() -> Path | None:
    for rel in (Path(".venv/Scripts/python.exe"), Path(".venv/bin/python")):
        p = ROOT / rel
        if p.exists():
            return p
    return None


def same_file(a: Path, b: Path) -> bool:
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def switch_to_venv() -> None:
    """用错解释器就带着原参数重启一次（用环境变量防止无限套娃）。"""
    if os.environ.get("JOBMATCH_NO_REEXEC") == "1":
        return
    py = venv_python()
    if py is None or same_file(sys.executable, py):
        return
    env = dict(os.environ, JOBMATCH_NO_REEXEC="1", PYTHONIOENCODING="utf-8")
    try:
        code = subprocess.call([str(py), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
    except KeyboardInterrupt:
        code = 0
    raise SystemExit(code)


def main() -> None:
    switch_to_venv()
    sys.path.insert(0, str(ROOT / "src"))
    try:
        from jobmatch.cli import main as cli_main
    except ModuleNotFoundError as e:
        py = venv_python() or ROOT / ".venv" / "Scripts" / "python.exe"
        print(f"[!] 缺依赖：{e.name}\n"
              f"    项目环境在 {ROOT / '.venv'}，装一遍依赖即可：\n"
              f"    \"{py}\" -m pip install -r requirements.txt")
        raise SystemExit(1)
    cli_main()


if __name__ == "__main__":
    main()