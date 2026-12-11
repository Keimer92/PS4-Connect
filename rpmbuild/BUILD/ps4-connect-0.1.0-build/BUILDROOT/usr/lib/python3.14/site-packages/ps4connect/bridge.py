"""Sesion HID -> gamepad virtual y bucle del servicio."""

from __future__ import annotations

import os
import select
import signal
import time

from . import bluetooth, config, gamepad, hid, inputdev, paths
from .pairing import attempt_once

_running = True


def log(message: str) -> None:
    print(f"{time.strftime('%F %T')} {message}", flush=True)


def _stop(_signum, _frame) -> None:
    global _running
    _running = False


def reset_running() -> None:
    global _running
    _running = True


def stopping() -> bool:
    return not _running


def _config_mtime() -> int:
    try:
        return paths.CONFIG_FILE.stat().st_mtime_ns
    except OSError:
        return 0


def bridge_session(mac: str, max_seconds: int = 0,
                   stop_after: int = 0) -> int:
    """Mantiene una sesion HID. Devuelve el numero de informes recibidos.

    `max_seconds` 0 = sin limite (servicio). `stop_after` > 0 termina en
    cuanto llegan esos informes (pruebas).
    """
    ctl, intr = hid.open_hid_channels(mac)
    ui = gamepad.make_uinput()
    if ui is None:
        log("no se pudo crear el gamepad virtual")
        intr.close()
        ctl.close()
        return 0
    try:
        ctl.setblocking(False)
        hid.send_activation(ctl)  # arranca el flujo de informes en el clon
        led = config.load().rgb()
        led_mtime = _config_mtime()
        if led:
            try:
                hid.send_led(ctl, led)
                log("LED configurado: #%02X%02X%02X" % led)
            except OSError as exc:
                log(f"no se pudo enviar el LED: {exc}")
        intr.settimeout(1.0)
        reports = 0
        last_check = time.monotonic()
        last_led_check = time.monotonic()
        last_report = time.monotonic()
        deadline = (time.monotonic() + max_seconds) if max_seconds else None
        while _running and (deadline is None or time.monotonic() < deadline):
            now = time.monotonic()
            if now - last_check > 3:
                last_check = now
                if not bluetooth.is_connected(mac):
                    log("mando desconectado")
                    break
            if now - last_led_check > 2:
                last_led_check = now
                mtime = _config_mtime()
                if mtime != led_mtime:
                    led_mtime = mtime
                    new_led = config.load().rgb()
                    if new_led != led:
                        led = new_led
                        try:
                            if led:
                                hid.send_led(ctl, led)
                                log("LED actualizado: #%02X%02X%02X" % led)
                        except OSError as exc:
                            log(f"no se pudo actualizar el LED: {exc}")
            # Algunos clones cortan el flujo tras un informe de salida.
            if now - last_report > 3:
                hid.send_activation(ctl)
                last_report = now
            try:
                ready, _, _ = select.select([intr, ctl], [], [], 1.0)
            except OSError as exc:
                log(f"select fallo: {exc}")
                break
            if ctl in ready:
                try:
                    ctl.recv(256)
                except OSError:
                    pass
            if intr not in ready:
                continue
            try:
                raw = intr.recv(256)
            except TimeoutError:
                continue
            except OSError as exc:
                log(f"error leyendo: {exc}")
                break
            if not raw:
                log("canal de interrupcion cerrado por el mando")
                break
            report = hid.parse_report(raw)
            if report is not None:
                gamepad.emit(ui, report)
                reports += 1
                last_report = time.monotonic()
                if stop_after and reports >= stop_after:
                    log(f"prueba correcta: {reports} informes")
                    break
        return reports
    finally:
        for sock in (intr, ctl):
            try:
                sock.close()
            except OSError:
                pass
        ui.close()


def run(mac: str = "", once: bool = False, test_seconds: int = 0) -> int:
    """Bucle de puente (servicio o prueba). Devuelve el codigo de salida."""
    reset_running()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    if not paths.UINPUT.exists() or not os.access(paths.UINPUT, os.W_OK):
        log(f"sin permiso de escritura en {paths.UINPUT}")
        return 1

    deadline = time.monotonic() + test_seconds if test_seconds else 0
    last_connect_attempt = 0.0
    total_reports = 0
    while _running:
        if deadline and time.monotonic() > deadline:
            if total_reports:
                log(f"prueba completada: {total_reports} informes")
                return 0
            log("tiempo de prueba agotado sin informes")
            return 1
        device = bluetooth.find_controller(mac)
        if device is None:
            time.sleep(2)
            continue
        if not bluetooth.is_connected(device.mac):
            now = time.monotonic()
            if now - last_connect_attempt > 30:
                last_connect_attempt = now
                bluetooth.run(["bluetoothctl", "connect", device.mac],
                              timeout=12)
            time.sleep(0.2)
            continue
        log(f"conectado con {device.mac}"
            + (f" ({device.name})" if device.name else "")
            + "; iniciando puente HID")
        stop_after = 40 if (test_seconds or once) else 0
        reports = bridge_session(device.mac, test_seconds,
                                 stop_after=stop_after)
        total_reports += reports
        log(f"sesion terminada ({reports} informes)")
        if once:
            return 0 if reports > 0 else 1
        if test_seconds:
            return 0 if total_reports > 0 else 1
        time.sleep(1)
    return 0


def run_daemon(mac: str = "", scan_interval: int = 300) -> int:
    """Bucle del servicio: conecta/empareja y mantiene el puente HID."""
    reset_running()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log(f"servicio iniciado (pid {os.getpid()})")
    last_scan = 0.0
    while _running:
        if inputdev.ps4_input_present(mac):
            time.sleep(1)
            continue
        device = bluetooth.find_controller(mac)
        now = time.monotonic()
        if device is None or not bluetooth.is_connected(device.mac):
            allow_scan = now - last_scan >= scan_interval
            if allow_scan:
                last_scan = now
            if attempt_once(allow_scan=allow_scan):
                continue
            time.sleep(3)
            continue
        log(f"conectado con {device.mac}; iniciando puente HID")
        reports = bridge_session(device.mac)
        log(f"sesion terminada ({reports} informes)")
        time.sleep(1)
    log("servicio detenido")
    return 0
