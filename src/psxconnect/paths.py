"""Rutas XDG y constantes de la aplicacion."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "PSX Connect"
APP_ID = "psx-connect"
SERVICE = f"{APP_ID}.service"

# Carpeta de datos de usuario: nombre visible de la app (regla universal de
# Compass Go), no el identificador. APP_ID se reserva para servicio, paquetes
# y archivos .desktop.
APP_DIR_NAME = APP_NAME

# Instalacion anterior (script bash). Se migra al instalar.
LEGACY_APP_ID = "ps4-autoconnect"
LEGACY_SERVICE = f"{LEGACY_APP_ID}.service"

# Version anterior del mismo proyecto, con otro nombre. Se conserva la
# configuracion (LED, idioma, tema) al instalar la nueva.
PREVIOUS_APP_ID = "ps4-connect"


def _xdg(var: str, default: Path) -> Path:
    value = os.environ.get(var)
    return Path(value) if value else default


HOME = Path.home()
CONFIG_HOME = _xdg("XDG_CONFIG_HOME", HOME / ".config")
DATA_HOME = _xdg("XDG_DATA_HOME", HOME / ".local" / "share")
STATE_HOME = _xdg("XDG_STATE_HOME", HOME / ".local" / "state")

BIN_DIR = Path(os.environ.get("XDG_BIN_HOME") or HOME / ".local" / "bin")

CONFIG_DIR = CONFIG_HOME / APP_DIR_NAME
CONFIG_FILE = CONFIG_DIR / "config"

STATE_DIR = STATE_HOME / APP_DIR_NAME
LOG_FILE = STATE_DIR / "auto.log"
BRIDGE_TEST_LOG = STATE_DIR / "bridge-test.log"

UNIT_DIR = CONFIG_HOME / "systemd" / "user"
UNIT_FILE = UNIT_DIR / SERVICE

# Unidad y helper instalados por el paquete RPM.
SYSTEM_UNIT_FILE = Path("/usr/lib/systemd/user") / SERVICE
POLKIT_HELPER = Path("/usr/libexec/psx-connect/set-userspacehid")

APPS_DIR = DATA_HOME / "applications"
DESKTOP_FILE = APPS_DIR / f"{APP_ID}.desktop"

# Autoarranque de la GUI en la bandeja al iniciar sesion.
AUTOSTART_DIR = CONFIG_HOME / "autostart"
AUTOSTART_FILE = AUTOSTART_DIR / f"{APP_ID}.desktop"

LEGACY_UNIT_FILE = UNIT_DIR / LEGACY_SERVICE
LEGACY_BIN = BIN_DIR / LEGACY_APP_ID
LEGACY_BRIDGE_BIN = BIN_DIR / "ps4-hid-bridge"
LEGACY_DESKTOP_FILE = APPS_DIR / f"{LEGACY_APP_ID}.desktop"

# Carpetas anteriores con el identificador (psx-connect, ps4-connect) que se
# migran a APP_DIR_NAME al instalar.
IDENTIFIER_CONFIG_DIR = CONFIG_HOME / APP_ID
IDENTIFIER_CONFIG_FILE = IDENTIFIER_CONFIG_DIR / "config"
IDENTIFIER_STATE_DIR = STATE_HOME / APP_ID

# Datos de la version anterior ("PS4 Connect") que se migran al instalar.
PREVIOUS_CONFIG_DIR = CONFIG_HOME / PREVIOUS_APP_ID
PREVIOUS_CONFIG_FILE = PREVIOUS_CONFIG_DIR / "config"
PREVIOUS_STATE_DIR = STATE_HOME / PREVIOUS_APP_ID

BLUETOOTH_INPUT_CONF = Path("/etc/bluetooth/input.conf")
UINPUT = Path("/dev/uinput")
