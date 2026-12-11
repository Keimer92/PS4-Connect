"""Registro en archivo y rotacion simple."""

from __future__ import annotations

import time
from pathlib import Path

from . import paths


def log(message: str, path: Path | None = None) -> None:
    target = path or paths.LOG_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(f"{time.strftime('%F %T')} {message}\n")


def rotate(path: Path | None = None, max_bytes: int = 262144,
           keep_lines: int = 300) -> None:
    target = path or paths.LOG_FILE
    try:
        if target.stat().st_size <= max_bytes:
            return
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        target.write_text("\n".join(lines[-keep_lines:]) + "\n", encoding="utf-8")
    except OSError:
        return
