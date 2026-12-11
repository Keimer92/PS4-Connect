"""Instalacion: servicio systemd de usuario, lanzador y ajuste de BlueZ."""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import paths
from .config import load as load_config
from .log import log


def _quote(arg: str) -> str:
    """Comillas compatibles con systemd y con .desktop."""
    if not any(c in arg for c in " \t\"'\\"):
        return arg
    return '"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'


def userspacehid_ok(path: Path | None = None) -> bool:
    target = path or paths.BLUETOOTH_INPUT_CONF
    try:
        for line in target.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip().lower() == "userspacehid":
                return value.strip().lower() == "false"
    except OSError:
        return False
    return False


def packaged() -> bool:
    """True si la unidad viene instalada por el RPM."""
    return paths.SYSTEM_UNIT_FILE.exists()


def apply_userspacehid() -> bool:
    """Pone UserspaceHID=false en BlueZ (unica accion que necesita root)."""
    if userspacehid_ok():
        return True
    if shutil.which("pkexec") is None:
        return False
    if paths.POLKIT_HELPER.exists():
        try:
            subprocess.run(["pkexec", str(paths.POLKIT_HELPER), "apply"],
                           timeout=180, capture_output=True)
        except (subprocess.SubprocessError, OSError):
            return False
        time.sleep(1)
        return userspacehid_ok()
    script = """
set -e
cp -n /etc/bluetooth/input.conf /etc/bluetooth/input.conf.bak 2>/dev/null || true
if grep -q "^UserspaceHID" /etc/bluetooth/input.conf; then
    sed -i "s/^UserspaceHID.*/UserspaceHID=false/" /etc/bluetooth/input.conf
else
    sed -i "/^\\[General\\]/a UserspaceHID=false" /etc/bluetooth/input.conf
fi
systemctl restart bluetooth
"""
    try:
        subprocess.run(["pkexec", "bash", "-c", script], timeout=180,
                       capture_output=True)
    except (subprocess.SubprocessError, OSError):
        return False
    time.sleep(1)
    return userspacehid_ok()


def command(action: str) -> list[str]:
    """Comando del programa para una accion (daemon, menu...)."""
    exe = shutil.which("ps4connect")
    if exe:
        return [exe, action]
    return [sys.executable, "-m", "ps4connect", action]


def bridge_command() -> str:
    return " ".join(_quote(arg) for arg in command("daemon"))


def _pythonpath_line() -> str | None:
    if shutil.which("ps4connect"):
        return None
    src = Path(__file__).resolve().parents[1]
    return f"Environment=PYTHONPATH={_quote(str(src))}"


def unit_content() -> str:
    exec_start = " ".join(_quote(arg) for arg in command("daemon"))
    env = _pythonpath_line()
    lines = [
        "[Unit]",
        "Description=PS4 Connect - puente HID del mando PS4/clon",
        "After=graphical-session.target",
        "PartOf=graphical-session.target",
        "",
        "[Service]",
        "Type=simple",
        f"ExecStart={exec_start}",
    ]
    if env:
        lines.append(env)
    lines += [
        "Restart=always",
        "RestartSec=5",
        "Nice=10",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def desktop_content() -> str:
    exec_line = " ".join(_quote(arg) for arg in command("menu"))
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=PS4 Connect",
        "Comment=Conexion automatica del mando PS4 / PS4 clonico",
        f"Exec={exec_line}",
        "Icon=input-gaming",
        "Terminal=false",
        "Categories=Utility;",
        "StartupNotify=true",
        "",
    ])


def control(action: str, *extra: str) -> bool:
    args = ["systemctl", "--user", action, *extra]
    try:
        return subprocess.run(args, capture_output=True,
                              timeout=60).returncode == 0
    except (subprocess.SubprocessError, OSError):
        return False


def is_active() -> bool:
    return control("is-active", "--quiet", paths.SERVICE)


def is_enabled() -> bool:
    return control("is-enabled", "--quiet", paths.SERVICE)


def migrate_legacy_config() -> bool:
    """Copia el LED configurado en la version anterior, si hace falta."""
    legacy = paths.CONFIG_HOME / paths.LEGACY_APP_ID / "config"
    if paths.CONFIG_FILE.exists() or not legacy.exists():
        return False
    paths.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(legacy, paths.CONFIG_FILE)
    return True


def cleanup_legacy() -> list[Path]:
    """Detiene y elimina la instalacion anterior basada en bash."""
    removed: list[Path] = []
    if paths.LEGACY_UNIT_FILE.exists() or paths.LEGACY_BIN.exists():
        control("disable", "--now", paths.LEGACY_SERVICE)
    for path in (paths.LEGACY_UNIT_FILE, paths.LEGACY_BIN,
                 paths.LEGACY_BRIDGE_BIN, paths.LEGACY_DESKTOP_FILE):
        if path.exists():
            try:
                path.unlink()
                removed.append(path)
            except OSError:
                pass
    if removed:
        control("daemon-reload")
        log("instalacion anterior eliminada: "
            + ", ".join(str(p) for p in removed))
    return removed


def install() -> int:
    """Instala el servicio. Codigos: 0 ok, 1 error, 2 falta evdev, 4 root."""
    try:
        import evdev  # noqa: F401
    except ImportError:
        log("falta python3-evdev")
        return 2
    if not userspacehid_ok():
        log("aplicando UserspaceHID=false (requiere root)")
        if not apply_userspacehid():
            log("no se pudo aplicar UserspaceHID=false")
            return 4

    for directory in (paths.BIN_DIR, paths.UNIT_DIR, paths.APPS_DIR,
                      paths.STATE_DIR, paths.CONFIG_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    if packaged():
        # La unidad y el lanzador los instala el RPM; una copia en el
        # directorio del usuario tendria prioridad y podria quedar obsoleta.
        try:
            paths.UNIT_FILE.unlink()
        except OSError:
            pass
    else:
        paths.UNIT_FILE.write_text(unit_content(), encoding="utf-8")
        paths.DESKTOP_FILE.write_text(desktop_content(), encoding="utf-8")
    migrate_legacy_config()
    cleanup_legacy()

    control("daemon-reload")
    if not control("enable", paths.SERVICE):
        return 1
    if not control("restart", paths.SERVICE):
        return 1
    log("fix instalado y servicio iniciado")
    return 0


def uninstall() -> None:
    control("disable", "--now", paths.SERVICE)
    if not packaged():
        for path in (paths.UNIT_FILE, paths.DESKTOP_FILE):
            try:
                path.unlink()
            except OSError:
                pass
    else:
        # El RPM conserva sus archivos; solo quitamos una copia de usuario.
        try:
            paths.UNIT_FILE.unlink()
        except OSError:
            pass
    control("daemon-reload")
    log("fix desinstalado")


def current_led() -> str:
    return load_config().led
