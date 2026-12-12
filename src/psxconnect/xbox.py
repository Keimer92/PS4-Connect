"""Soporte de mandos Xbox (originales y clonicos).

PSX Connect no intercepta estos mandos: los maneja el driver del kernel
`xpad`. Lo que si hace la aplicacion es detectarlos, mostrarlos en el estado,
asegurarse de que `xpad` este precargado al arrancar y avisar cuando un clon
queda enumerado pero sin datos.

Precargar `xpad` desde el initramfs evita la carrera del primer enchufe. Aun
asi, algunos clones con cable se quedan mudos en el arranque en frio: aceptan
los paquetes de salida (LED/rumble) pero su endpoint de entrada nunca responde.
Se ha comprobado que eso no se recupera por software (reset de dispositivo,
reset/ciclo de puerto USB, reautorizar, recargar xpad ni `clear halt`); solo
un ciclo fisico del conector (desenchufar y volver a enchufar el cable) los
revive. `silent_pads` detecta ese estado para que la GUI y la CLI avisen.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

INPUT_CLASS = Path("/sys/class/input")
USB_DEVICES = Path("/sys/bus/usb/devices")
XPAD_MODULE = Path("/sys/module/xpad")

# Ficheros modules-load.d que pueden precargar xpad (RPM y instalacion pip).
MODULES_LOAD_FILES = (
    Path("/etc/modules-load.d/psx-connect.conf"),
    Path("/usr/lib/modules-load.d/psx-connect.conf"),
)

# Configuracion de dracut que carga xpad en el initramfs. Es la unica forma
# fiable de que el driver exista antes de que el kernel enumere el USB.
DRACUT_FILES = (
    Path("/etc/dracut.conf.d/psx-connect.conf"),
)

# "Microsoft X-Box 360 pad", "Xbox Wireless Controller", "Xbox One pad"...
XBOX_NAME_RE = re.compile(r"xbox|x-box", re.I)

# Fabricante Microsoft y productos USB de mandos Xbox conocidos (360, One,
# Series y varios clones que clonan la identidad).
XBOX_VENDORS = {"045e"}
XBOX_PRODUCTS = {
    "028e", "028f", "02d1", "02dd", "02e0", "02e3", "02ea", "02fd",
    "0b00", "0b05", "0b0a", "0b12", "0b13", "0b20", "0b22", "0b2a",
    "0b30", "0b32", "0b40",
}


@dataclass(frozen=True)
class XboxDevice:
    """Mando Xbox detectado en el sistema."""

    name: str
    vendor: str = ""
    product: str = ""
    bus: str = "usb"
    path: str = ""
    uniq: str = ""
    usb_path: str = ""

    @property
    def ident(self) -> str:
        if self.vendor and self.product:
            return f"{self.vendor}:{self.product}"
        return self.bus

    @property
    def label(self) -> str:
        return f"{self.name} ({self.ident})"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def is_xbox_name(name: str) -> bool:
    """True si el nombre de la entrada corresponde a un mando Xbox."""
    return bool(XBOX_NAME_RE.search(name or ""))


def is_xbox_usb(vendor: str, product: str, name: str = "") -> bool:
    """True si el par vendor:product (o el nombre) identifica un Xbox."""
    vendor = (vendor or "").lower()
    product = (product or "").lower()
    if is_xbox_name(name):
        return True
    return vendor in XBOX_VENDORS and product in XBOX_PRODUCTS


def _usb_dir(dev: Path) -> Path | None:
    """Directorio sysfs del dispositivo USB al que cuelga `dev`."""
    try:
        resolved = dev.resolve()
    except OSError:
        return None
    for parent in (resolved, *resolved.parents):
        if (parent / "idVendor").exists() and (parent / "idProduct").exists():
            return parent
    return None


def _usb_ids(dev: Path) -> tuple[str, str]:
    """Busca idVendor/idProduct en los padres sysfs del dispositivo."""
    parent = _usb_dir(dev)
    if parent is None:
        return "", ""
    return (_read(parent / "idVendor").lower(),
            _read(parent / "idProduct").lower())


def detect(root: Path = INPUT_CLASS) -> list[XboxDevice]:
    """Lista los mandos Xbox presentes (USB y Bluetooth).

    Se basa en el nombre que publica el kernel, que es el que ven SDL y los
    emuladores, y se enriquece con el VID:PID cuando cuelga de USB.
    """
    devices: list[XboxDevice] = []
    seen: set[str] = set()
    for dev in sorted(root.glob("input*")):
        name = _read(dev / "name")
        if not is_xbox_name(name):
            continue
        try:
            real = str(dev.resolve())
        except OSError:
            real = str(dev)
        if real in seen:
            continue
        seen.add(real)
        vendor, product = _usb_ids(dev)
        usb = _usb_dir(dev)
        devices.append(XboxDevice(
            name=name,
            vendor=vendor,
            product=product,
            bus="usb" if vendor else "bluetooth",
            path=real,
            uniq=_read(dev / "uniq"),
            usb_path=str(usb) if usb else "",
        ))
    return devices


def event_devices(root: Path = INPUT_CLASS) -> list[XboxDevice]:
    """Mandos Xbox con su nodo `/dev/input/eventN` para leerlos en la GUI.

    Se descartan las entradas virtuales (el gamepad que crea el puente para
    los DS4 tambien se llama "Microsoft X-Box 360 pad"): solo interesan los
    mandos reales que enumera el kernel/xpad.
    """
    devices: list[XboxDevice] = []
    for dev in sorted(root.glob("input*")):
        name = _read(dev / "name")
        if not is_xbox_name(name):
            continue
        try:
            real = str(dev.resolve())
        except OSError:
            real = str(dev)
        if "/virtual/input/" in real or "/virtual/" in real:
            continue
        events = sorted(dev.glob("event*"))
        if not events:
            continue
        vendor, product = _usb_ids(dev)
        uniq = _read(dev / "uniq")
        usb = _usb_dir(dev)
        for event in events:
            devices.append(XboxDevice(
                name=name,
                vendor=vendor,
                product=product,
                bus="usb" if vendor else "bluetooth",
                path=f"/dev/input/{event.name}",
                uniq=uniq,
                usb_path=str(usb) if usb else "",
            ))
    return devices


def _urbnum(device: XboxDevice) -> int | None:
    """Contador de URBs enviadas al dispositivo USB, o None si no existe."""
    if not device.usb_path:
        return None
    try:
        return int((Path(device.usb_path) / "urbnum").read_text().strip())
    except (OSError, ValueError):
        return None


def silent_pads(devices: list[XboxDevice] | None = None,
                sample_seconds: float = 1.0,
                opener=None) -> list[XboxDevice]:
    """Mandos Xbox enumerados que no envian ningun dato.

    Se abre el nodo evdev (eso activa la peticion de entrada de `xpad`) y se
    compara el contador `urbnum` del dispositivo USB antes y despues. Un mando
    sano recibe informes cada pocos milisegundos y el contador sube; un clon
    atascado deja la peticion pendiente y el contador no se mueve.

    Este estado no se recupera por software: hay que desenchufar y volver a
    enchufar el cable una vez. La aplicacion lo detecta para avisar.
    """
    if devices is None:
        devices = event_devices()
    if opener is None:
        from evdev import InputDevice as opener  # type: ignore[no-redef]

    silent: list[XboxDevice] = []
    for device in devices:
        if device.bus != "usb" or not device.usb_path:
            continue
        before = _urbnum(device)
        if before is None:
            continue
        handle = None
        try:
            handle = opener(device.path)
        except (ImportError, OSError, TypeError):
            continue
        try:
            time.sleep(sample_seconds)
            after = _urbnum(device)
        finally:
            try:
                handle.close()
            except (AttributeError, OSError):
                pass
        if after is not None and after <= before:
            silent.append(device)
    return silent


def xpad_loaded() -> bool:
    """True si el modulo xpad ya esta cargado en el kernel."""
    return XPAD_MODULE.exists()


def _loads_xpad(path: Path) -> bool:
    """True si el fichero modules-load.d pide xpad."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in lines.splitlines():
        line = line.split("#", 1)[0].strip()
        if line == "xpad":
            return True
    return False


def _dracut_loads_xpad(path: Path) -> bool:
    """True si un fichero de dracut fuerza xpad en el initramfs."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    for line in lines.splitlines():
        code = line.split("#", 1)[0].strip()
        if not code.startswith("force_drivers"):
            continue
        _, _, value = code.partition("=")
        if "xpad" in value.split():
            return True
    return False


def preload_configured(files: tuple[Path, ...] = MODULES_LOAD_FILES,
                       dracut_files: tuple[Path, ...] = DRACUT_FILES) -> bool:
    """True si xpad se carga al arrancar, incluido el initramfs.

    Precargarlo solo con modules-load.d no basta: ese servicio corre despues
    de que el USB enumere los mandos. En el initramfs (dracut) xpad ya esta
    cargado cuando el clon se enchufa, que es cuando necesita la
    inicializacion de Xbox.
    """
    if not any(_loads_xpad(path) for path in files):
        return False
    return any(_dracut_loads_xpad(path) for path in dracut_files)


def status_items() -> list[tuple[str, str, bool | None]]:
    """Filas para el diagnostico y la interfaz grafica."""
    loaded = xpad_loaded()
    configured = preload_configured()
    devices = detect()
    if devices:
        names = ", ".join(d.name for d in devices)
    else:
        names = "Ninguno"
    return [
        ("Soporte Xbox", "xpad cargado" if loaded else "xpad no cargado",
         loaded),
        ("Precarga al arrancar",
         "Initramfs + modules-load" if configured else "No configurada",
         configured),
        ("Mandos Xbox", names, bool(devices)),
    ]
