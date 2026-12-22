"""Estado e informe de diagnostico."""

from __future__ import annotations

import platform
import re
import subprocess
from pathlib import Path

from . import bluetooth, paths, wiimote, xbox
from .config import load as load_config
from .inputdev import working_controller_mac, working_wiimote_mac
from .service import (bridge_command, is_active, is_enabled,
                      userspacehid_ok)


def _run(args: list[str], timeout: float = 20) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout).stdout
    except (subprocess.SubprocessError, OSError):
        return ""


def _os_release() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return platform.platform()


def _info_lines(mac: str) -> str:
    lines = bluetooth.info(mac).splitlines()
    keep = re.compile(r"Name|Alias|Paired|Trusted|Connected|Battery|Icon")
    return "\n".join(line for line in lines if keep.search(line))


def _log_tail(path: Path, count: int) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8",
                                       errors="replace").splitlines()[-count:])
    except OSError:
        return ""


def _adapter_name() -> str:
    for line in _run(["bluetoothctl", "show"]).splitlines():
        line = line.strip()
        if line.startswith("Controller "):
            return line[len("Controller "):].strip()
    return ""


def _bluetooth_version() -> str:
    version = _run(["bluetoothctl", "--version"]).strip()
    if ":" in version:
        version = version.split(":", 1)[1].strip()
    return version


def status_items() -> list[tuple[str, str, bool | None]]:
    """Filas (etiqueta, valor, correcto) para la interfaz grafica."""
    active = is_active()
    enabled = is_enabled()
    mac = working_controller_mac(bluetooth_only=True)
    paired = bluetooth.paired_controller_macs()
    if mac:
        controller = mac
    elif paired:
        controller = f"{paired[0]} (no operativo)"
    else:
        controller = "Ninguno"
    wii_rows = wiimote.status_items()
    return [
        ("Servicio", "Activo" if active else "Inactivo", active),
        ("Arranque automatico",
         "Activado" if enabled else "No instalado", enabled),
        ("Mando Bluetooth", controller, bool(mac)),
        ("UserspaceHID",
         "Correcto" if userspacehid_ok() else "No configurado",
         userspacehid_ok()),
        ("uinput", "Accesible" if paths.UINPUT.exists() else "No disponible",
         paths.UINPUT.exists()),
        ("Color LED", load_config().led, None),
        ("Soporte Xbox",
         "xpad cargado" if xbox.xpad_loaded() else "xpad no cargado",
         xbox.xpad_loaded()),
        *wii_rows,
    ]


def _xbox_data_state() -> tuple[str, bool | None]:
    """Resumen de si los mandos Xbox detectados envian datos."""
    devices = xbox.event_devices()
    if not devices:
        return "Sin mandos", None
    silent = xbox.silent_pads(devices)
    if silent:
        return "Sin datos: reconecta el cable", False
    return "Recibiendo datos", True


def diagnose_items() -> list[tuple[str, str, bool | None]]:
    """Resumen estructurado del diagnostico."""
    macs = bluetooth.paired_controller_macs()
    mac = macs[0] if macs else ""
    bt_state = _run(["systemctl", "is-active", "bluetooth"]).strip() or "desconocido"
    version = _bluetooth_version()
    uinput_ok = paths.UINPUT.exists() and _can_write(paths.UINPUT)
    active = is_active()
    return [
        ("Equipo", f"{platform.system()} {platform.release()} "
                   f"({platform.machine()})", None),
        ("Distribucion", _os_release(), None),
        ("Bluetooth", f"{bt_state} · {version}".strip(" ·"), bt_state == "active"),
        ("Adaptador", _adapter_name() or "No detectado", bool(_adapter_name())),
        ("Mando emparejado", mac or "Ninguno", bool(mac)),
        ("Servicio", "Activo" if active else "Inactivo", active),
        ("UserspaceHID",
         "Correcto" if userspacehid_ok() else "NO configurado",
         userspacehid_ok()),
        ("uinput", "Accesible" if uinput_ok else "Sin permiso", uinput_ok),
        ("Soporte Xbox",
         "xpad cargado" if xbox.xpad_loaded() else "xpad no cargado",
         xbox.xpad_loaded()),
        ("Precarga xpad",
         "Configurada" if xbox.preload_configured() else "No configurada",
         xbox.preload_configured()),
        ("Datos de mandos Xbox", *_xbox_data_state()),
        ("Soporte Wii",
         "hid_wiimote cargado" if wiimote.driver_loaded()
         else ("disponible (se carga al conectar)"
               if wiimote.driver_available() else "no disponible"),
         wiimote.driver_loaded() or wiimote.driver_available()),
        ("Mandos Wii",
         ", ".join(d.name for d in wiimote.detect()) or "Ninguno",
         bool(wiimote.detect())),
        ("Registro", str(paths.LOG_FILE), None),
    ]


def status_text() -> str:
    active = "active" if is_active() else "inactivo"
    enabled = "enabled" if is_enabled() else "no instalado"
    led = load_config().led
    out = [
        "ESTADO DEL FIX",
        "==============",
        f"Servicio: {active}",
        f"Arranque automatico: {enabled}",
        f"Puente: {bridge_command()}",
        f"UserspaceHID: {'false (correcto)' if userspacehid_ok() else 'no configurado (necesario)'}",
        f"Color LED: {led}",
        f"Soporte Xbox: {'xpad cargado' if xbox.xpad_loaded() else 'xpad no cargado'}"
        f" · precarga {'configurada' if xbox.preload_configured() else 'no configurada'}",
        f"Soporte Wii: {wiimote.summary()}",
        f"Config:    {paths.CONFIG_FILE}",
        "",
    ]
    mac = working_controller_mac(bluetooth_only=True)
    wii_mac = working_wiimote_mac()
    if wii_mac:
        out.append(f"MANDO WII OPERATIVO POR BLUETOOTH AHORA: {wii_mac}")
    if mac:
        out.append(f"MANDO OPERATIVO POR BLUETOOTH AHORA: {mac}")
        out.append(_info_lines(mac))
    else:
        out.append("Mando PS4 operativo por Bluetooth ahora: no")
        paired = bluetooth.paired_controller_macs()
        if paired:
            out.append(f"Ultimo mando emparejado: {paired[0]}")
    out += ["", "ULTIMAS LINEAS DEL REGISTRO",
            "===========================", _log_tail(paths.LOG_FILE, 25)]
    if is_active():
        out.append(_run(["journalctl", "--user", "-u", paths.SERVICE,
                         "-n", "10", "--no-pager"]))
    return "\n".join(out) + "\n"


def diagnose_report() -> str:
    macs = bluetooth.paired_controller_macs()
    mac = macs[0] if macs else ""
    uinput_ok = paths.UINPUT.exists() and _can_write(paths.UINPUT)
    bt_state = _run(["systemctl", "is-active", "bluetooth"]).strip() or "desconocido"
    version = _run(["bluetoothctl", "--version"]).strip()
    out = [
        "DIAGNOSTICO DEL MANDO PS4",
        "=========================",
        "",
        f"Equipo: {platform.system()} {platform.release()} {platform.machine()}",
        f"Distribucion: {_os_release()}",
        f"Bluetooth: {bt_state} ({version})",
        "",
        "ADAPTADOR",
        "---------",
        "\n".join(_run(["bluetoothctl", "show"]).splitlines()[:12]),
        "",
        "DISPOSITIVOS CONOCIDOS",
        "----------------------",
        _run(["bluetoothctl", "devices"]).rstrip(),
        "",
    ]
    xbox_devices = xbox.detect()
    out += [
        "SOPORTE XBOX (originales y clones)",
        "---------------------------------",
        f"xpad: {'cargado' if xbox.xpad_loaded() else 'NO cargado'}",
        f"Precarga al arrancar: "
        f"{'configurada' if xbox.preload_configured() else 'NO configurada'}",
    ]
    if xbox_devices:
        out += [f"  - {d.label}" for d in xbox_devices]
    else:
        out.append("  (ningun mando Xbox detectado)")
    silent = xbox.silent_pads(xbox.event_devices())
    if silent:
        out += ["", "  AVISO: detectados pero sin datos:"] + [
            f"  - {d.label}" for d in silent]
        out.append("    Desenchufa y vuelve a enchufar el cable USB una vez.")
    out.append("")
    wii_devices = wiimote.detect()
    if wiimote.driver_loaded():
        wii_driver = "cargado"
    elif wiimote.driver_available():
        wii_driver = "disponible (se carga al conectar)"
    else:
        wii_driver = "NO disponible"
    out += [
        "SOPORTE WII (Wiimote / Wii U Pro)",
        "---------------------------------",
        f"hid-wiimote: {wii_driver}",
        "Conexion: pulsar el boton rojo SYNC; BlueZ empareja con autopair.",
    ]
    if wii_devices:
        out += [f"  - {d.label} ({d.uniq or 'sin MAC'})" for d in wii_devices]
    else:
        out.append("  (ningun mando Wii detectado)")
    out.append("")
    if mac:
        out += [f"MANDO DETECTADO: {mac}", "----------------------",
                bluetooth.info(mac).rstrip(), ""]
    else:
        out += ["No hay ningun mando PS4 emparejado con este PC.", ""]
    events = _run(["journalctl", "--no-pager", "-n", "4000"], timeout=30)
    pattern = re.compile(
        r"bluedevilwizard|DB:12|Wireless Controller|HIDP|security block|"
        r"Authentication Failure|input.*connect|Nintendo RVL|Wiimote", re.I)
    out += ["EVENTOS RECIENTES DE BLUETOOTH", "------------------------------",
            "\n".join([line for line in events.splitlines()
                       if pattern.search(line)][-25:]) or "(sin eventos)",
            ""]
    out += [
        "ESTADO DEL FIX",
        "--------------",
        f"Servicio: {'active' if is_active() else 'inactivo'} / "
        f"{'enabled' if is_enabled() else 'no instalado'}",
        f"UserspaceHID: {'false (correcto)' if userspacehid_ok() else 'NO configurado'}",
        f"uinput: {'accesible' if uinput_ok else 'SIN permiso de escritura'}",
        f"Config:   {paths.CONFIG_FILE}",
        f"Registro: {paths.LOG_FILE}",
    ]
    if paths.LOG_FILE.exists():
        out += ["", "Ultimas lineas del registro:",
                _log_tail(paths.LOG_FILE, 15)]
    if is_active():
        out += ["", "Registro del puente (journal):",
                _run(["journalctl", "--user", "-u", paths.SERVICE,
                      "-n", "15", "--no-pager"])]
    out += [
        "",
        "CONCLUSION",
        "----------",
        "El firmware del clon abre el canal HID antes de que el enlace este",
        "cifrado; el kernel lo rechaza y el clon no reintenta. PSX Connect abre",
        "los canales desde el PC tras el cifrado y traduce los informes a un",
        "gamepad virtual. UserspaceHID=false evita que bluetoothd compita.",
    ]
    return "\n".join(out) + "\n"


def _can_write(path: Path) -> bool:
    import os
    return os.access(path, os.W_OK)
