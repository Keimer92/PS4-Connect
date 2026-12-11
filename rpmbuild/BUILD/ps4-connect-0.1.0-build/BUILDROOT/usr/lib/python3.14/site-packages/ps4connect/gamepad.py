"""Gamepad virtual (uinput) a partir de los informes del mando."""

from __future__ import annotations

from dataclasses import dataclass

from .hid import Report


class GamepadError(RuntimeError):
    pass


@dataclass(frozen=True)
class ButtonBinding:
    code: str
    field: str
    mask: int


# Layout estandar de Linux (xpad / Xbox 360), el que entienden SDL,
# navegadores y la mayoria de juegos:
#   SOUTH = abajo (A / cruz)       EAST = derecha (B / circulo)
#   NORTH = izquierda (X / cuadrado)   WEST = arriba (Y / triangulo)
BUTTONS = [
    ButtonBinding("BTN_SOUTH", "buttons0", 0x20),
    ButtonBinding("BTN_EAST", "buttons0", 0x40),
    ButtonBinding("BTN_NORTH", "buttons0", 0x10),
    ButtonBinding("BTN_WEST", "buttons0", 0x80),
    ButtonBinding("BTN_TL", "buttons1", 0x01),
    ButtonBinding("BTN_TR", "buttons1", 0x02),
    ButtonBinding("BTN_SELECT", "buttons1", 0x10),
    ButtonBinding("BTN_START", "buttons1", 0x20),
    ButtonBinding("BTN_THUMBL", "buttons1", 0x40),
    ButtonBinding("BTN_THUMBR", "buttons1", 0x80),
    ButtonBinding("BTN_MODE", "buttons2", 0x01),
    ButtonBinding("BTN_TRIGGER_HAPPY1", "buttons2", 0x02),
]

AXES = [
    ("ABS_X", "left_x"),
    ("ABS_Y", "left_y"),
    ("ABS_RX", "right_x"),
    ("ABS_RY", "right_y"),
    ("ABS_Z", "left_trigger"),
    ("ABS_RZ", "right_trigger"),
]


def _ecodes():
    try:
        from evdev import ecodes
    except ImportError as exc:  # pragma: no cover - depende del sistema
        raise GamepadError(
            "Falta el modulo python-evdev (paquete python3-evdev).") from exc
    return ecodes


def make_uinput():
    """Crea el gamepad virtual. Devuelve None si no se pudo."""
    e = _ecodes()
    try:
        from evdev import UInput
    except ImportError as exc:  # pragma: no cover
        raise GamepadError(
            "Falta el modulo python-evdev (paquete python3-evdev).") from exc
    events = {
        e.EV_ABS: [
            (e.ABS_X, (0, 0, 255, 0, 0)),
            (e.ABS_Y, (0, 0, 255, 0, 0)),
            (e.ABS_RX, (0, 0, 255, 0, 0)),
            (e.ABS_RY, (0, 0, 255, 0, 0)),
            (e.ABS_Z, (0, 0, 255, 0, 0)),
            (e.ABS_RZ, (0, 0, 255, 0, 0)),
            (e.ABS_HAT0X, (0, -1, 1, 0, 0)),
            (e.ABS_HAT0Y, (0, -1, 1, 0, 0)),
        ],
        e.EV_KEY: [getattr(e, binding.code) for binding in BUTTONS],
    }
    try:
        # Identidad Xbox 360: perfil estandar mejor soportado. El mando
        # fisico sigue siendo el PS4/clon.
        return UInput(name="Microsoft X-Box 360 pad", events=events,
                      bustype=e.BUS_USB, vendor=0x045E, product=0x028E,
                      version=0x0110)
    except Exception:
        return None


def emit(ui, report: Report) -> None:
    e = _ecodes()
    for axis, field in AXES:
        ui.write(e.EV_ABS, getattr(e, axis), getattr(report, field))
    dx, dy = report.dpad
    ui.write(e.EV_ABS, e.ABS_HAT0X, dx)
    ui.write(e.EV_ABS, e.ABS_HAT0Y, dy)
    for binding in BUTTONS:
        value = getattr(report, binding.field)
        ui.write(e.EV_KEY, getattr(e, binding.code),
                 1 if value & binding.mask else 0)
    ui.syn()
