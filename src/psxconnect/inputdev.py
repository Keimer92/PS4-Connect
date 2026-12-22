"""Deteccion del dispositivo de entrada operativo del mando."""

from __future__ import annotations

import time
from pathlib import Path

from .bluetooth import (CONTROLLER_RE, WIIMOTE_RE, connected_wiimotes,
                        paired_controller_macs)

SYSFS_INPUT = Path("/sys/class/input")
VIRTUAL_PAD_NAME = "Microsoft X-Box 360 pad"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _real_path(dev: Path) -> str:
    try:
        return str(dev.resolve())
    except OSError:
        return ""


def ps4_input_present(mac: str = "", root: Path = SYSFS_INPUT,
                      bluetooth_only: bool = False) -> bool:
    """True si existe una entrada operativa del mando o del gamepad virtual.

    `Connected: yes` por si solo no basta: el enlace del clon puede estar
    arriba sin que el kernel haya creado `/dev/input/eventX`.

    Con `bluetooth_only=True` se ignoran las entradas que cuelgan del bus
    USB. Un mando enchufado por cable funciona por su cuenta y no debe
    hacer que el daemon se salte el puente del enlace Bluetooth.
    """
    for dev in sorted(root.glob("input*")):
        name = _read(dev / "name")
        if not name:
            continue
        path = _real_path(dev)
        uniq = _read(dev / "uniq")
        # Cualquier entrada del kernel con la MAC del mando ya es operativa,
        # aunque el driver la nombre como Xbox (los clones usan nombres
        # distintos de "Wireless Controller").
        if mac and uniq and uniq.upper() == mac.upper():
            if bluetooth_only and "/bluetooth/" not in path:
                continue
            return True
        if CONTROLLER_RE.search(name):
            if bluetooth_only and "/bluetooth/" not in path:
                continue
            # Sin MAC concreta, cualquier mando vale. El gamepad del kernel
            # tiene uniq; el virtual del puente no.
            if not mac or not uniq or uniq.upper() == mac.upper():
                return True
        # Gamepad virtual del puente (uinput): perfil xpad. Un mando Xbox
        # real no cuelga de /sys/devices/virtual/input.
        if name == VIRTUAL_PAD_NAME:
            if "/virtual/input/" in path:
                return True
    return False


def wiimote_input_present(root: Path = SYSFS_INPUT,
                          bluetooth_only: bool = True) -> bool:
    """True si `hid-wiimote` ya creo la entrada evdev del Wiimote.

    Las entradas de extension (Nunchuk, Classic Controller...) tambien
    empiezan por "Nintendo Wii Remote"; para el enlace Bluetooth basta
    cualquiera de ellas. El driver no publica `uniq`, asi que se reconoce
    por el nombre.
    """
    for dev in sorted(root.glob("input*")):
        name = _read(dev / "name")
        if not name or not WIIMOTE_RE.search(name):
            continue
        path = _real_path(dev)
        if "/virtual/input/" in path:
            continue
        # Un adaptador Bluetooth USB cuelga de /usbX/.../bluetooth/hci0:
        # la marca fiable de enlace Bluetooth es /bluetooth/, no /usb.
        if bluetooth_only and "/bluetooth/" not in path:
            continue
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


def working_controller_mac(bluetooth_only: bool = False) -> str | None:
    for mac in paired_controller_macs():
        if ps4_input_present(mac, bluetooth_only=bluetooth_only):
            return mac
    return None


def working_wiimote_mac() -> str | None:
    """MAC del Wiimote conectado y operativo, o None."""
    if not wiimote_input_present():
        return None
    for device in connected_wiimotes():
        return device.mac
    return None
