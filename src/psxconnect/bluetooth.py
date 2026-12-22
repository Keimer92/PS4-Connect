"""Envoltorio de `bluetoothctl` y filtrado de mandos PS4."""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass

CONTROLLER_RE = re.compile(
    r"wireless controller|dualshock|dualsense|playstation|ps4|sony", re.I)
EXCLUDE_RE = re.compile(r"xbox|x-box", re.I)
# Nombres que identifican claramente un mando PlayStation aunque el clon
# falsee el fabricante (los clones suelen anunciarse como 054C).
SONY_NAME_RE = re.compile(r"dualshock|dualsense|playstation|ps4|sony", re.I)
VENDOR_RE = re.compile(r"v([0-9A-Fa-f]{4})p", re.I)
SONY_VENDOR = "054C"
# Mandos Wii (Wiimote, Wii U Pro, clones): el kernel los gestiona con
# hid-wiimote. Para que BlueZ acepte el HIDP hay que emparejarlos con el
# boton rojo SYNC (el plugin autopair de BlueZ responde el PIN, que es la
# direccion del adaptador). Con 1+2 no se emparejan; solo funcionan sin
# enlace si ClassicBondedOnly=false. Se anuncian como "Nintendo RVL-CNT-01",
# "-TR", "-UC" (Pro) o "Nintendo RVL-WBC-01".
WIIMOTE_RE = re.compile(r"nintendo\s+rvl-(?:cnt|wbc)|wii\s*remote", re.I)
WIIMOTE_VENDOR = "057E"
# Lineas de escaneo que no son un dispositivo nuevo (RSSI, alias, etc.).
SCAN_SKIP_RE = re.compile(r"^\s*\[(?:CHG|DEL)\]")

DEVICE_RE = re.compile(r"Device ([0-9A-F:]{17})\s+(.*)")

MAC_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")

# Monitor D-Bus opcional. Si esta activo, el estado se lee de su cache y no
# se lanzan procesos `bluetoothctl` en cada consulta.
_monitor = None


def _monitor_snapshot() -> dict[str, dict] | None:
    monitor = _monitor
    if monitor is None or not monitor.ready:
        return None
    return monitor.snapshot()


def start_monitor() -> bool:
    """Arranca el monitor de BlueZ. False si no hay D-Bus disponible."""
    global _monitor
    if _monitor is not None and _monitor.ready:
        return True
    try:
        from .bluez import BluezMonitor
    except ImportError:
        return False
    monitor = BluezMonitor()
    if not monitor.start_and_wait():
        return False
    _monitor = monitor
    return True


def stop_monitor() -> None:
    global _monitor
    monitor = _monitor
    _monitor = None
    if monitor is not None:
        monitor.stop()


@dataclass(frozen=True)
class Device:
    mac: str
    name: str
    modalias: str = ""


def is_controller_name(name: str) -> bool:
    return (bool(CONTROLLER_RE.search(name))
            and not EXCLUDE_RE.search(name)
            and not is_wiimote_name(name))


def is_wiimote_name(name: str) -> bool:
    """True si el nombre anuncia un mando Wii (Wiimote / Wii U Pro)."""
    return bool(WIIMOTE_RE.search(name or ""))


def is_wiimote_device(name: str, modalias: str = "") -> bool:
    """True si el dispositivo es un mando Wii o un clon compatible.

    El nombre basta para los Wiimote originales. Algunos clones se anuncian
    como "Wireless Controller" con fabricante Nintendo (057E) en el modalias.
    """
    if is_wiimote_name(name):
        return True
    if not re.search(r"wireless controller", name or "", re.I):
        return False
    match = VENDOR_RE.search(modalias or "")
    return bool(match and match.group(1).upper() == WIIMOTE_VENDOR)


def is_ps4_device(name: str, modalias: str = "") -> bool:
    """True si el dispositivo parece realmente un mando PS4/PS4 clonico.

    "Wireless Controller" es un nombre generico que tambien usan clones de
    Xbox; si BlueZ conoce el fabricante (Modalias) y no es Sony, se descarta
    para no abrirle los canales HID del DualShock. Los nombres explicitos
    (DualShock, DualSense, PlayStation, Sony) se aceptan aunque el clon
    falsee el fabricante.
    """
    if not is_controller_name(name):
        return False
    if SONY_NAME_RE.search(name):
        return True
    match = VENDOR_RE.search(modalias or "")
    if match:
        return match.group(1).upper() == SONY_VENDOR
    # Sin informacion de fabricante se mantiene el comportamiento anterior.
    return True


def run(args: list[str], timeout: float = 20) -> str:
    """Ejecuta un comando y devuelve su salida (cadena vacia si falla)."""
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def parse_devices(output: str) -> list[Device]:
    devices: list[Device] = []
    for line in output.splitlines():
        match = DEVICE_RE.search(line.strip())
        if match:
            devices.append(Device(match.group(1).upper(), match.group(2)))
    return devices


def list_devices(state: str = "") -> list[Device]:
    args = ["bluetoothctl", "devices"]
    if state:
        args.append(state)
    return parse_devices(run(args))


def paired_controllers() -> list[Device]:
    snapshot = _monitor_snapshot()
    if snapshot is not None:
        return [Device(mac, info["name"], info.get("modalias", ""))
                for mac, info in snapshot.items()
                if info["paired"]
                and is_ps4_device(info["name"], info.get("modalias", ""))]
    return [d for d in list_devices("Paired") if is_controller_name(d.name)]


def connected_controllers() -> list[Device]:
    snapshot = _monitor_snapshot()
    if snapshot is not None:
        return [Device(mac, info["name"], info.get("modalias", ""))
                for mac, info in snapshot.items()
                if info["connected"]
                and is_ps4_device(info["name"], info.get("modalias", ""))]
    return [d for d in list_devices("Connected") if is_controller_name(d.name)]


def paired_controller_macs() -> list[str]:
    return [d.mac for d in paired_controllers()]


def paired_wiimotes() -> list[Device]:
    """Wiimotes emparejados en BlueZ (con el boton SYNC)."""
    snapshot = _monitor_snapshot()
    if snapshot is not None:
        return [Device(mac, info["name"], info.get("modalias", ""))
                for mac, info in snapshot.items()
                if info["paired"]
                and is_wiimote_device(info["name"], info.get("modalias", ""))]
    return [d for d in list_devices("Paired") if is_wiimote_name(d.name)]


def connected_wiimotes() -> list[Device]:
    snapshot = _monitor_snapshot()
    if snapshot is not None:
        return [Device(mac, info["name"], info.get("modalias", ""))
                for mac, info in snapshot.items()
                if info["connected"]
                and is_wiimote_device(info["name"], info.get("modalias", ""))]
    return [d for d in list_devices("Connected") if is_wiimote_name(d.name)]


def connected_controller_mac() -> str | None:
    for device in connected_controllers():
        if is_connected(device.mac):
            return device.mac
    return None


def info(mac: str) -> str:
    return run(["bluetoothctl", "info", mac])


def is_connected(mac: str) -> bool:
    snapshot = _monitor_snapshot()
    if snapshot is not None:
        entry = snapshot.get(mac.upper())
        if entry is not None:
            return bool(entry["connected"])
    return bool(re.search(r"^\s*Connected:\s*yes", info(mac), re.M))


def is_paired(mac: str) -> bool:
    snapshot = _monitor_snapshot()
    if snapshot is not None:
        entry = snapshot.get(mac.upper())
        if entry is not None:
            return bool(entry["paired"])
    return bool(re.search(r"^\s*Paired:\s*yes", info(mac), re.M))


def scan_devices(seconds: int = 9, transport: str = "on") -> list[Device]:
    """Dispositivos con nombre vistos durante un escaneo en vivo."""
    output = run(["bluetoothctl", "--timeout", str(seconds), "scan", transport],
                 timeout=seconds + 5)
    found: list[Device] = []
    seen: set[str] = set()
    for line in output.splitlines():
        if not line.strip() or SCAN_SKIP_RE.match(line):
            continue
        for device in parse_devices(line):
            if not device.name or device.mac in seen:
                continue
            seen.add(device.mac)
            found.append(device)
    return found


def scan_controllers(seconds: int = 9) -> list[str]:
    """MACs de mandos PS4 anunciandose durante un escaneo en vivo."""
    return [d.mac for d in scan_devices(seconds)
            if is_ps4_device(d.name)]


def scan_wiimotes(seconds: int = 12) -> list[Device]:
    """Wiimotes anunciandose. Solo BR/EDR: no usan Bluetooth LE."""
    return [d for d in scan_devices(seconds, transport="bredr")
            if is_wiimote_device(d.name)]


def try_connect(mac: str, attempts: int = 3, delay: float = 1.0) -> bool:
    if is_connected(mac):
        return True
    run(["bluetoothctl", "connect", mac], timeout=12)
    for _ in range(attempts):
        time.sleep(delay)
        if is_connected(mac):
            return True
        run(["bluetoothctl", "connect", mac], timeout=12)
    return is_connected(mac)


def find_controller(preferred: str = "") -> Device | None:
    if preferred:
        return Device(preferred.upper(), "")
    seen: set[str] = set()
    snapshot = _monitor_snapshot()
    candidates = paired_controllers() + connected_controllers()
    if snapshot is not None:
        candidates += [Device(mac, info["name"], info.get("modalias", ""))
                       for mac, info in snapshot.items()
                       if is_ps4_device(info["name"],
                                       info.get("modalias", ""))]
    else:
        candidates += list_devices()
    for device in candidates:
        if device.mac in seen:
            continue
        seen.add(device.mac)
        if is_ps4_device(device.name, device.modalias):
            return device
    return None
