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


MODULES_LOAD_FILE = Path("/etc/modules-load.d/psx-connect.conf")
DRACUT_FILE = Path("/etc/dracut.conf.d/psx-connect.conf")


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


def xpad_preload_ok(path: Path | None = None,
                    dracut: Path | None = None) -> bool:
    """True si xpad se carga al arrancar, incluido el initramfs.

    La precarga en modules-load.d llega despues de que el kernel enumera el
    USB; por eso ademas se pide a dracut que cargue xpad desde el initramfs,
    antes del primer enchufe de los clones.
    """
    target = path or MODULES_LOAD_FILE
    try:
        for line in target.read_text(encoding="utf-8").splitlines():
            if line.split("#", 1)[0].strip() == "xpad":
                break
        else:
            return False
    except OSError:
        return False
    dracut_file = dracut or DRACUT_FILE
    try:
        for line in dracut_file.read_text(encoding="utf-8").splitlines():
            code = line.split("#", 1)[0].strip()
            if not code.startswith("force_drivers"):
                continue
            _, _, value = code.partition("=")
            if "xpad" in value.split():
                return True
    except OSError:
        return False
    return False


def packaged() -> bool:
    """True si la unidad viene instalada por el RPM."""
    return paths.SYSTEM_UNIT_FILE.exists()


def apply_userspacehid() -> bool:
    """Ajusta UserspaceHID=false y precarga xpad (acciones que necesitan root).

    Ambas se hacen en una sola peticion de permisos. Si UserspaceHID ya esta
    bien solo se toca la precarga de xpad (sin reiniciar Bluetooth, que
    desconectaria el mando). La precarga incluye el initramfs: cargar xpad en
    modules-load.d llega tarde y algunos clones se quedan sin datos hasta que
    se reconectan.
    """
    need_hid = not userspacehid_ok()
    need_xpad = not xpad_preload_ok()
    if not need_hid and not need_xpad:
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
        return userspacehid_ok() and xpad_preload_ok()
    script = """
set -e
changed_hid=0
conf=/etc/bluetooth/input.conf
if [ -f "$conf" ]; then
    if ! grep -q '^[[:space:]]*UserspaceHID=false' "$conf"; then
        cp -n "$conf" "$conf.bak" 2>/dev/null || true
        if grep -q '^[[:space:]]*UserspaceHID' "$conf"; then
            sed -i "s/^[[:space:]]*UserspaceHID.*/UserspaceHID=false/" "$conf"
        elif grep -q '^\\[General\\]' "$conf"; then
            sed -i "/^\\[General\\]/a UserspaceHID=false" "$conf"
        else
            printf '\\n[General]\\nUserspaceHID=false\\n' >> "$conf"
        fi
        changed_hid=1
    fi
fi
mods=/etc/modules-load.d/psx-connect.conf
mkdir -p "$(dirname "$mods")"
touch "$mods"
if ! grep -qx 'xpad' "$mods"; then
    echo xpad >> "$mods"
fi
initrd=/etc/dracut.conf.d/psx-connect.conf
mkdir -p "$(dirname "$initrd")"
if [ ! -f "$initrd" ]; then
    printf '%s\\n' 'force_drivers+=" xpad "' \\
        'install_items+=" /etc/modules-load.d/psx-connect.conf "' > "$initrd"
fi
if command -v dracut >/dev/null 2>&1; then
    dracut -f >/dev/null 2>&1 || true
fi
modprobe xpad 2>/dev/null || true
if [ "$changed_hid" = 1 ]; then
    systemctl restart bluetooth
fi
"""
    try:
        subprocess.run(["pkexec", "bash", "-c", script], timeout=180,
                       capture_output=True)
    except (subprocess.SubprocessError, OSError):
        return False
    time.sleep(1)
    return userspacehid_ok() and xpad_preload_ok()


def command(action: str) -> list[str]:
    """Comando del programa para una accion (daemon, menu...)."""
    exe = shutil.which("psxconnect")
    if exe:
        return [exe, action]
    return [sys.executable, "-m", "psxconnect", action]


def bridge_command() -> str:
    return " ".join(_quote(arg) for arg in command("daemon"))


def _pythonpath_line() -> str | None:
    if shutil.which("psxconnect"):
        return None
    src = Path(__file__).resolve().parents[1]
    return f"Environment=PYTHONPATH={_quote(str(src))}"


def unit_content() -> str:
    exec_start = " ".join(_quote(arg) for arg in command("daemon"))
    env = _pythonpath_line()
    lines = [
        "[Unit]",
        "Description=PSX Connect - puente HID de mandos PS4 y soporte Xbox",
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
        "RestartPreventExitStatus=3",
        "Nice=10",
        "",
        "[Install]",
        "WantedBy=default.target",
        "",
    ]
    return "\n".join(lines)


def desktop_content() -> str:
    exec_line = " ".join(_quote(arg) for arg in command("gui"))
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=PSX Connect",
        "Comment=Conexion automatica de mandos PS4 y Xbox",
        f"Exec={exec_line}",
        "Icon=psx-connect",
        "Terminal=false",
        "Categories=Utility;",
        "StartupNotify=true",
        "",
    ])


def autostart_content() -> str:
    """Entrada XDG que arranca la GUI minimizada en la bandeja."""
    exec_line = " ".join(_quote(arg) for arg in command("gui") + ["--tray"])
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=PSX Connect",
        "Comment=Conexion automatica de mandos PS4 y Xbox",
        f"Exec={exec_line}",
        "Icon=psx-connect",
        "Terminal=false",
        "Categories=Utility;",
        "StartupNotify=false",
        "X-GNOME-Autostart-enabled=true",
        "X-KDE-autostart-after=panel",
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


def migrate_previous_app() -> bool:
    """Conserva la configuracion de la version anterior ("PS4 Connect" o la
    carpeta con el identificador psx-connect)."""
    for source, label in (
        (paths.CONFIG_HOME / paths.APP_ID / "config", paths.APP_ID),
        (paths.PREVIOUS_CONFIG_DIR / "config", paths.PREVIOUS_APP_ID),
    ):
        if paths.CONFIG_FILE.exists():
            return False
        if not source.exists():
            continue
        paths.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, paths.CONFIG_FILE)
        log(f"configuracion migrada desde {label}")
        return True
    return False


def migrate_previous_state() -> bool:
    """Mueve el estado (pads, bateria, locks) de la carpeta antigua con el
    identificador a la carpeta con el nombre de la app."""
    if paths.STATE_DIR.exists():
        return False
    for source in (paths.STATE_HOME / paths.APP_ID, paths.PREVIOUS_STATE_DIR):
        if not source.exists():
            continue
        try:
            paths.STATE_DIR.parent.mkdir(parents=True, exist_ok=True)
            source.rename(paths.STATE_DIR)
            return True
        except OSError:
            try:
                shutil.copytree(source, paths.STATE_DIR)
                shutil.rmtree(source, ignore_errors=True)
                return True
            except OSError:
                continue
    return False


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
    if not userspacehid_ok() or not xpad_preload_ok():
        log("aplicando configuracion del sistema (UserspaceHID / xpad)")
        apply_userspacehid()
    if not userspacehid_ok():
        log("no se pudo aplicar UserspaceHID=false")
        return 4
    if not xpad_preload_ok():
        log("aviso: no se pudo precargar xpad (los mandos Xbox pueden "
            "reenumerarse como PlayStation en el primer enchufe)")

    migrate_previous_state()
    for directory in (paths.BIN_DIR, paths.UNIT_DIR, paths.APPS_DIR,
                      paths.AUTOSTART_DIR, paths.STATE_DIR, paths.CONFIG_DIR):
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
    # El autoarranque es por usuario (preferencia de la sesion); si el RPM
    # trae una copia en /etc/xdg/autostart, esta la sustituye por nombre.
    paths.AUTOSTART_FILE.write_text(autostart_content(), encoding="utf-8")
    migrate_legacy_config()
    migrate_previous_app()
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
    try:
        paths.AUTOSTART_FILE.unlink()
    except OSError:
        pass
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
