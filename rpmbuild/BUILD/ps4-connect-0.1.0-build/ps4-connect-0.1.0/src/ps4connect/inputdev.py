"""Deteccion del dispositivo de entrada operativo del mando."""

from __future__ import annotations

import time
from pathlib import Path

from .bluetooth import CONTROLLER_RE, paired_controller_macs

SYSFS_INPUT = Path("/sys/class/input")
VIRTUAL_PAD_NAME = "Microsoft X-Box 360 pad"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def ps4_input_present(mac: str = "", root: Path = SYSFS_INPUT) -> bool:
    """True si existe una entrada operativa del mando o del gamepad virtual.

    `Connected: yes` por si solo no basta: el enlace del clon puede estar
    arriba sin que el kernel haya creado `/dev/input/eventX`.
    """
    for dev in sorted(root.glob("input*")):
        name = _read(dev / "name")
        if not name:
            continue
        if CONTROLLER_RE.search(name):
            uniq = _read(dev / "uniq")
            # Sin MAC concreta, cualquier mando vale. El gamepad del kernel
            # tiene uniq; el virtual del puente no.
            if not mac or not uniq or uniq.upper() == mac.upper():
                return True
        # Gamepad virtual del puente (uinput): perfil xpad. Un mando Xbox
        # real no cuelga de /sys/devices/virtual/input.
        if name == VIRTUAL_PAD_NAME:
            try:
                real = dev.resolve()
            except OSError:
                continue
            if "/virtual/input/" in str(real):
                return True
    return False


def wait_ps4_input(mac: str, seconds: int = 5) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        if ps4_input_present(mac):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(1)


def working_controller_mac() -> str | None:
    for mac in paired_controller_macs():
        if ps4_input_present(mac):
            return mac
    return None
