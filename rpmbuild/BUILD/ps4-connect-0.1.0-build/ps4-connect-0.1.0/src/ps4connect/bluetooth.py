"""Envoltorio de `bluetoothctl` y filtrado de mandos PS4."""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass

CONTROLLER_RE = re.compile(
    r"wireless controller|dualshock|dualsense|playstation|ps4|sony", re.I)
EXCLUDE_RE = re.compile(r"xbox|x-box", re.I)

DEVICE_RE = re.compile(r"Device ([0-9A-F:]{17})\s+(.*)")

MAC_RE = re.compile(r"^(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")


@dataclass(frozen=True)
class Device:
    mac: str
    name: str


def is_controller_name(name: str) -> bool:
    return bool(CONTROLLER_RE.search(name)) and not EXCLUDE_RE.search(name)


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
    return [d for d in list_devices("Paired") if is_controller_name(d.name)]


def connected_controllers() -> list[Device]:
    return [d for d in list_devices("Connected") if is_controller_name(d.name)]


def paired_controller_macs() -> list[str]:
    return [d.mac for d in paired_controllers()]


def connected_controller_mac() -> str | None:
    for device in connected_controllers():
        if is_connected(device.mac):
            return device.mac
    return None


def info(mac: str) -> str:
    return run(["bluetoothctl", "info", mac])


def is_connected(mac: str) -> bool:
    return bool(re.search(r"^\s*Connected:\s*yes", info(mac), re.M))


def is_paired(mac: str) -> bool:
    return bool(re.search(r"^\s*Paired:\s*yes", info(mac), re.M))


def scan_controllers(seconds: int = 9) -> list[str]:
    """MACs de mandos anunciandose durante un escaneo en vivo."""
    output = run(["bluetoothctl", "--timeout", str(seconds), "scan", "on"],
                 timeout=seconds + 5)
    found: list[str] = []
    seen: set[str] = set()
    for device in parse_devices(output):
        if device.mac in seen or not is_controller_name(device.name):
            continue
        seen.add(device.mac)
        found.append(device.mac)
    return found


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
    for device in paired_controllers() + connected_controllers() + list_devices():
        if device.mac in seen:
            continue
        seen.add(device.mac)
        if is_controller_name(device.name):
            return device
    return None
