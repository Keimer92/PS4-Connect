"""Registro de gamepads virtuales activos y comandos para el puente.

El puente escribe `pads.json` (MAC -> /dev/input/eventX) al crear cada
gamepad, y la GUI lo lee para mostrar una pestana por mando. La GUI deja
comandos en `commands/<MAC>.cmd` y el puente los ejecuta (por ahora,
rumble de los motores).
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from . import paths

PADS_FILE = paths.STATE_DIR / "pads.json"
COMMANDS_DIR = paths.STATE_DIR / "commands"
BATTERY_FILE = paths.STATE_DIR / "battery.json"

_lock = threading.Lock()


def _read_json(path: Path, default: dict) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, dict) else default


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def _read() -> dict[str, str]:
    data = _read_json(PADS_FILE, {})
    return {str(k).upper(): str(v) for k, v in data.items()}


def _write(data: dict[str, str]) -> None:
    _write_json(PADS_FILE, data)


def register(mac: str, event_path: str) -> None:
    with _lock:
        data = _read()
        data[mac.upper()] = event_path
        _write(data)


def unregister(mac: str) -> None:
    with _lock:
        data = _read()
        if data.pop(mac.upper(), None) is not None:
            _write(data)


def list_pads() -> dict[str, str]:
    with _lock:
        return _read()


def command_file(mac: str) -> Path:
    return COMMANDS_DIR / f"{mac.upper()}.cmd"


def send_command(mac: str, text: str) -> None:
    target = command_file(mac)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text.strip() + "\n", encoding="utf-8")


def take_command(mac: str) -> str:
    target = command_file(mac)
    try:
        text = target.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    try:
        target.unlink()
    except OSError:
        pass
    return text


def broadcast_command(text: str) -> int:
    """Envia una orden a todos los mandos activos. Devuelve cuantos hay."""
    macs = list_pads()
    for mac in macs:
        send_command(mac, text)
    return len(macs)


def set_battery(mac: str, percent: int, status: str) -> None:
    """Publica la bateria del mando para que la GUI la lea."""
    with _lock:
        data = _read_json(BATTERY_FILE, {})
        entry = {"percent": int(percent), "status": str(status)}
        if data.get(mac.upper()) == entry:
            return
        data[mac.upper()] = entry
        _write_json(BATTERY_FILE, data)


def get_battery(mac: str) -> tuple[int, str] | None:
    """(porcentaje, estado) o None si aun no hay dato."""
    with _lock:
        entry = _read_json(BATTERY_FILE, {}).get(mac.upper())
    if not isinstance(entry, dict):
        return None
    try:
        return int(entry.get("percent", -1)), str(entry.get("status", "unknown"))
    except (TypeError, ValueError):
        return None
