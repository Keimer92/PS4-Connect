"""Interfaz de linea de comandos de PSX Connect."""

from __future__ import annotations

import argparse
import os
import sys

from . import (__version__, bluetooth, bridge, config, diagnostics, gui,
               pairing, paths, service)
from .inputdev import working_controller_mac, working_wiimote_mac

LED_PRESETS = {
    "1": ("Azul (clasico PS4)", "0000FF"),
    "2": ("Rojo", "FF0000"),
    "3": ("Verde", "00FF00"),
    "4": ("Blanco", "FFFFFF"),
    "5": ("Amarillo", "FFFF00"),
    "6": ("Cian", "00FFFF"),
    "7": ("Magenta", "FF00FF"),
    "8": ("Naranja", "FF6000"),
    "9": ("Morado", "8000FF"),
    "10": ("Apagada", "000000"),
    "11": ("Automatico (no cambiar)", "auto"),
}


def _stop_service() -> None:
    service.control("stop", paths.SERVICE)


def _start_service() -> None:
    service.control("start", paths.SERVICE)


def cmd_install(_args) -> int:
    rc = service.install()
    if rc == 0:
        print("Fix aplicado.")
        print("Enciende el mando (boton PS): aparecera como gamepad.")
        print("Tambien arrancara solo en futuras sesiones.")
        if sys.stdin.isatty() and _ask("Quieres elegir ahora el color del LED? [s/N] "):
            cmd_led(argparse.Namespace(value=""))
    elif rc == 2:
        print("Falta el paquete python3-evdev. Instalalo con:", file=sys.stderr)
        print("  sudo dnf install python3-evdev", file=sys.stderr)
    elif rc == 4:
        print("No se pudo aplicar UserspaceHID=false en /etc/bluetooth/input.conf.",
              file=sys.stderr)
        print("Es necesario para que el mando funcione. Ejecuta con permisos:",
              file=sys.stderr)
        print('  sudo sed -i "/^\\[General\\]/a UserspaceHID=false" '
              "/etc/bluetooth/input.conf", file=sys.stderr)
        print("  sudo systemctl restart bluetooth", file=sys.stderr)
    else:
        print(f"No se pudo instalar el servicio. Revisa:\n"
              f"  systemctl --user status {paths.SERVICE}", file=sys.stderr)
    return rc


def cmd_uninstall(_args) -> int:
    if not sys.stdin.isatty() or _ask("Se detendra y eliminara el servicio. "
                                     "Continuar? [S/n] ", default=True):
        service.uninstall()
        print("Fix desinstalado.")
    return 0


def cmd_status(_args) -> int:
    print(diagnostics.status_text(), end="")
    return 0


def cmd_diagnose(_args) -> int:
    print(diagnostics.diagnose_report(), end="")
    return 0


def cmd_xbox(_args) -> int:
    from . import xbox

    devices = xbox.detect()
    print("SOPORTE XBOX")
    print("============")
    print(f"xpad: {'cargado' if xbox.xpad_loaded() else 'no cargado'}")
    print("Precarga al arrancar: "
          f"{'configurada' if xbox.preload_configured() else 'no configurada'}")
    if devices:
        for device in devices:
            print(f"  - {device.label}")
    else:
        print("  (ningun mando Xbox detectado)")
    silent = xbox.silent_pads()
    if silent:
        print()
        print("AVISO: mando detectado pero sin datos.")
        for device in silent:
            print(f"  - {device.label}")
        print("Desenchufa y vuelve a enchufar el cable USB de ese mando una vez.")
        print("Los clones Xbox atascados no se recuperan por software: su")
        print("firmware solo se reinicia con un ciclo fisico del conector.")
    return 0


def cmd_wii(_args) -> int:
    from . import wiimote

    devices = wiimote.detect()
    print("SOPORTE WII (Wiimote / Wii U Pro)")
    print("==================================")
    print("Driver hid-wiimote: "
          + ("cargado" if wiimote.driver_loaded()
             else ("disponible (se carga al conectar)"
                   if wiimote.driver_available() else "NO disponible")))
    if devices:
        for device in devices:
            print(f"  - {device.label}")
    else:
        print("  (ningun mando Wii conectado)")
    print()
    print("Para emparejar: pulsa el boton rojo SYNC (tapa de las pilas).")
    print("El servicio lo detecta, empareja con BlueZ y lo conecta solo.")
    print("Tras emparejarlo, se reconecta al pulsar cualquier boton.")
    print("Con 1+2 no se empareja: solo sirve si ClassicBondedOnly=false.")
    print("A mano: bluetoothctl scan bredr ; bluetoothctl pair <MAC> ; connect <MAC>")
    return 0


def cmd_test(args) -> int:
    if service.is_active():
        return _test_passive(args.seconds)
    wii_mac = working_wiimote_mac()
    if wii_mac:
        print(f"Mando Wii conectado y operativo: {wii_mac}.")
        return 0
    rc = bridge.run(test_seconds=args.seconds)
    if rc == 3:
        print("Ya hay otra instancia del puente en ejecucion. "
              "El mando lo gestiona el servicio activo.", file=sys.stderr)
    elif rc == 0:
        mac = working_controller_mac()
        print(f"Mando conectado y operativo{f': {mac}' if mac else ''}.")
    else:
        print("No se pudo conectar el mando.", file=sys.stderr)
        print("Comprueba que este encendido (PS) y el Bluetooth activo.",
              file=sys.stderr)
    return rc


def _test_passive(seconds: int) -> int:
    """Comprueba el mando sin tocar el servicio ni los canales HID.

    Detener el daemon cerraria la sesion HID y el clon se desconectaria
    (su firmware no reintenta), asi que la prueba se limita a observar.
    """
    import time

    from . import pads

    print("El servicio sigue activo; solo se comprueba el estado.")
    deadline = time.monotonic() + max(1, int(seconds))
    while True:
        bridged = pads.list_pads()
        if bridged:
            mac = sorted(bridged)[0]
            print(f"Mando conectado y operativo: {mac} ({bridged[mac]}).")
            return 0
        mac = working_controller_mac(bluetooth_only=True)
        if mac:
            print(f"Mando operativo por Bluetooth: {mac}.")
            return 0
        wii_mac = working_wiimote_mac()
        if wii_mac:
            print(f"Mando Wii operativo por Bluetooth: {wii_mac}.")
            return 0
        if time.monotonic() >= deadline:
            break
        time.sleep(1)
    print("No se detecto ningun mando operativo.", file=sys.stderr)
    print("Enciendelo con el boton PS; el servicio lo conectara solo.",
          file=sys.stderr)
    return 1


def cmd_pair(_args) -> int:
    was_active = service.is_active()
    if was_active:
        _stop_service()
    try:
        ok = pairing.attempt_once()
    finally:
        if was_active:
            _start_service()
    if ok:
        wii_mac = working_wiimote_mac()
        if wii_mac:
            print(f"Conectado (Wii): {wii_mac}")
            return 0
        macs = bluetooth.paired_controller_macs()
        print(f"Emparejado: {macs[0] if macs else 'mando'}")
        return 0
    print("No se pudo emparejar. En un mando PS4 pulsa Share+PS; en un",
          file=sys.stderr)
    print("Wiimote pulsa el boton rojo SYNC (no 1+2) y reintenta.",
          file=sys.stderr)
    return 1


def choose_led() -> None:
    current = config.load().led
    print(f"\nColor actual: {current}")
    for key, (label, _value) in LED_PRESETS.items():
        print(f"  {key:>2}) {label}")
    print("  12) Color personalizado (RRGGBB)")
    choice = input("Elige: ").strip()
    if choice in LED_PRESETS:
        value = LED_PRESETS[choice][1]
    elif choice == "12":
        value = input("Color RRGGBB: ").strip()
    else:
        return
    try:
        saved = config.set_led(value)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return
    print(f"Color guardado: {saved}")
    print("Se aplicara al conectar el mando (o ahora si ya esta conectado).")


def cmd_led(args) -> int:
    value = args.value
    if not value:
        if sys.stdin.isatty():
            choose_led()
        else:
            print(config.load().led)
        return 0
    try:
        saved = config.set_led(value)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"Color LED guardado: {saved}")
    print("Se aplicara al conectar el mando (o ahora mismo si ya esta conectado).")
    return 0


def cmd_daemon(args) -> int:
    return bridge.run_daemon(mac=args.mac)


def cmd_gui(args) -> int:
    start_hidden = bool(getattr(args, "tray", False))
    return gui.main(start_hidden=start_hidden)


def cmd_menu(_args) -> int:
    while True:
        print("\n=== PSX Connect ===")
        print("  1) Probar conexion ahora")
        print("  2) Emparejar de nuevo (Share+PS)")
        print("  3) Color de la luz LED")
        print("  4) Ver diagnostico")
        print("  5) Ver estado")
        print("  6) Desinstalar fix")
        print("  0) Salir")
        choice = input("Opcion: ").strip()
        if choice == "1":
            cmd_test(argparse.Namespace(seconds=70))
        elif choice == "2":
            cmd_pair(None)
        elif choice == "3":
            choose_led()
        elif choice == "4":
            cmd_diagnose(None)
        elif choice == "5":
            cmd_status(None)
        elif choice == "6":
            cmd_uninstall(None)
        elif choice in ("0", "q", ""):
            return 0


def _ask(prompt: str, default: bool = False) -> bool:
    try:
        answer = input(prompt).strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer in ("s", "si", "sí", "y", "yes")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="psxconnect",
        description="Conexion automatica del mando PS4/clon en Linux.")
    parser.add_argument("--version", action="version",
                        version=f"PSX Connect {__version__}")
    sub = parser.add_subparsers(dest="command")

    gui_parser = sub.add_parser("gui", help="interfaz grafica (Qt)")
    gui_parser.add_argument(
        "--tray", "--minimized", dest="tray", action="store_true",
        help="arranca minimizado en el area de notificaciones")
    sub.add_parser("menu", help="menu interactivo de texto")
    sub.add_parser("install", help="instala y activa el servicio")
    sub.add_parser("uninstall", help="detiene y elimina el servicio")
    sub.add_parser("status", help="estado del servicio y del mando")
    sub.add_parser("diagnose", help="informe de diagnostico")
    sub.add_parser("xbox", help="estado del soporte Xbox (xpad y mandos)")
    sub.add_parser("wii", help="estado del soporte Wii (Wiimote / Wii U Pro)")
    sub.add_parser("pair", help="re-empareja (PS4: Share+PS; Wii: SYNC)")

    test = sub.add_parser("test", help="prueba la conexion ahora")
    test.add_argument("--seconds", type=int, default=70,
                      help="segundos de espera (por defecto 70)")

    led = sub.add_parser("led", help="color del LED (RRGGBB o auto)")
    led.add_argument("value", nargs="?", default="")

    daemon = sub.add_parser("daemon", help="ejecuta el puente en primer plano")
    daemon.add_argument("--mac", default="", help="MAC del mando")
    return parser


COMMANDS = {
    "gui": cmd_gui,
    "menu": cmd_menu,
    "install": cmd_install,
    "uninstall": cmd_uninstall,
    "status": cmd_status,
    "diagnose": cmd_diagnose,
    "xbox": cmd_xbox,
    "wii": cmd_wii,
    "pair": cmd_pair,
    "test": cmd_test,
    "led": cmd_led,
    "daemon": cmd_daemon,
}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        graphical = bool(os.environ.get("DISPLAY")
                         or os.environ.get("WAYLAND_DISPLAY"))
        if graphical and gui.available():
            return cmd_gui(None)
        if sys.stdin.isatty():
            return cmd_menu(None)
        parser.print_help()
        return 0
    return COMMANDS[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
