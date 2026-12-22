"""Emparejamiento que persiste en clones de DualShock 4."""

from __future__ import annotations

import subprocess
import tempfile
import time

from . import bluetooth, hid, inputdev, wiimote
from .log import log


def scan_until_seen(mac: str, seconds: int = 12) -> bool:
    """Tras `remove`, BlueZ borra el dispositivo: hay que redescubrirlo."""
    bluetooth.run(["bluetoothctl", "--timeout", str(seconds), "scan", "on"],
                  timeout=seconds + 5)
    return any(device.mac == mac.upper()
               for device in bluetooth.list_devices())


def commit_pairing(mac: str) -> bool:
    """Empareja y mantiene el HID abierto para que el clon guarde la clave.

    `pair` se lanza en segundo plano porque hay que abrir la sesion HID en
    cuanto aparece "Pairing successful", antes de que BlueZ suelte el enlace
    (~2 s). Si se espera a que `pair` termine, el clon lo da por abandonado.
    """
    mac = mac.upper()
    bluetooth.run(["bluetoothctl", "remove", mac])
    time.sleep(1)
    if not scan_until_seen(mac, 15):
        log(f"no se pudo redescubrir {mac} tras borrar el emparejamiento")
        return False
    bluetooth.run(["bluetoothctl", "pairable", "on"])

    reports = 0
    paired = False
    with tempfile.NamedTemporaryFile(mode="w+", suffix=".log",
                                     prefix="psxconnect-pair-") as tmp:
        proc = subprocess.Popen(
            ["bluetoothctl", "--agent", "NoInputNoOutput", "--timeout", "30",
             "pair", mac],
            stdout=tmp, stderr=subprocess.STDOUT, text=True)
        try:
            for _ in range(150):
                tmp.flush()
                with open(tmp.name, encoding="utf-8", errors="replace") as read:
                    content = read.read()
                if "Pairing successful" in content:
                    paired = True
                    break
                if "Failed to pair" in content:
                    break
                time.sleep(0.2)
            if paired:
                reports = hid.pairing_session(mac)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

    bluetooth.run(["bluetoothctl", "trust", mac])
    bluetooth.run(["bluetoothctl", "pairable", "off"])
    if not paired:
        log(f"el emparejamiento con {mac} fallo")
        return False
    log(f"sesion HID tras emparejar: {reports} informes")
    # Basta con que el clon haya recibido la sesion HID: asi guarda la clave.
    return reports > 0


def attempt_wiimotes(seconds: int = 12) -> bool:
    """Busca Wiimotes en modo descubrible, los empareja/conecta.

    El escaneo es solo BR/EDR (no usan Bluetooth LE). `wiimote.connect`
    empareja con autopair si hace falta (boton SYNC) y luego conecta.
    """
    for device in bluetooth.scan_wiimotes(seconds):
        log(f"Wiimote en modo descubrible ({device.mac})")
        if wiimote.connect(device.mac):
            log(f"Wiimote conectado ({device.mac})")
            return True
    return False


def attempt_once(allow_scan: bool = True) -> bool:
    """Un intento completo: usar la clave guardada o crear una que persista."""
    # Mando enchufado por USB: ya funciona por cable. No forzar el enlace
    # Bluetooth mientras tanto (evita intentos y errores del manager).
    for mac in bluetooth.paired_controller_macs():
        if (inputdev.ps4_input_present(mac)
                and not inputdev.ps4_input_present(mac,
                                                   bluetooth_only=True)):
            return True

    # 1) Ya hay un mando operativo con su dispositivo de entrada.
    #    Solo cuenta el enlace Bluetooth: uno por USB no debe impedir que
    #    se intente el puente del mando inalambrico.
    for mac in bluetooth.paired_controller_macs():
        if inputdev.ps4_input_present(mac, bluetooth_only=True):
            return True
    connected = bluetooth.connected_controller_mac()
    if connected and inputdev.ps4_input_present(connected, bluetooth_only=True):
        return True

    # 2) Reutilizar un emparejamiento guardado (mando esperando al PC).
    for mac in bluetooth.paired_controller_macs():
        log(f"probando conexion con {mac}")
        if bluetooth.try_connect(mac):
            log(f"conectado con {mac}")
            return True

    # 3) Mando anunciandose (modo emparejamiento). Si ya tenia clave pero no
    #    conecta, el clon no la guardo: hay que re-emparejar con HID.
    #    Los Wiimotes van primero: se emparejan con autopair (SYNC) y se
    #    conectan sin el flujo HID de los clones PS4.
    if not allow_scan:
        return False
    devices = bluetooth.scan_devices()
    for device in devices:
        if not bluetooth.is_wiimote_device(device.name, device.modalias):
            continue
        log(f"Wiimote en modo descubrible ({device.mac})")
        if wiimote.connect(device.mac):
            log(f"Wiimote conectado ({device.mac})")
            return True
    for device in devices:
        if not bluetooth.is_ps4_device(device.name, device.modalias):
            continue
        mac = device.mac
        if bluetooth.is_paired(mac):
            log(f"{mac} se anuncia pero no conecta; re-emparejando")
        else:
            log(f"mando nuevo en modo emparejamiento ({mac})")
        if commit_pairing(mac):
            log(f"emparejamiento guardado en el mando ({mac})")
            return True
    return False
