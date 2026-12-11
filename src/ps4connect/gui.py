"""Punto de entrada de la GUI (carga Qt solo si esta disponible)."""

from __future__ import annotations

import importlib.util
import sys


def available() -> bool:
    return importlib.util.find_spec("PySide6") is not None


def main(argv: list[str] | None = None) -> int:
    if not available():
        print("La GUI requiere PySide6 (paquete python3-pyside6).\n"
              "Tambien puedes usar: ps4connect menu", file=sys.stderr)
        return 1
    from .gui_qt import run

    return run(argv)
