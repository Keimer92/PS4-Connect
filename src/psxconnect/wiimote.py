"""Soporte de mandos Wii (Wiimote, Wii U Pro y clones) por Bluetooth.

El kernel los gestiona con `hid-wiimote`, que crea la entrada evdev. PSX
Connect no abre canales HID ni crea un gamepad virtual para ellos: solo los
detecta, empareja/conecta y los muestra en el estado y el diagnostico.

Emparejamiento: BlueZ exige por defecto (`ClassicBondedOnly=true`) que un
HID clasico este emparejado. Un Wiimote no usa SSP: con el boton rojo SYNC
(dentro de la tapa de las pilas) el plugin autopair de BlueZ responde el PIN
(unico, la direccion del adaptador) y el mando queda Bonded; entonces
`connect` crea el enlace HIDP y udev carga `hid-wiimote`. Con 1+2 el mando se
anuncia pero no admite emparejamiento ni reconexion automatica; solo sirve
si el sistema tiene `ClassicBondedOnly=false` (se intenta `connect` como
respaldo). Por eso `pair` se usa aqui sin agente interactivo: el plugin de
BlueZ responde antes y, si el mando no esta en modo SYNC, el agente
`NoInputNoOutput` rechaza rapidamente en vez de quedarse pidiendo un PIN.
"""

from __future__ import annotations

import platform
import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import bluetooth, inputdev
from .log import log

INPUT_CLASS = Path("/sys/class/input")
MODULE_DIR = Path("/lib/modules")
HID_MODULE = Path("/sys/module/hid_wiimote")
POWER_SUPPLY = Path("/sys/class/power_supply")

# Entradas principales que crea hid-wiimote: el Wiimote ("Nintendo Wii
# Remote") y el Wii U Pro ("Nintendo Wii Remote Pro Controller"). Las
# extensiones (Nunchuk, Classic Controller, Balance Board, acelerometro, IR)
# son entradas aparte con nombre propio.
MAIN_INPUT_RE = re.compile(
    r"^nintendo wii remote(?: pro controller)?$", re.I)


@dataclass(frozen=True)
class WiimoteDevice:
    """Mando Wii detectado como dispositivo de entrada del kernel."""

    name: str
    path: str = ""
    uniq: str = ""

    @property
    def label(self) -> str:
        return self.name


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def driver_loaded() -> bool:
    """True si hid-wiimote ya esta cargado (udev lo pide al conectar)."""
    return HID_MODULE.exists()


def driver_available(modules_root: Path = MODULE_DIR,
                     release: str = "") -> bool:
    """True si el modulo hid-wiimote existe para el kernel en marcha."""
    release = release or platform.release()
    path = modules_root / release / "kernel" / "drivers" / "hid"
    try:
        return any(path.glob("hid-wiimote.ko*"))
    except OSError:
        return False


def _main_inputs(root: Path):
    for dev in sorted(root.glob("input*")):
        name = _read(dev / "name")
        if not name or not MAIN_INPUT_RE.match(name):
            continue
        try:
            real = str(dev.resolve())
        except OSError:
            real = str(dev)
        if "/virtual/input/" in real:
            continue
        yield name, dev, real


def detect(root: Path = INPUT_CLASS) -> list[WiimoteDevice]:
    """Mandos Wii con entrada evdev activa (Wiimote o Wii U Pro)."""
    devices: list[WiimoteDevice] = []
    seen: set[str] = set()
    for name, dev, real in _main_inputs(root):
        if real in seen:
            continue
        seen.add(real)
        devices.append(WiimoteDevice(name=name, path=real,
                                     uniq=_read(dev / "uniq")))
    return devices


def event_devices(root: Path = INPUT_CLASS) -> list[WiimoteDevice]:
    """Mandos Wii con su nodo `/dev/input/eventN` para leerlos por evdev."""
    devices: list[WiimoteDevice] = []
    for name, dev, _real in _main_inputs(root):
        uniq = _read(dev / "uniq")
        for event in sorted(dev.glob("event*")):
            devices.append(WiimoteDevice(name=name,
                                         path=f"/dev/input/{event.name}",
                                         uniq=uniq))
    return devices


def battery_percent(mac: str = "") -> int | None:
    """Carga de la bateria del Wiimote conectado (sysfs), o None.

    El driver expone `wiimote_battery_*` en power_supply. Algunos kernels no
    incluyen la MAC en el nombre; si solo hay una bateria, se usa esa.
    """
    paths = sorted(POWER_SUPPLY.glob("wiimote_battery_*"))
    if not paths:
        return None
    if mac:
        matching = [p for p in paths if mac.upper() in p.name.upper()]
        if matching:
            paths = matching
        elif len(paths) > 1:
            # Varias baterias y ninguna coincide: no adivinar.
            return None
    if len(paths) > 1:
        return None
    text = _read(paths[0] / "capacity")
    return int(text) if text.isdigit() else None


def pair(mac: str, seconds: int = 20) -> bool:
    """Empareja el Wiimote con el plugin autopair de BlueZ (boton SYNC).

    No usa PIN textual: BlueZ responde internamente la direccion del
    adaptador. El agente `NoInputNoOutput` evita que un intento fallido (por
    ejemplo con 1+2) se quede esperando un PIN a mano.
    """
    mac = mac.upper()
    if bluetooth.is_paired(mac):
        return True
    output = bluetooth.run(
        ["bluetoothctl", "--agent", "NoInputNoOutput",
         "--timeout", str(seconds), "pair", mac],
        timeout=seconds + 5)
    paired = "Pairing successful" in output or bluetooth.is_paired(mac)
    if paired:
        log(f"Wiimote emparejado ({mac})")
    return paired


def _ready(mac: str) -> bool:
    return bluetooth.is_connected(mac) and inputdev.wiimote_input_present()


def connect(mac: str, seconds: float = 8.0) -> bool:
    """Empareja si hace falta, conecta y espera a la entrada evdev.

    Si ya esta emparejado (Bonded) solo hace `connect`. Si se detecta en
    modo SYNC, `pair` usa autopair y luego se conecta. Como respaldo para
    sistemas con `ClassicBondedOnly=false` se intenta `connect` aunque el
    emparejamiento falle (modo 1+2).
    """
    mac = mac.upper()
    if _ready(mac):
        return True

    # Un enlace ACL abierto sin emparejar (p. ej. tras probar 1+2) impide
    # que BlueZ inicie `pair` (InProgress). Se corta antes de emparejar.
    if not bluetooth.is_paired(mac) and bluetooth.is_connected(mac):
        bluetooth.run(["bluetoothctl", "disconnect", mac], timeout=10)
        time.sleep(0.5)

    paired = pair(mac)
    if paired or bluetooth.is_paired(mac):
        bluetooth.run(["bluetoothctl", "trust", mac])

    if not bluetooth.is_connected(mac):
        bluetooth.run(["bluetoothctl", "connect", mac], timeout=15)

    deadline = time.monotonic() + seconds
    while True:
        if _ready(mac):
            if not paired:
                bluetooth.run(["bluetoothctl", "trust", mac])
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.5)


def status_items() -> list[tuple[str, str, bool | None]]:
    """Filas para el diagnostico y la interfaz grafica."""
    loaded = driver_loaded()
    available = driver_available()
    devices = detect()
    if loaded:
        driver = "hid_wiimote cargado"
    elif available:
        driver = "listo (se carga al conectar)"
    else:
        driver = "modulo hid-wiimote no disponible"
    names = ", ".join(d.name for d in devices) if devices else "Ninguno"
    return [
        ("Soporte Wii", driver, loaded or available),
        ("Mandos Wii", names, bool(devices)),
    ]


def summary() -> str:
    """Linea corta para `psxconnect status`."""
    if driver_loaded():
        state = "hid_wiimote cargado"
    elif driver_available():
        state = "listo (hid_wiimote se carga al conectar)"
    else:
        state = "modulo hid-wiimote no disponible"
    devices = detect()
    if devices:
        state += " · " + ", ".join(d.name for d in devices)
    return state
