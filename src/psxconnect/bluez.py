"""Monitor de BlueZ por D-Bus: estado de los dispositivos sin sondeo.

El daemon escucha `InterfacesAdded`, `PropertiesChanged` e
`InterfacesRemoved` de `org.bluez` y mantiene en memoria que dispositivos
estan conectados o emparejados. Asi deja de lanzar `bluetoothctl` cada
pocos segundos, que era el principal gasto de CPU y la causa de bloqueos.

Si `dbus-python` o `gi` no estan disponibles, `start_and_wait()` devuelve
False y el llamador puede seguir usando el sondeo de siempre.
"""

from __future__ import annotations

import threading

BLUEZ = "org.bluez"
DEVICE_IFACE = "org.bluez.Device1"
OM_IFACE = "org.freedesktop.DBus.ObjectManager"
PROPS_IFACE = "org.freedesktop.DBus.Properties"


class BluezMonitor(threading.Thread):
    """Hilo que mantiene el estado de BlueZ a partir de sus senales."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="bluez-monitor")
        self._lock = threading.Lock()
        self._devices: dict[str, dict] = {}
        self._paths: dict[str, str] = {}
        self._ready = threading.Event()
        self._stopping = threading.Event()
        self._error = ""
        self._loop = None

    # -- ciclo de vida -----------------------------------------------------
    @property
    def ready(self) -> bool:
        return self._ready.is_set() and not self._error

    @property
    def error(self) -> str:
        return self._error

    def start_and_wait(self, timeout: float = 3.0) -> bool:
        self.start()
        self._ready.wait(timeout)
        return self.ready

    def stop(self) -> None:
        self._stopping.set()
        loop = self._loop
        if loop is not None:
            loop.quit()

    def run(self) -> None:  # pragma: no cover - depende del bus del sistema
        try:
            import dbus
            import dbus.mainloop.glib
            from gi.repository import GLib

            dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
            bus = dbus.SystemBus()
            manager = dbus.Interface(bus.get_object(BLUEZ, "/"), OM_IFACE)
            for path, interfaces in manager.GetManagedObjects().items():
                props = interfaces.get(DEVICE_IFACE)
                if props:
                    self._update(str(path), props)

            bus.add_signal_receiver(
                self._on_properties, signal_name="PropertiesChanged",
                dbus_interface=PROPS_IFACE, bus_name=BLUEZ,
                path_keyword="path")
            bus.add_signal_receiver(
                self._on_added, signal_name="InterfacesAdded",
                dbus_interface=OM_IFACE, bus_name=BLUEZ)
            bus.add_signal_receiver(
                self._on_removed, signal_name="InterfacesRemoved",
                dbus_interface=OM_IFACE, bus_name=BLUEZ)

            self._loop = GLib.MainLoop()
            self._ready.set()
            self._loop.run()
        except Exception as exc:  # el daemon seguira con el sondeo
            self._error = str(exc)
            self._ready.set()

    # -- senales -----------------------------------------------------------
    def _on_properties(self, interface: str, changed: dict,
                       _invalidated, path: str | None = None) -> None:
        if interface == DEVICE_IFACE and path:
            self._update(path, changed)

    def _on_added(self, path: str, interfaces: dict) -> None:
        props = interfaces.get(DEVICE_IFACE)
        if props:
            self._update(path, props)

    def _on_removed(self, path: str, interfaces: list) -> None:
        if DEVICE_IFACE not in interfaces:
            return
        with self._lock:
            mac = self._paths.pop(path, None)
            if mac is not None:
                self._devices.pop(mac, None)

    def _update(self, path: str, props: dict) -> None:
        with self._lock:
            address = props.get("Address")
            if address:
                mac = str(address).upper()
                self._paths[path] = mac
            else:
                mac = self._paths.get(path, "")
                if not mac:
                    return
            entry = self._devices.setdefault(
                mac, {"name": "", "connected": False, "paired": False,
                      "modalias": ""})
            alias = props.get("Alias")
            name = props.get("Name")
            if alias:
                entry["name"] = str(alias)
            elif name:
                entry["name"] = str(name)
            if "Connected" in props:
                entry["connected"] = bool(props["Connected"])
            if "Paired" in props:
                entry["paired"] = bool(props["Paired"])
            if "Modalias" in props:
                entry["modalias"] = str(props["Modalias"])

    # -- consultas ---------------------------------------------------------
    def snapshot(self) -> dict[str, dict]:
        with self._lock:
            return {mac: dict(info) for mac, info in self._devices.items()}
