"""Soporte de mandos Xbox (originales y clonicos).

PSX Connect no intercepta estos mandos: los maneja el driver del kernel
`xpad`. Lo que si hace la aplicacion es detectarlos, mostrarlos en el estado
y asegurarse de que `xpad` este precargado al arrancar.

Motivo: muchos clones se anuncian como Xbox 360 (`045e:028e`) y, si el
driver `xpad` no responde a tiempo en el primer enchufe, el firmware se
reenumera solo como mando PlayStation (`054c:0268`) y deja de funcionar en
los emuladores hasta reconectarlo. Precargar `xpad` evita esa carrera.
"""

from __future__ import annotations

import re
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


def _usb_ids(dev: Path) -> tuple[str, str]:
    """Busca idVendor/idProduct en los padres sysfs del dispositivo."""
    try:
        resolved = dev.resolve()
    except OSError:
        return "", ""
    for parent in (resolved, *resolved.parents):
        vendor = _read(parent / "idVendor")
        product = _read(parent / "idProduct")
        if vendor and product:
            return vendor.lower(), product.lower()
    return "", ""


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
        devices.append(XboxDevice(
            name=name,
            vendor=vendor,
            product=product,
            bus="usb" if vendor else "bluetooth",
            path=real,
            uniq=_read(dev / "uniq"),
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
        for event in events:
            devices.append(XboxDevice(
                name=name,
                vendor=vendor,
                product=product,
                bus="usb" if vendor else "bluetooth",
                path=f"/dev/input/{event.name}",
                uniq=uniq,
            ))
    return devices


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
