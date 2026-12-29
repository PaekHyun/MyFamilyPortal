"""리팩토링 안전망 — 정적 검사 + 단위 테스트 한 번에.

실행: python scripts/check.py
- 모든 .py py_compile
- 모든 .js node --check (node 없으면 스킵 보고)
- pytest tests/ -q (pytest 없으면 스킵 보고)
실패 시 exit 1. app.main을 import하지 않으므로 data/를 건드리지 않는다.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def run(cmd: list[str], label: str) -> bool:
    print(f"[check] {label}: {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=ROOT)
    print(f"[check] {label}: {'OK' if r.returncode == 0 else 'FAILED'}")
    return r.returncode == 0


def main() -> int:
    ok = True
    ok &= run([PY, "-m", "py_compile",
               *[str(p) for p in sorted(ROOT.glob("app/**/*.py"))]], "py_compile")
    node = shutil.which("node")
    if node:
        js_files = sorted(ROOT.glob("app/static/js/*.js"))
        ok &= run([node, "--check", *[str(p) for p in js_files]], "node --check")
    else:
        print("[check] node 없음 — JS 검사 스킵")
    pytest = shutil.which("pytest") or str(Path(PY).parent / "pytest")
    if Path(pytest).exists() or shutil.which("pytest"):
        ok &= run([PY, "-m", "pytest", "tests/", "-q"], "pytest")
    else:
        print("[check] pytest 없음 — 단위 테스트 스킵 (uv pip install --python <python> pytest)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
