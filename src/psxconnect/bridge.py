"""Sesion HID -> gamepad virtual y bucle del servicio."""

from __future__ import annotations

import os
import select
import signal
import threading
import time

from . import (bluetooth, config, gamepad, hid, inputdev, pads, paths,
               singleton)
from .pairing import attempt_once, attempt_wiimotes

_running = True


def log(message: str) -> None:
    print(f"{time.strftime('%F %T')} {message}", flush=True)


def _stop(_signum, _frame) -> None:
    global _running
    _running = False


def reset_running() -> None:
    global _running
    _running = True


def _keep_going(stop_event: threading.Event | None = None) -> bool:
    return _running and not (stop_event and stop_event.is_set())


def _config_mtime() -> int:
    try:
        return paths.CONFIG_FILE.stat().st_mtime_ns
    except OSError:
        return 0


def _pad_path(ui) -> str:
    # ui.devnode apunta a /dev/uinput; el evento creado esta en ui.device.path.
    device = getattr(ui, "device", None)
    path = getattr(device, "path", "") if device is not None else ""
    if not path:
        candidate = getattr(ui, "devnode", "") or ""
        if candidate.startswith("/dev/input/event"):
            path = candidate
    return path


def _parse_rgb(text: str) -> tuple[int, int, int] | None:
    value = text.strip().lstrip("#")
    if len(value) != 6:
        return None
    try:
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return None


def bridge_session(mac: str, max_seconds: int = 0, stop_after: int = 0,
                   stop_event: threading.Event | None = None) -> int:
    """Mantiene una sesion HID. Devuelve el numero de informes recibidos.

    `max_seconds` 0 = sin limite (servicio). `stop_after` > 0 termina en
    cuanto llegan esos informes (pruebas). `stop_event` permite parar el
    hilo del mando concreto desde el servicio.
    """
    ctl, intr = hid.open_hid_channels(mac)
    ui = gamepad.make_uinput()
    if ui is None:
        log("no se pudo crear el gamepad virtual")
        intr.close()
        ctl.close()
        return 0
    event_path = _pad_path(ui)
    if event_path:
        pads.register(mac, event_path)
    try:
        ctl.setblocking(False)
        hid.send_activation(ctl)  # arranca el flujo de informes en el clon
        led = config.load().rgb()
        led_mtime = _config_mtime()
        led_sent = False
        preview_active = False
        preview_backup: tuple[int, int, int] | None = None
        intr.settimeout(1.0)
        reports = 0
        last_battery: tuple[int, str] | None = None
        last_check = time.monotonic()
        last_led_check = time.monotonic()
        last_report = time.monotonic()
        next_command = 0.0
        rumble_until = 0.0
        deadline = (time.monotonic() + max_seconds) if max_seconds else None
        while _keep_going(stop_event) and (
                deadline is None or time.monotonic() < deadline):
            now = time.monotonic()
            if now - last_check > 3:
                last_check = now
                if not bluetooth.is_connected(mac):
                    log(f"{mac}: mando desconectado")
                    break
            if now - last_led_check > 0.5:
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
            # Ordenes de la GUI: rumble y vista previa del LED.
            if now >= next_command:
                next_command = now + 0.1
                command = pads.take_command(mac)
                if command:
                    parts = command.split()
                    if len(parts) >= 2 and parts[0] == "led":
                        action = parts[1].lower()
                        if action == "restore":
                            if preview_active:
                                preview_active = False
                                led = preview_backup
                                try:
                                    if led:
                                        hid.send_led(ctl, led)
                                except OSError as exc:
                                    log(f"no se pudo restaurar el LED: {exc}")
                        elif action in ("preview", "commit") and len(parts) >= 3:
                            rgb = _parse_rgb(parts[2])
                            if rgb is None:
                                log(f"orden de LED no valida: {command}")
                            else:
                                if action == "preview":
                                    if not preview_active:
                                        preview_backup = led
                                        preview_active = True
                                else:
                                    preview_active = False
                                led = rgb
                                try:
                                    hid.send_led(ctl, rgb)
                                except OSError as exc:
                                    log(f"no se pudo aplicar el LED: {exc}")
                    elif len(parts) >= 4 and parts[0] == "rumble":
                        try:
                            left, right, millis = (int(parts[1]),
                                                   int(parts[2]),
                                                   int(parts[3]))
                            hid.send_rumble(ctl, left, right, rgb=led)
                            rumble_until = now + millis / 1000.0
                            log(f"motores {left}/{right} durante {millis} ms")
                        except (ValueError, OSError) as exc:
                            log(f"orden de motores no valida: {exc}")
            if rumble_until and now >= rumble_until:
                try:
                    hid.send_rumble(ctl, 0, 0, rgb=led)
                except OSError:
                    pass
                rumble_until = 0.0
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
            if report is None:
                continue
            if report.battery >= 0:
                battery = (report.battery, report.charging)
                if battery != last_battery:
                    last_battery = battery
                    pads.set_battery(mac, report.battery, report.charging)
            gamepad.emit(ui, report)
            reports += 1
            last_report = time.monotonic()
            # El color se reaplica tras el primer informe: algunos clones
            # lo reinician a blanco al abrir la sesion HID.
            if led and not led_sent:
                try:
                    hid.send_led(ctl, led)
                    led_sent = True
                    log("LED reaplicado: #%02X%02X%02X" % led)
                except OSError as exc:
                    log(f"no se pudo reaplicar el LED: {exc}")
            if stop_after and reports >= stop_after:
                log(f"prueba correcta: {reports} informes")
                break
        return reports
    finally:
        if event_path:
            pads.unregister(mac)
        for sock in (intr, ctl):
            try:
                sock.close()
            except OSError:
                pass
        ui.close()


def run(mac: str = "", once: bool = False, test_seconds: int = 0) -> int:
    """Bucle de puente (servicio o prueba). Devuelve el codigo de salida.

    Solo puede haber un proceso usando los canales HID: si el servicio (o
    otro daemon manual) ya esta activo, esta instancia se cancela.
    """
    lock = singleton.acquire(singleton.BRIDGE)
    if lock is None:
        pid = singleton.owner_pid(singleton.BRIDGE)
        log("ya hay otro puente en ejecucion"
            + (f" (pid {pid})" if pid else "")
            + "; se cancela esta instancia")
        return 3
    try:
        return _run_loop(mac, once, test_seconds)
    finally:
        lock.release()


def _run_loop(mac: str = "", once: bool = False,
              test_seconds: int = 0) -> int:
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
        try:
            reports = bridge_session(device.mac, test_seconds,
                                     stop_after=stop_after)
        except OSError as exc:
            log(f"no se pudo abrir el puente HID: {exc}")
            reports = 0
        total_reports += reports
        log(f"sesion terminada ({reports} informes)")
        if once:
            return 0 if reports > 0 else 1
        if test_seconds:
            return 0 if total_reports > 0 else 1
        time.sleep(1)
    return 0


class _ControllerWorker(threading.Thread):
    """Mantiene el puente HID de un mando concreto."""

    def __init__(self, mac: str):
        super().__init__(daemon=True, name=f"pad-{mac}")
        self.mac = mac
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        while (_keep_going(self._stop)
               and bluetooth.is_connected(self.mac)):
            try:
                reports = bridge_session(self.mac, stop_event=self._stop)
            except OSError as exc:
                # Lo habitual: otro proceso (o BlueZ) tiene los canales HID.
                log(f"{self.mac}: no se pudo abrir el puente HID: {exc}")
                if self._stop.wait(2.0):
                    break
                continue
            except Exception as exc:  # el hilo no debe morir en silencio
                log(f"{self.mac}: error inesperado del puente: {exc}")
                if self._stop.wait(2.0):
                    break
                continue
            log(f"{self.mac}: sesion terminada ({reports} informes)")
            if self._stop.is_set():
                break
            time.sleep(0.5)
        pads.unregister(self.mac)


def run_daemon(mac: str = "", scan_interval: int = 300) -> int:
    """Bucle del servicio: un puente por mando conectado."""
    lock = singleton.acquire(singleton.BRIDGE)
    if lock is None:
        pid = singleton.owner_pid(singleton.BRIDGE)
        log("ya hay otro puente en ejecucion"
            + (f" (pid {pid})" if pid else "")
            + "; el servicio no arranca una segunda copia")
        return 3
    try:
        return _daemon_loop(mac, scan_interval)
    finally:
        lock.release()


def _daemon_loop(mac: str = "", scan_interval: int = 300) -> int:
    reset_running()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log(f"servicio iniciado (pid {os.getpid()})")
    if bluetooth.start_monitor():
        log("monitor de BlueZ activo (eventos D-Bus)")
    else:
        log("monitor D-Bus no disponible; usando sondeo de bluetoothctl")
    wanted = mac.upper()
    workers: dict[str, _ControllerWorker] = {}
    last_scan = 0.0
    last_connect: dict[str, float] = {}

    while _running:
        connected = [d.mac for d in bluetooth.connected_controllers()
                     if bluetooth.is_connected(d.mac)
                     and (not wanted or d.mac == wanted)]
        pad_map = pads.list_pads()
        for controller in connected:
            if controller in workers:
                continue
            # Si el kernel ya creo su propia entrada Bluetooth, no hace
            # falta puente. Se ignora el USB: un mando por cable no debe
            # ocultar el enlace inalambrico que hay que puentear.
            if (controller not in pad_map
                    and inputdev.ps4_input_present(controller,
                                                   bluetooth_only=True)):
                continue
            workers[controller] = _ControllerWorker(controller)
            workers[controller].start()
            log(f"puente iniciado para {controller}")

        for controller in [m for m, w in workers.items() if not w.is_alive()]:
            workers.pop(controller, None)

        if not connected:
            now = time.monotonic()
            allow_scan = now - last_scan >= scan_interval
            if allow_scan:
                last_scan = now
            attempt_once(allow_scan=allow_scan)
        else:
            # Intentar conectar otros mandos emparejados que esten apagados.
            for controller in bluetooth.paired_controller_macs():
                if wanted and controller != wanted:
                    continue
                if controller in workers or bluetooth.is_connected(controller):
                    continue
                now = time.monotonic()
                if now - last_connect.get(controller, 0.0) < 30:
                    continue
                last_connect[controller] = now
                threading.Thread(target=bluetooth.try_connect,
                                 args=(controller,), daemon=True).start()
            # Los mandos Wii no pasan por el puente (los lleva hid-wiimote),
            # pero se siguen buscando aunque ya haya un mando PS4 conectado.
            now = time.monotonic()
            if now - last_scan >= scan_interval:
                last_scan = now
                threading.Thread(target=attempt_wiimotes,
                                 daemon=True).start()
        time.sleep(2)

    for worker in workers.values():
        worker.stop()
    for worker in workers.values():
        worker.join(timeout=3)
    bluetooth.stop_monitor()
    log("servicio detenido")
    return 0
