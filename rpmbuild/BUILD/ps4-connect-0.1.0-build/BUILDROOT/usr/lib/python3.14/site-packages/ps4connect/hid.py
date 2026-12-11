"""Canales L2CAP/HIDP, parseo de informes y paquete de LED."""

from __future__ import annotations

import socket
import struct
import time
import zlib
from dataclasses import dataclass

SOL_BLUETOOTH = 274
BT_SECURITY = 4
BT_SECURITY_MEDIUM = 2
PSM_CTRL = 0x11
PSM_INTR = 0x13

SET_PROTOCOL_REPORT = bytes([0x71])
ACTIVATION = bytes([0x50, 0x05, 0xFF, 0x00, 0x00, 0x00, 0x00, 0x00,
                    0x00, 0x00, 0x00])

# CRC32 del informe de salida DS4 por Bluetooth.
OUTPUT_CRC_SEED = 0xA2
LED_REPORT_SIZE = 78

# Cruceta: valor 0-7 con la direccion, 8 = suelta.
DPAD = {0: (0, -1), 1: (1, -1), 2: (1, 0), 3: (1, 1),
        4: (0, 1), 5: (-1, 1), 6: (-1, 0), 7: (-1, -1), 8: (0, 0)}


@dataclass(frozen=True)
class Report:
    """Informe normalizado (completo 0x11 o minimo 0x01)."""

    left_x: int
    left_y: int
    right_x: int
    right_y: int
    left_trigger: int
    right_trigger: int
    buttons0: int
    buttons1: int
    buttons2: int

    @property
    def dpad(self) -> tuple[int, int]:
        return DPAD.get(self.buttons0 & 0x0F, (0, 0))


def parse_report(raw: bytes) -> Report | None:
    """Normaliza un informe HID del mando, o None si no es de entrada."""
    if len(raw) >= 13 and raw[0] == 0xA1 and raw[1] == 0x11:
        return Report(raw[4], raw[5], raw[6], raw[7], raw[11], raw[12],
                      raw[8], raw[9], raw[10])
    # Informe minimo 0x01 de algunos clones: common empieza en raw[2].
    if len(raw) >= 11 and raw[0] == 0xA1 and raw[1] == 0x01:
        return Report(raw[2], raw[3], raw[4], raw[5], raw[9], raw[10],
                      raw[6], raw[7], raw[8])
    return None


def build_led_report(rgb: tuple[int, int, int]) -> bytes:
    """Informe de salida 0x11 (formato real DualShock 4 por Bluetooth).

    Estructura (drivers/hid/hid-playstation.c):
        [0]  0x11  id de informe
        [1]  0xC4  hw_control: HID | CRC32 | intervalo de sondeo 4 ms
        [2]  0x00  audio_control
        [3]  0x03  valid_flag0: motor + LED
        [4]  0x00  valid_flag1
        [5]  0x00
        [6]  0x00  motor derecho
        [7]  0x00  motor izquierdo
        [8]  0xRR  rojo
        [9]  0xGG  verde
        [10] 0xBB  azul
        [11] 0x00  parpadeo encendido
        [12] 0x00  parpadeo apagado
        [74..77] CRC32 (semilla 0xA2) en little endian
    """
    report = bytearray(LED_REPORT_SIZE)
    report[0] = 0x11
    report[1] = 0xC4
    report[3] = 0x03
    report[8], report[9], report[10] = rgb
    crc = zlib.crc32(bytes([OUTPUT_CRC_SEED]))
    crc = zlib.crc32(report[:LED_REPORT_SIZE - 4], crc) & 0xFFFFFFFF
    report[LED_REPORT_SIZE - 4:] = crc.to_bytes(4, "little")
    return bytes(report)


def l2connect(mac: str, psm: int, timeout: float = 2.5) -> socket.socket:
    sock = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET,
                         socket.BTPROTO_L2CAP)
    sock.setsockopt(SOL_BLUETOOTH, BT_SECURITY,
                    struct.pack("BB", BT_SECURITY_MEDIUM, 0))
    sock.settimeout(timeout)
    try:
        sock.connect((mac, psm))
    except OSError:
        sock.close()
        raise
    return sock


def open_hid_channels(mac: str, attempts: int = 5) -> tuple[socket.socket,
                                                          socket.socket]:
    """Abre PSM 17 (control) y PSM 19 (interrupcion) con el enlace cifrado."""
    ctl = l2connect(mac, PSM_CTRL)
    ctl.send(SET_PROTOCOL_REPORT)
    try:
        ctl.settimeout(1.0)
        ctl.recv(16)
    except socket.timeout:
        pass
    intr = None
    try:
        for _ in range(attempts):
            try:
                intr = l2connect(mac, PSM_INTR, 1.5)
                break
            except OSError:
                time.sleep(0.3)
        if intr is None:
            raise OSError("no se pudo abrir el canal de interrupcion (PSM 19)")
        return ctl, intr
    except BaseException:
        ctl.close()
        raise


def send_activation(ctl: socket.socket) -> None:
    try:
        ctl.send(ACTIVATION)
    except OSError:
        pass


def send_led(ctl: socket.socket, rgb: tuple[int, int, int]) -> None:
    ctl.send(bytes([0x52]) + build_led_report(rgb))


def pairing_session(mac: str, seconds: float = 5.0,
                    min_reports: int = 3) -> int:
    """Sesion HID tras emparejar, para que el clon guarde la clave.

    Devuelve el numero de informes recibidos.
    """
    socks: list[socket.socket] = []
    reports = 0
    try:
        for psm in (PSM_CTRL, PSM_INTR):
            sock = l2connect(mac, psm, timeout=15)
            socks.append(sock)
        intr = socks[1]
        intr.settimeout(1.0)
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                if intr.recv(128):
                    reports += 1
                    if reports >= min_reports:
                        break
            except socket.timeout:
                continue
    except OSError:
        pass
    finally:
        for sock in socks:
            try:
                sock.close()
            except OSError:
                pass
    return reports
