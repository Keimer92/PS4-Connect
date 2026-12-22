"""Test visual del mando: lector evdev y dibujo del control."""

from __future__ import annotations

import math
import select
import threading
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import pads

VIRTUAL_PAD_NAME = "Microsoft X-Box 360 pad"
VIRTUAL_PAD_PHYS = "py-evdev-uinput"

AXIS_NAMES = ("lx", "ly", "rx", "ry")


def _abs_ranges(device) -> dict[int, tuple[int, int]]:
    """Minimo y maximo real de cada eje del dispositivo."""
    try:
        from evdev import ecodes as e
        caps = device.capabilities(absinfo=True).get(e.EV_ABS, [])
        return {code: (info.min, info.max) for code, info in caps}
    except (OSError, AttributeError, ValueError):
        return {}


@dataclass
class ControllerState:
    buttons: set[str] = field(default_factory=set)
    lx: int = 128
    ly: int = 128
    rx: int = 128
    ry: int = 128
    l2: int = 0
    r2: int = 0
    hat: tuple[int, int] = (0, 0)

    def snapshot(self) -> "ControllerState":
        return ControllerState(set(self.buttons), self.lx, self.ly, self.rx,
                               self.ry, self.l2, self.r2, self.hat)


def _stick_active(state: ControllerState) -> bool:
    return any(abs(getattr(state, name) - 128) > 40 for name in AXIS_NAMES)


def should_activate_tab(previous: ControllerState,
                        current: ControllerState) -> bool:
    """True si el estado cambio lo bastante como para llevar la pestana
    del mando al frente (botones, D-pad, gatillo o stick)."""
    if current.hat != previous.hat:
        return True
    if current.l2 > 20 and previous.l2 <= 20:
        return True
    if current.r2 > 20 and previous.r2 <= 20:
        return True
    if _stick_active(current) and not _stick_active(previous):
        return True
    return bool(set(current.buttons) - set(previous.buttons))


def drift_offsets(samples: list[ControllerState]) -> dict[str, float] | None:
    """Desviacion media respecto al centro (128) de cada eje."""
    if not samples:
        return None
    total = len(samples)
    return {name: sum(getattr(s, name) for s in samples) / total - 128.0
            for name in AXIS_NAMES}


def _maps():
    from evdev import ecodes as e
    buttons = {
        e.BTN_SOUTH: "cross",
        e.BTN_EAST: "circle",
        e.BTN_NORTH: "square",
        e.BTN_WEST: "triangle",
        e.BTN_TL: "l1",
        e.BTN_TR: "r1",
        e.BTN_SELECT: "share",
        e.BTN_START: "options",
        e.BTN_THUMBL: "l3",
        e.BTN_THUMBR: "r3",
        e.BTN_MODE: "ps",
        e.BTN_TRIGGER_HAPPY1: "touchpad",
    }
    axes = {
        e.ABS_X: "lx", e.ABS_Y: "ly", e.ABS_RX: "rx", e.ABS_RY: "ry",
        e.ABS_Z: "l2", e.ABS_RZ: "r2",
    }
    hats = {e.ABS_HAT0X: 0, e.ABS_HAT0Y: 1}
    return buttons, axes, hats


def apply_event(state: ControllerState, ev_type: int, code: int,
                value: int, layout: str = "ps4",
                ranges: dict[int, tuple[int, int]] | None = None) -> bool:
    """Actualiza el estado con un evento evdev. Devuelve True si cambio.

    `ranges` trae el minimo y maximo real de cada eje (evdev AbsInfo). Los
    mandos Xbox usan -32768..32767 en los sticks, asi que se normaliza todo
    a 0..255 para que la vista, el drift y las metricas sean comunes.
    """
    from evdev import ecodes as e
    buttons, axes, hats = _maps()
    if layout == "xbox":
        # En Xbox, BTN_NORTH es X y BTN_WEST es Y. La vista interna usa
        # sur=cruz, este=circulo, norte=triangulo, oeste=cuadrado, asi que
        # se intercambian X<->Y para que el mando se vea como un Xbox.
        buttons = dict(buttons)
        buttons.pop(e.BTN_NORTH, None)
        buttons.pop(e.BTN_WEST, None)
        buttons[e.BTN_NORTH] = "square"
        buttons[e.BTN_WEST] = "triangle"
    if layout == "wii":
        # hid-wiimote: A/B, 1/2, Home, +/- y el D-pad como teclas (no HAT).
        wii_buttons = {
            e.BTN_A: "a", e.BTN_B: "b", e.BTN_1: "one", e.BTN_2: "two",
            e.BTN_MODE: "home", e.KEY_NEXT: "plus",
            e.KEY_PREVIOUS: "minus",
        }
        wii_dpad = {
            e.KEY_UP: (1, -1), e.KEY_DOWN: (1, 1),
            e.KEY_LEFT: (0, -1), e.KEY_RIGHT: (0, 1),
        }
        if ev_type != e.EV_KEY:
            return False
        if code in wii_dpad:
            index, direction = wii_dpad[code]
            new = direction if value else 0
            hat = list(state.hat)
            if hat[index] == new:
                return False
            hat[index] = new
            state.hat = (hat[0], hat[1])
            return True
        name = wii_buttons.get(code)
        if name is None:
            return False
        before = name in state.buttons
        if value:
            state.buttons.add(name)
        else:
            state.buttons.discard(name)
        return before != bool(value)
    if ev_type == e.EV_KEY:
        name = buttons.get(code)
        if name is None:
            return False
        before = name in state.buttons
        if value:
            state.buttons.add(name)
        else:
            state.buttons.discard(name)
        return before != bool(value)
    if ev_type == e.EV_ABS:
        if code in axes:
            name = axes[code]
            if ranges and code in ranges:
                low, high = ranges[code]
                if high > low:
                    value = round((value - low) * 255 / (high - low))
                    value = max(0, min(255, value))
            if getattr(state, name) == value:
                return False
            setattr(state, name, value)
            return True
        if code in hats:
            index = hats[code]
            hat = list(state.hat)
            if hat[index] == value:
                return False
            hat[index] = value
            state.hat = (hat[0], hat[1])
            return True
    return False


class GamepadReader(QThread):
    """Lee un gamepad virtual y emite su estado.

    Con `mac`, sigue la entrada publicada en pads.json (asi sobrevive a que
    el puente recree el dispositivo). Sin `mac`, busca el primer pad virtual.
    """

    state_changed = Signal(object)
    connection_changed = Signal(bool)

    def __init__(self, mac: str = "", device_path: str = "",
                 layout: str = "ps4", parent=None):
        super().__init__(parent)
        self.mac = mac.upper()
        self.device_path = device_path
        self.layout = layout
        self._ranges: dict[int, tuple[int, int]] = {}
        self._running = True

    def stop(self) -> None:
        self._running = False

    def _find(self):
        try:
            from evdev import InputDevice, list_devices
        except ImportError:
            return None
        device = None
        if self.device_path:
            try:
                device = InputDevice(self.device_path)
            except OSError:
                return None
        elif self.mac:
            path = pads.list_pads().get(self.mac)
            if not path:
                return None
            try:
                device = InputDevice(path)
            except OSError:
                return None
        else:
            for path in list_devices():
                try:
                    candidate = InputDevice(path)
                except OSError:
                    continue
                if (candidate.name == VIRTUAL_PAD_NAME
                        and candidate.phys == VIRTUAL_PAD_PHYS):
                    device = candidate
                    break
                candidate.close()
        if device is not None:
            self._ranges = _abs_ranges(device)
        return device

    def run(self) -> None:  # pragma: no cover - requiere hardware
        state = ControllerState()
        while self._running:
            device = self._find()
            if device is None:
                self.connection_changed.emit(False)
                time.sleep(1)
                continue
            self.connection_changed.emit(True)
            try:
                while self._running:
                    ready, _, _ = select.select([device.fileno()], [], [], 0.5)
                    if not ready:
                        continue
                    for event in device.read():
                        if apply_event(state, event.type, event.code,
                                       event.value, self.layout,
                                       self._ranges):
                            self.state_changed.emit(state.snapshot())
            except OSError:
                pass
            finally:
                device.close()
            self.connection_changed.emit(False)
            time.sleep(1)


class RumblePlayer:
    """Vibracion de un mando real (Xbox) por force feedback de evdev."""

    def __init__(self, device_path: str):
        self.device_path = device_path
        self._device = None
        self._effect = None
        self._lock = threading.Lock()

    def _open(self):
        from evdev import InputDevice
        if self._device is None:
            self._device = InputDevice(self.device_path)
        return self._device

    def play(self, left: int, right: int, millis: int = 1000) -> bool:
        """Reproduce un pulso; izquierda = motor fuerte, derecha = debil."""
        from evdev import ecodes as e, ff
        with self._lock:
            try:
                device = self._open()
                self._stop_locked()
                scale = lambda value: min(0xFFFF, max(0, int(value)) * 257)
                effect = ff.Effect(
                    e.FF_RUMBLE, -1, 0,
                    ff.Trigger(0, 0),
                    ff.Replay(max(1, int(millis)), 0),
                    ff.EffectType(ff_rumble_effect=ff.Rumble(
                        scale(left), scale(right))),
                )
                effect_id = device.upload_effect(effect)
                device.write(e.EV_FF, effect_id, 1)
                device.write(e.EV_SYN, e.SYN_REPORT, 0)
                self._effect = effect_id
                return True
            except (OSError, AttributeError, ValueError):
                return False

    def _stop_locked(self) -> None:
        from evdev import ecodes as e
        if self._device is not None and self._effect is not None:
            try:
                self._device.write(e.EV_FF, self._effect, 0)
                self._device.erase_effect(self._effect)
            except OSError:
                pass
            self._effect = None

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def close(self) -> None:
        with self._lock:
            self._stop_locked()
            if self._device is not None:
                try:
                    self._device.close()
                except OSError:
                    pass
                self._device = None


class ControllerView(QWidget):
    LOGICAL_W = 440.0
    LOGICAL_H = 280.0

    COL_BODY_BASE = QColor("#1e2127")
    COL_BODY_DARK = QColor("#14161a")
    COL_BODY_HIGHLIGHT = QColor("#353a47")
    COL_BORDER_SOFT = QColor("#2e343f")
    COL_BORDER_SHARP = QColor("#444c5b")
    COL_PAD_WELL = QColor("#121417")
    COL_ELEMENT_BASE = QColor("#2a2e38")
    COL_LIGHT_ACTIVE = QColor("#3e4654")
    COL_TEXT = QColor("#d0d4dc")
    COL_ACCENT = QColor("#00b7ff")

    COL_TRIANGLE = QColor("#4dff88")
    COL_CIRCLE = QColor("#ff4d6d")
    COL_CROSS = QColor("#00b7ff")
    COL_SQUARE = QColor("#ff8ad8")

    def __init__(self, parent: QWidget | None = None,
                 layout: str = "ps4") -> None:
        super().__init__(parent)
        self.layout = layout
        self._state = ControllerState()
        self._led_color: QColor | None = None
        self.setMinimumSize(440, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Expanding)

    def set_state(self, state: ControllerState) -> None:
        self._state = state
        self.update()

    def set_led(self, color: QColor | None) -> None:
        self._led_color = QColor(color) if color is not None else None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = float(self.width())
        h = float(self.height())
        if w <= 0.0 or h <= 0.0:
            return

        scale = min(w / self.LOGICAL_W, h / self.LOGICAL_H)
        offset_x = (w - self.LOGICAL_W * scale) * 0.5
        offset_y = (h - self.LOGICAL_H * scale) * 0.5

        painter.translate(offset_x, offset_y)
        painter.scale(scale, scale)

        buttons = self._state.buttons
        led = (QColor(self._led_color) if self._led_color is not None
               else QColor(self.COL_ACCENT))

        if self.layout == "xbox":
            self._paint_xbox(painter, buttons, led)
            return

        if self.layout == "wii":
            self._paint_wii(painter, buttons, led)
            return

        self._draw_triggers_l2_r2(painter, buttons)
        self._draw_bumpers_l1_r1(painter, buttons)
        self._draw_body_shell(painter)
        self._draw_light_bar(painter, led)
        self._draw_touchpad(painter, buttons)
        self._draw_share_options_ps(painter, buttons)
        self._draw_dpad(painter, buttons, self._state.hat)
        self._draw_face_buttons(painter, buttons)
        self._draw_analog_stick(
            painter,
            center=QPointF(186.0, 178.0),
            raw_x=self._state.lx,
            raw_y=self._state.ly,
            pressed="l3" in buttons,
        )
        self._draw_analog_stick(
            painter,
            center=QPointF(254.0, 178.0),
            raw_x=self._state.rx,
            raw_y=self._state.ry,
            pressed="r3" in buttons,
        )

    # -- vista Xbox -------------------------------------------------------
    def _paint_xbox(self, painter: QPainter, buttons: set[str],
                    led: QColor) -> None:
        self._draw_xbox_triggers(painter, buttons)
        self._draw_xbox_shell(painter)
        self._draw_xbox_sticks(painter, buttons)
        self._draw_xbox_dpad(painter, buttons)
        self._draw_xbox_face(painter, buttons)
        self._draw_xbox_center(painter, buttons, led)

    # -- vista Wii Remote -------------------------------------------------
    def _paint_wii(self, painter: QPainter, buttons: set[str],
                   led: QColor) -> None:
        self._draw_wii_trigger(painter, buttons)
        self._draw_wii_shell(painter)
        self._draw_wii_face(painter, buttons, led)

    def _draw_wii_trigger(self, painter: QPainter,
                          buttons: set[str]) -> None:
        # Gatillo B en la parte trasera: asoma por debajo del cuerpo.
        rect = QRectF(190.0, 244.0, 60.0, 30.0)
        active = "b" in buttons
        grad = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
        if active:
            grad.setColorAt(0.0, self.COL_ACCENT.lighter(120))
            grad.setColorAt(1.0, self.COL_ACCENT.darker(140))
        else:
            grad.setColorAt(0.0, QColor("#c3c7cd"))
            grad.setColorAt(1.0, QColor("#8b9098"))
        painter.setPen(QPen(self.COL_ACCENT if active
                            else QColor("#7d838c"), 1.4))
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(rect, 14.0, 14.0)
        painter.setPen(QPen(QColor("#1b1e23") if active
                            else QColor("#4d535c")))
        painter.setFont(QFont("Sans", 10, QFont.Weight.Bold))
        painter.drawText(QRectF(rect.x(), 262.0, rect.width(), 10.0),
                         Qt.AlignmentFlag.AlignCenter, "B")

    def _draw_wii_shell(self, painter: QPainter) -> None:
        # Wiimote vertical: cuerpo alargado de plastico blanco.
        body = QPainterPath()
        body.addRoundedRect(QRectF(178.0, 14.0, 84.0, 252.0), 34.0, 34.0)

        painter.save()
        painter.translate(3.0, 4.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 80)))
        painter.drawPath(body)
        painter.restore()

        grad = QLinearGradient(178.0, 0.0, 262.0, 0.0)
        grad.setColorAt(0.0, QColor("#c9cdd3"))
        grad.setColorAt(0.18, QColor("#f5f6f8"))
        grad.setColorAt(0.55, QColor("#eceef1"))
        grad.setColorAt(0.85, QColor("#d7dade"))
        grad.setColorAt(1.0, QColor("#b4b8bf"))
        painter.setPen(QPen(QColor("#8f959e"), 1.6))
        painter.setBrush(QBrush(grad))
        painter.drawPath(body)

        # Costura de la tapa de las pilas y orificio de la correa.
        painter.setPen(QPen(QColor("#b0b4bb"), 1.0))
        painter.drawLine(QPointF(190.0, 250.0), QPointF(250.0, 250.0))
        painter.setPen(QPen(QColor("#7f858e"), 1.2))
        painter.setBrush(QBrush(QColor("#d0d3d8")))
        painter.drawRoundedRect(QRectF(214.0, 254.0, 12.0, 5.0), 2.5, 2.5)

    def _draw_wii_face(self, painter: QPainter, buttons: set[str],
                       led: QColor) -> None:
        # Ventana IR superior.
        painter.setPen(QPen(QColor("#7b818a"), 1.0))
        painter.setBrush(QBrush(QColor("#15171b")))
        painter.drawRoundedRect(QRectF(203.0, 24.0, 34.0, 12.0), 4.0, 4.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#3a4048")))
        painter.drawEllipse(QPointF(213.0, 30.0), 3.0, 2.4)
        painter.drawEllipse(QPointF(227.0, 30.0), 3.0, 2.4)

        # Boton de encendido.
        power = QPointF(220.0, 48.0)
        painter.setPen(QPen(QColor("#9aa0a8"), 1.0))
        painter.setBrush(QBrush(QColor("#e2e4e8")))
        painter.drawEllipse(power, 5.2, 5.2)
        painter.setPen(QPen(QColor("#e5484d"), 1.2,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(power.x() - 2.6, power.y() - 2.8, 5.2, 5.2),
                        40 * 16, 280 * 16)
        painter.drawLine(QPointF(power.x(), power.y() - 3.4),
                         QPointF(power.x(), power.y() + 0.2))

        # D-pad en cruz.
        cx, cy = 220.0, 82.0
        arm_w, arm_len, gap = 15.0, 17.0, 4.0
        hx, hy = self._state.hat
        arms = (
            (QRectF(cx - arm_w / 2, cy - gap - arm_len, arm_w, arm_len),
             hy < 0, "up"),
            (QRectF(cx - arm_w / 2, cy + gap, arm_w, arm_len),
             hy > 0, "down"),
            (QRectF(cx - gap - arm_len, cy - arm_w / 2, arm_len, arm_w),
             hx < 0, "left"),
            (QRectF(cx + gap, cy - arm_w / 2, arm_len, arm_w),
             hx > 0, "right"),
        )
        for rect, active, direction in arms:
            self._wii_key(painter, rect, active)
            self._wii_chevron(painter, rect, direction, active)
        painter.setPen(QPen(QColor("#b9bdc4"), 1.0))
        painter.setBrush(QBrush(QColor("#e6e8eb")))
        painter.drawRoundedRect(QRectF(cx - gap, cy - gap, gap * 2, gap * 2),
                                2.0, 2.0)

        # Boton A grande.
        self._wii_round(painter, QPointF(220.0, 132.0), 18.0, "A",
                        "a" in buttons, font_size=13)

        # Altavoz (rejilla de puntos).
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#a9adb4")))
        for row in range(3):
            for col in range(4):
                painter.drawEllipse(
                    QPointF(212.0 + col * 5.4, 159.0 + row * 5.0), 1.2, 1.2)

        # Fila - / Home / +.
        self._wii_pill(painter, QRectF(197.0, 181.0, 15.0, 11.0),
                       "minus" in buttons, "-")
        home = QPointF(220.0, 186.0)
        self._wii_round(painter, home, 8.5, "", "home" in buttons)
        painter.setPen(QPen(QColor("#111318") if "home" in buttons
                            else QColor("#5b626b"), 1.2,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        house = QPainterPath()
        house.moveTo(home.x() - 4.0, home.y() + 0.5)
        house.lineTo(home.x(), home.y() - 3.5)
        house.lineTo(home.x() + 4.0, home.y() + 0.5)
        house.lineTo(home.x() + 4.0, home.y() + 3.5)
        house.lineTo(home.x() - 4.0, home.y() + 3.5)
        house.closeSubpath()
        painter.drawPath(house)
        self._wii_pill(painter, QRectF(228.0, 181.0, 15.0, 11.0),
                       "plus" in buttons, "+")

        # Botones 1 y 2 (2 un poco mas abajo, como en el mando real).
        self._wii_round(painter, QPointF(206.0, 212.0), 10.5, "1",
                        "one" in buttons)
        self._wii_round(painter, QPointF(234.0, 224.0), 10.5, "2",
                        "two" in buttons)

        # LEDs de jugador: el primero encendido con el color del LED.
        for index in range(4):
            rect = QRectF(202.0 + index * 10.0, 240.0, 6.0, 4.0)
            if index == 0:
                painter.setPen(QPen(led, 1.0))
                painter.setBrush(QBrush(led))
            else:
                painter.setPen(QPen(QColor("#b6bac1"), 1.0))
                painter.setBrush(QBrush(QColor("#d6d9de")))
            painter.drawRoundedRect(rect, 1.5, 1.5)

    def _wii_key(self, painter: QPainter, rect: QRectF,
                 active: bool) -> None:
        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if active:
            grad.setColorAt(0.0, self.COL_ACCENT.lighter(130))
            grad.setColorAt(1.0, self.COL_ACCENT.darker(130))
        else:
            grad.setColorAt(0.0, QColor("#ffffff"))
            grad.setColorAt(1.0, QColor("#cfd3d9"))
        path = QPainterPath()
        path.addRoundedRect(rect, 3.0, 3.0)
        painter.setPen(QPen(self.COL_ACCENT if active
                            else QColor("#9aa0a8"), 1.1))
        painter.setBrush(QBrush(grad))
        painter.drawPath(path)

    def _wii_chevron(self, painter: QPainter, rect: QRectF,
                     direction: str, active: bool) -> None:
        c = rect.center()
        painter.setPen(QPen(QColor("#ffffff") if active
                            else QColor("#7d838c"), 1.6,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        chev = QPainterPath()
        if direction == "up":
            chev.moveTo(c.x() - 3.5, c.y() + 1.2)
            chev.lineTo(c.x(), c.y() - 2.4)
            chev.lineTo(c.x() + 3.5, c.y() + 1.2)
        elif direction == "down":
            chev.moveTo(c.x() - 3.5, c.y() - 1.2)
            chev.lineTo(c.x(), c.y() + 2.4)
            chev.lineTo(c.x() + 3.5, c.y() - 1.2)
        elif direction == "left":
            chev.moveTo(c.x() + 1.2, c.y() - 3.5)
            chev.lineTo(c.x() - 2.4, c.y())
            chev.lineTo(c.x() + 1.2, c.y() + 3.5)
        else:
            chev.moveTo(c.x() - 1.2, c.y() - 3.5)
            chev.lineTo(c.x() + 2.4, c.y())
            chev.lineTo(c.x() - 1.2, c.y() + 3.5)
        painter.drawPath(chev)

    def _wii_round(self, painter: QPainter, center: QPointF, radius: float,
                   label: str, active: bool, font_size: int = 10) -> None:
        painter.setPen(QPen(QColor("#8e949d"), 1.2))
        grad = QRadialGradient(center.x() - 2.0, center.y() - 2.0,
                               radius * 1.4)
        if active:
            grad.setColorAt(0.0, self.COL_ACCENT.lighter(140))
            grad.setColorAt(1.0, self.COL_ACCENT.darker(140))
        else:
            grad.setColorAt(0.0, QColor("#ffffff"))
            grad.setColorAt(0.6, QColor("#e6e8ec"))
            grad.setColorAt(1.0, QColor("#c8ccd2"))
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(center, radius, radius)
        if label:
            painter.setPen(QPen(QColor("#ffffff") if active
                                else QColor("#4a5059")))
            painter.setFont(QFont("Sans", font_size, QFont.Weight.Bold))
            painter.drawText(QRectF(center.x() - radius,
                                    center.y() - radius,
                                    radius * 2.0, radius * 2.0),
                             Qt.AlignmentFlag.AlignCenter, label)

    def _wii_pill(self, painter: QPainter, rect: QRectF,
                  active: bool, label: str) -> None:
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        if active:
            grad.setColorAt(0.0, self.COL_ACCENT.lighter(130))
            grad.setColorAt(1.0, self.COL_ACCENT.darker(130))
        else:
            grad.setColorAt(0.0, QColor("#ffffff"))
            grad.setColorAt(1.0, QColor("#cfd3d9"))
        painter.setPen(QPen(self.COL_ACCENT if active
                            else QColor("#9aa0a8"), 1.1))
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(rect, 5.0, 5.0)
        painter.setPen(QPen(QColor("#ffffff") if active
                            else QColor("#4a5059")))
        painter.setFont(QFont("Sans", 8, QFont.Weight.Bold))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)

    # -- vista Xbox -------------------------------------------------------
    def _draw_xbox_shell(self, painter: QPainter) -> None:
        # Silueta inspirada en un mando Xbox: hombros anchos, asas ergonomicas
        # que bajan hacia afuera y hueco inferior central.
        body = QPainterPath()
        body.moveTo(220.0, 70.0)
        body.cubicTo(270.0, 70.0, 314.0, 74.0, 344.0, 92.0)
        body.cubicTo(372.0, 108.0, 392.0, 134.0, 392.0, 164.0)
        body.cubicTo(392.0, 196.0, 382.0, 228.0, 360.0, 248.0)
        body.cubicTo(344.0, 262.0, 322.0, 266.0, 304.0, 252.0)
        body.cubicTo(286.0, 238.0, 278.0, 214.0, 262.0, 202.0)
        body.cubicTo(248.0, 192.0, 236.0, 188.0, 220.0, 188.0)
        body.cubicTo(204.0, 188.0, 192.0, 192.0, 178.0, 202.0)
        body.cubicTo(162.0, 214.0, 154.0, 238.0, 136.0, 252.0)
        body.cubicTo(118.0, 266.0, 96.0, 262.0, 80.0, 248.0)
        body.cubicTo(58.0, 228.0, 48.0, 196.0, 48.0, 164.0)
        body.cubicTo(48.0, 134.0, 68.0, 108.0, 96.0, 92.0)
        body.cubicTo(126.0, 74.0, 170.0, 70.0, 220.0, 70.0)
        body.closeSubpath()

        painter.save()
        painter.translate(0.0, 6.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(0, 0, 0, 75)))
        painter.drawPath(body)
        painter.restore()

        grad = QLinearGradient(0.0, 70.0, 0.0, 270.0)
        grad.setColorAt(0.0, QColor("#4a4f57"))
        grad.setColorAt(0.18, QColor("#2f343b"))
        grad.setColorAt(0.55, QColor("#1d2026"))
        grad.setColorAt(1.0, QColor("#111318"))
        painter.setBrush(QBrush(grad))
        painter.setPen(QPen(QColor("#5a606a"), 2.2))
        painter.drawPath(body)

        # Cara superior (domo central) para dar volumen tipo Xbox.
        face = QPainterPath()
        face.moveTo(220.0, 82.0)
        face.cubicTo(262.0, 82.0, 300.0, 88.0, 324.0, 104.0)
        face.cubicTo(346.0, 118.0, 356.0, 140.0, 352.0, 164.0)
        face.cubicTo(348.0, 184.0, 334.0, 194.0, 314.0, 188.0)
        face.cubicTo(294.0, 182.0, 280.0, 168.0, 258.0, 162.0)
        face.cubicTo(246.0, 158.0, 234.0, 156.0, 220.0, 156.0)
        face.cubicTo(206.0, 156.0, 194.0, 158.0, 182.0, 162.0)
        face.cubicTo(160.0, 168.0, 146.0, 182.0, 126.0, 188.0)
        face.cubicTo(106.0, 194.0, 92.0, 184.0, 88.0, 164.0)
        face.cubicTo(84.0, 140.0, 94.0, 118.0, 116.0, 104.0)
        face.cubicTo(140.0, 88.0, 178.0, 82.0, 220.0, 82.0)
        face.closeSubpath()
        face_grad = QLinearGradient(0.0, 82.0, 0.0, 196.0)
        face_grad.setColorAt(0.0, QColor(255, 255, 255, 16))
        face_grad.setColorAt(1.0, QColor(0, 0, 0, 18))
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.2))
        painter.setBrush(QBrush(face_grad))
        painter.drawPath(face)

        # Brillo superior.
        highlight = QPainterPath()
        highlight.moveTo(118.0, 92.0)
        highlight.cubicTo(156.0, 78.0, 188.0, 76.0, 220.0, 76.0)
        highlight.cubicTo(252.0, 76.0, 284.0, 78.0, 322.0, 92.0)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1.8))
        painter.drawPath(highlight)

    def _draw_xbox_triggers(self, painter: QPainter,
                            buttons: set[str]) -> None:
        # Gatillos LT/RT detras de los hombros.
        for name, side in (("l2", -1), ("r2", 1)):
            value = self._state.l2 if name == "l2" else self._state.r2
            ratio = max(0.0, min(1.0, value / 255.0))
            cx = 220.0 + side * 112.0
            path = QPainterPath()
            if side < 0:
                path.moveTo(cx - 28.0, 58.0)
                path.cubicTo(cx - 10.0, 46.0, cx + 18.0, 46.0, cx + 34.0, 56.0)
                path.lineTo(cx + 30.0, 78.0)
                path.cubicTo(cx + 14.0, 70.0, cx - 8.0, 70.0, cx - 24.0, 80.0)
                path.closeSubpath()
            else:
                path.moveTo(cx + 28.0, 58.0)
                path.cubicTo(cx + 10.0, 46.0, cx - 18.0, 46.0, cx - 34.0, 56.0)
                path.lineTo(cx - 30.0, 78.0)
                path.cubicTo(cx - 14.0, 70.0, cx + 8.0, 70.0, cx + 24.0, 80.0)
                path.closeSubpath()
            grad = QLinearGradient(0.0, 46.0, 0.0, 82.0)
            grad.setColorAt(0.0, QColor("#3a3f48"))
            grad.setColorAt(1.0, QColor("#15171c"))
            painter.setPen(QPen(QColor("#5a606a"), 1.2))
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)
            if ratio > 0.0:
                painter.save()
                painter.setClipPath(path)
                fill = QColor("#7fd48a") if name == "r2" else QColor("#7fb0ff")
                fill.setAlpha(170)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(fill))
                # Se llena desde abajo (presionado) hacia arriba.
                h = 36.0 * ratio
                painter.drawRect(QRectF(cx - 40.0, 82.0 - h, 80.0, h))
                painter.restore()
            painter.setPen(QPen(QColor("#d0d5de")))
            painter.setFont(QFont("Sans", 7, QFont.Weight.Bold))
            painter.drawText(QRectF(cx - 18.0, 56.0, 36.0, 14.0),
                             Qt.AlignmentFlag.AlignCenter,
                             "LT" if name == "l2" else "RT")

        # Bumpers LB/RB sobre el hombro.
        for name, side in (("l1", -1), ("r1", 1)):
            active = name in buttons
            cx = 220.0 + side * 118.0
            path = QPainterPath()
            if side < 0:
                path.moveTo(cx - 42.0, 84.0)
                path.cubicTo(cx - 20.0, 72.0, cx + 18.0, 70.0, cx + 42.0, 78.0)
                path.lineTo(cx + 38.0, 94.0)
                path.cubicTo(cx + 16.0, 88.0, cx - 16.0, 90.0, cx - 36.0, 100.0)
                path.closeSubpath()
            else:
                path.moveTo(cx + 42.0, 84.0)
                path.cubicTo(cx + 20.0, 72.0, cx - 18.0, 70.0, cx - 42.0, 78.0)
                path.lineTo(cx - 38.0, 94.0)
                path.cubicTo(cx - 16.0, 88.0, cx + 16.0, 90.0, cx + 36.0, 100.0)
                path.closeSubpath()
            grad = QLinearGradient(0.0, 70.0, 0.0, 100.0)
            if active:
                grad.setColorAt(0.0, self.COL_ACCENT.lighter(125))
                grad.setColorAt(1.0, self.COL_ACCENT.darker(130))
            else:
                grad.setColorAt(0.0, QColor("#5a606a"))
                grad.setColorAt(1.0, QColor("#2a2f37"))
            painter.setPen(QPen(self.COL_ACCENT if active
                                else QColor("#6a717c"), 1.2))
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)
            painter.setPen(QPen(QColor("#ffffff") if active
                                else QColor("#d4d8de")))
            painter.setFont(QFont("Sans", 7, QFont.Weight.Bold))
            painter.drawText(QRectF(cx - 16.0, 79.0, 32.0, 14.0),
                             Qt.AlignmentFlag.AlignCenter,
                             "LB" if name == "l1" else "RB")

    def _draw_xbox_sticks(self, painter: QPainter,
                          buttons: set[str]) -> None:
        self._draw_analog_stick(
            painter, QPointF(148.0, 132.0), self._state.lx, self._state.ly,
            pressed="l3" in buttons)
        self._draw_analog_stick(
            painter, QPointF(292.0, 188.0), self._state.rx, self._state.ry,
            pressed="r3" in buttons)

    def _draw_xbox_dpad(self, painter: QPainter,
                        buttons: set[str]) -> None:
        cx, cy = 164.0, 192.0
        # Plato circular del D-pad.
        painter.setPen(QPen(QColor("#3b4048"), 1.2))
        painter.setBrush(QBrush(QColor("#14171c")))
        painter.drawEllipse(QPointF(cx, cy), 24.0, 24.0)

        arm_w, arm_len = 12.0, 17.0
        hat_x, hat_y = self._state.hat
        active = {
            "up": hat_y < 0 or "up" in buttons,
            "down": hat_y > 0 or "down" in buttons,
            "left": hat_x < 0 or "left" in buttons,
            "right": hat_x > 0 or "right" in buttons,
        }
        arms = (
            (QRectF(cx - arm_w / 2, cy - arm_len, arm_w, arm_len), "up"),
            (QRectF(cx - arm_w / 2, cy, arm_w, arm_len), "down"),
            (QRectF(cx - arm_len, cy - arm_w / 2, arm_len, arm_w), "left"),
            (QRectF(cx, cy - arm_w / 2, arm_len, arm_w), "right"),
        )
        for rect, direction in arms:
            on = active[direction]
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            if on:
                grad.setColorAt(0.0, self.COL_ACCENT.lighter(120))
                grad.setColorAt(1.0, self.COL_ACCENT.darker(140))
            else:
                grad.setColorAt(0.0, QColor("#4a505a"))
                grad.setColorAt(1.0, QColor("#1a1d22"))
            path = QPainterPath()
            path.addRoundedRect(rect, 2.5, 2.5)
            painter.setPen(QPen(self.COL_ACCENT if on
                                else QColor("#5a616c"), 1.0))
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)
        painter.setPen(QPen(QColor("#101216"), 1.0))
        painter.setBrush(QBrush(QColor("#2a2f37")))
        painter.drawEllipse(QPointF(cx, cy), 5.0, 5.0)

    def _draw_xbox_face(self, painter: QPainter,
                        buttons: set[str]) -> None:
        cx, cy, dist, radius = 314.0, 128.0, 20.0, 11.5
        specs = (
            ("triangle", QPointF(cx, cy - dist), QColor("#f2c200"), "Y"),
            ("circle", QPointF(cx + dist, cy), QColor("#e5484d"), "B"),
            ("cross", QPointF(cx, cy + dist), QColor("#30a46c"), "A"),
            ("square", QPointF(cx - dist, cy), QColor("#3b82f6"), "X"),
        )
        for name, pos, color, letter in specs:
            pressed = name in buttons
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(0, 0, 0, 80)))
            painter.drawEllipse(QPointF(pos.x(), pos.y() + 1.5),
                                radius + 0.8, radius + 0.8)
            painter.setPen(QPen(QColor("#101216"), 1.3))
            painter.setBrush(QBrush(QColor("#121418")))
            painter.drawEllipse(pos, radius + 0.8, radius + 0.8)
            grad = QRadialGradient(pos.x() - 2.5, pos.y() - 2.5, radius * 1.4)
            if pressed:
                grad.setColorAt(0.0, color.lighter(145))
                grad.setColorAt(1.0, color.darker(150))
            else:
                grad.setColorAt(0.0, QColor("#40475a"))
                grad.setColorAt(0.5, QColor("#232833"))
                grad.setColorAt(1.0, QColor("#15171d"))
            painter.setPen(QPen(color if pressed else color.darker(150), 1.2))
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(pos, radius, radius)
            painter.setPen(QPen(QColor("#0d1014") if pressed else color))
            painter.setFont(QFont("Sans", 10, QFont.Weight.Bold))
            painter.drawText(QRectF(pos.x() - radius, pos.y() - radius,
                                    radius * 2, radius * 2),
                             Qt.AlignmentFlag.AlignCenter, letter)

    def _draw_xbox_center(self, painter: QPainter, buttons: set[str],
                          led: QColor) -> None:
        guide = QPointF(220.0, 120.0)
        pressed = "ps" in buttons
        # Anillo exterior iluminado (LED del mando).
        ring = QColor(led)
        ring.setAlpha(190)
        painter.setPen(QPen(ring, 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(guide, 17.5, 17.5)
        grad = QRadialGradient(guide.x() - 3.0, guide.y() - 3.0, 16.0)
        if pressed:
            grad.setColorAt(0.0, QColor("#dfffe7"))
            grad.setColorAt(0.35, QColor("#86e39a"))
            grad.setColorAt(1.0, QColor("#107c10"))
        else:
            grad.setColorAt(0.0, QColor("#3a3f47"))
            grad.setColorAt(1.0, QColor("#16181d"))
        painter.setPen(QPen(QColor("#6a707a"), 1.2))
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(guide, 15.0, 15.0)
        painter.setPen(QPen(QColor("#ffffff") if pressed
                            else QColor("#f2f2f2"), 2.4,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Logo Xbox (X).
        logo = QPainterPath()
        logo.moveTo(guide.x() - 6.5, guide.y() - 6.0)
        logo.cubicTo(guide.x() - 3.0, guide.y() - 3.5,
                      guide.x() + 3.0, guide.y() + 3.5,
                      guide.x() + 6.5, guide.y() + 6.0)
        logo.moveTo(guide.x() + 6.5, guide.y() - 6.0)
        logo.cubicTo(guide.x() + 3.0, guide.y() - 3.5,
                      guide.x() - 3.0, guide.y() + 3.5,
                      guide.x() - 6.5, guide.y() + 6.0)
        painter.drawPath(logo)

        # View / Menu (dos botones pequeños).
        for name, pos, icon in (("share", QPointF(194.0, 150.0), "view"),
                                ("options", QPointF(246.0, 150.0), "menu")):
            on = name in buttons
            painter.setPen(QPen(self.COL_ACCENT if on
                                else QColor("#707782"), 1.0))
            painter.setBrush(QBrush(QColor("#2a3242") if on
                                    else QColor("#1a1d22")))
            painter.drawEllipse(pos, 7.0, 5.5)
            painter.setPen(QPen(QColor("#101216") if on else QColor("#cfd3da"), 1.0))
            if icon == "view":
                painter.drawRect(QRectF(pos.x() - 3.0, pos.y() - 2.0, 3.2, 3.2))
                painter.drawRect(QRectF(pos.x() - 1.2, pos.y() - 0.8, 3.2, 3.2))
            else:
                for dy in (-1.8, 0.0, 1.8):
                    painter.drawLine(QPointF(pos.x() - 2.6, pos.y() + dy),
                                     QPointF(pos.x() + 2.6, pos.y() + dy))

    def _draw_triggers_l2_r2(self, painter: QPainter,
                            buttons: set[str]) -> None:
        for side, val, active in (
            ("l2", self._state.l2, "l2" in buttons),
            ("r2", self._state.r2, "r2" in buttons),
        ):
            ratio = max(0.0, min(1.0, val / 255.0))
            is_l = side == "l2"

            path = QPainterPath()
            if is_l:
                path.moveTo(102.0, 26.0)
                path.cubicTo(116.0, 26.0, 134.0, 31.0, 138.0, 36.0)
                path.lineTo(138.0, 48.0)
                path.cubicTo(134.0, 44.0, 114.0, 41.0, 102.0, 41.0)
                path.cubicTo(92.0, 41.0, 84.0, 44.0, 80.0, 48.0)
                path.lineTo(80.0, 38.0)
                path.cubicTo(84.0, 31.0, 92.0, 26.0, 102.0, 26.0)
            else:
                path.moveTo(338.0, 26.0)
                path.cubicTo(324.0, 26.0, 306.0, 31.0, 302.0, 36.0)
                path.lineTo(302.0, 48.0)
                path.cubicTo(306.0, 44.0, 326.0, 41.0, 338.0, 41.0)
                path.cubicTo(348.0, 41.0, 356.0, 44.0, 360.0, 48.0)
                path.lineTo(360.0, 38.0)
                path.cubicTo(356.0, 31.0, 348.0, 26.0, 338.0, 26.0)
            path.closeSubpath()

            grad = QLinearGradient(0.0, 26.0, 0.0, 48.0)
            grad.setColorAt(0.0, QColor("#323742"))
            grad.setColorAt(0.3, QColor("#22252c"))
            grad.setColorAt(1.0, QColor("#121418"))

            painter.setPen(QPen(self.COL_BORDER_SOFT, 1.2))
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)

            if is_l:
                bar_rect = QRectF(88.0, 28.0, 28.0, 3.5)
            else:
                bar_rect = QRectF(324.0, 28.0, 28.0, 3.5)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor("#181a20")))
            painter.drawRoundedRect(bar_rect, 1.5, 1.5)

            if ratio > 0.0:
                fill_w = max(2.5, bar_rect.width() * ratio)
                fill_rect = QRectF(
                    bar_rect.x() if is_l else bar_rect.right() - fill_w,
                    bar_rect.y(),
                    fill_w,
                    bar_rect.height(),
                )
                painter.setBrush(QBrush(self.COL_ACCENT if active
                                        else QColor("#546175")))
                painter.drawRoundedRect(fill_rect, 1.5, 1.5)

    def _draw_bumpers_l1_r1(self, painter: QPainter,
                           buttons: set[str]) -> None:
        for side, active in (("l1", "l1" in buttons), ("r1", "r1" in buttons)):
            is_l = side == "l1"
            path = QPainterPath()
            if is_l:
                path.moveTo(82.0, 52.0)
                path.cubicTo(88.0, 33.0, 110.0, 30.0, 142.0, 33.0)
                path.lineTo(142.0, 44.0)
                path.cubicTo(116.0, 42.0, 96.0, 45.0, 86.0, 58.0)
                path.closeSubpath()
            else:
                path.moveTo(358.0, 52.0)
                path.cubicTo(352.0, 33.0, 330.0, 30.0, 298.0, 33.0)
                path.lineTo(298.0, 44.0)
                path.cubicTo(324.0, 42.0, 344.0, 45.0, 354.0, 58.0)
                path.closeSubpath()

            grad = QLinearGradient(0.0, 30.0, 0.0, 58.0)
            if active:
                grad.setColorAt(0.0, self.COL_ACCENT.lighter(130))
                grad.setColorAt(1.0, self.COL_ACCENT.darker(120))
            else:
                grad.setColorAt(0.0, QColor("#444b58"))
                grad.setColorAt(0.4, QColor("#2b3039"))
                grad.setColorAt(1.0, QColor("#1a1d23"))

            painter.setPen(QPen(QColor("#4e5666") if active
                                else self.COL_BORDER_SOFT, 1.2))
            painter.setBrush(QBrush(grad))
            painter.drawPath(path)

            painter.setFont(QFont("Sans Serif", 6, QFont.Weight.Bold))
            painter.setPen(QColor("#ffffff") if active
                           else QColor("#7a8394"))
            label_rect = (QRectF(98.0, 34.0, 24.0, 10.0) if is_l
                          else QRectF(318.0, 34.0, 24.0, 10.0))
            painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter,
                             "L1" if is_l else "R1")

    def _draw_body_shell(self, painter: QPainter) -> None:
        # Silueta tipo DualShock 4: cuerpo ancho con hombros redondeados y
        # dos empunaduras gruesas que bajan casi verticales.
        p = QPainterPath()
        p.moveTo(118.0, 38.0)
        p.cubicTo(155.0, 31.0, 285.0, 31.0, 322.0, 38.0)
        p.cubicTo(352.0, 43.0, 376.0, 58.0, 386.0, 84.0)
        p.cubicTo(396.0, 110.0, 400.0, 150.0, 396.0, 182.0)
        p.cubicTo(393.0, 214.0, 390.0, 242.0, 376.0, 258.0)
        p.cubicTo(362.0, 274.0, 336.0, 274.0, 322.0, 256.0)
        p.cubicTo(310.0, 240.0, 304.0, 218.0, 286.0, 209.0)
        p.cubicTo(266.0, 200.0, 244.0, 196.0, 220.0, 196.0)
        p.cubicTo(196.0, 196.0, 174.0, 200.0, 154.0, 209.0)
        p.cubicTo(136.0, 218.0, 130.0, 240.0, 118.0, 256.0)
        p.cubicTo(104.0, 274.0, 78.0, 274.0, 64.0, 258.0)
        p.cubicTo(50.0, 242.0, 47.0, 214.0, 44.0, 182.0)
        p.cubicTo(40.0, 150.0, 44.0, 110.0, 54.0, 84.0)
        p.cubicTo(64.0, 58.0, 88.0, 43.0, 118.0, 38.0)
        p.closeSubpath()

        grad = QLinearGradient(220.0, 31.0, 220.0, 274.0)
        grad.setColorAt(0.0, self.COL_BODY_HIGHLIGHT)
        grad.setColorAt(0.18, QColor("#272b35"))
        grad.setColorAt(0.5, self.COL_BODY_BASE)
        grad.setColorAt(0.85, QColor("#181a20"))
        grad.setColorAt(1.0, self.COL_BODY_DARK)

        painter.setPen(QPen(self.COL_BORDER_SHARP, 1.8,
                            Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(QBrush(grad))
        painter.drawPath(p)

        p_inset = QPainterPath()
        p_inset.moveTo(118.0, 39.5)
        p_inset.cubicTo(155.0, 32.5, 285.0, 32.5, 322.0, 39.5)
        p_inset.cubicTo(350.0, 44.5, 372.0, 59.0, 382.0, 84.0)
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(p_inset)

        seam_pen = QPen(QColor("#111317"), 1.8)
        seam_hl = QPen(QColor(255, 255, 255, 12), 1.0)

        for side in (-1, 1):
            s_path = QPainterPath()
            cx_start = 220.0 + side * 150.0
            cx_mid = 220.0 + side * 140.0
            cx_end = 220.0 + side * 116.0
            s_path.moveTo(cx_start, 148.0)
            s_path.cubicTo(cx_start - side * 6, 188.0, cx_mid, 224.0,
                           cx_end, 246.0)
            painter.setPen(seam_pen)
            painter.drawPath(s_path)
            painter.setPen(seam_hl)
            painter.drawPath(s_path)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#111317")))
        spk_points = [
            (210, 129), (215, 129), (220, 129), (225, 129), (230, 129),
            (212.5, 132), (217.5, 132), (222.5, 132), (227.5, 132),
            (215, 135), (220, 135), (225, 135),
        ]
        for sx, sy in spk_points:
            painter.drawEllipse(QPointF(sx, sy), 0.9, 0.9)

    def _draw_light_bar(self, painter: QPainter, led: QColor) -> None:
        bar_rect = QRectF(168.0, 39.0, 104.0, 7.5)
        path = QPainterPath()
        path.addRoundedRect(bar_rect, 3.5, 3.5)

        glow_outer = QColor(led)
        glow_outer.setAlpha(60)
        painter.setPen(QPen(glow_outer, 8.0, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        grad = QLinearGradient(168.0, 39.0, 272.0, 39.0)
        c_core = QColor(led)
        c_edge = QColor(led).darker(115)
        grad.setColorAt(0.0, c_edge)
        grad.setColorAt(0.2, c_core)
        grad.setColorAt(0.5, QColor(255, 255, 255, 245))
        grad.setColorAt(0.8, c_core)
        grad.setColorAt(1.0, c_edge)

        painter.setPen(QPen(QColor(led).lighter(120), 1.2))
        painter.setBrush(QBrush(grad))
        painter.drawPath(path)

        spec = QColor(255, 255, 255, 180)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(spec))
        painter.drawRoundedRect(QRectF(176.0, 40.0, 88.0, 2.0), 1.0, 1.0)

    def _draw_touchpad(self, painter: QPainter, buttons: set[str]) -> None:
        pressed = "touchpad" in buttons
        tp_rect = QRectF(150.0, 52.0, 140.0, 64.0)

        path = QPainterPath()
        path.moveTo(tp_rect.left() + 6.0, tp_rect.top())
        path.lineTo(tp_rect.right() - 6.0, tp_rect.top())
        path.quadTo(tp_rect.right(), tp_rect.top(), tp_rect.right(),
                    tp_rect.top() + 6.0)
        path.lineTo(tp_rect.right() - 1.0, tp_rect.bottom() - 10.0)
        path.cubicTo(
            tp_rect.right() - 16.0,
            tp_rect.bottom() + 1.5,
            tp_rect.right() - 38.0,
            tp_rect.bottom() + 2.5,
            tp_rect.center().x(),
            tp_rect.bottom() + 2.5,
        )
        path.cubicTo(
            tp_rect.left() + 38.0,
            tp_rect.bottom() + 2.5,
            tp_rect.left() + 16.0,
            tp_rect.bottom() + 1.5,
            tp_rect.left() + 1.0,
            tp_rect.bottom() - 10.0,
        )
        path.lineTo(tp_rect.left(), tp_rect.top() + 6.0)
        path.quadTo(tp_rect.left(), tp_rect.top(), tp_rect.left() + 6.0,
                    tp_rect.top())
        path.closeSubpath()

        painter.setPen(QPen(QColor("#101216"), 3.5))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        tp_grad = QLinearGradient(0.0, tp_rect.top(), 0.0, tp_rect.bottom())
        if pressed:
            tp_grad.setColorAt(0.0, QColor("#464e5d"))
            tp_grad.setColorAt(1.0, QColor("#2a2f3a"))
        else:
            tp_grad.setColorAt(0.0, QColor("#2b2f38"))
            tp_grad.setColorAt(0.2, QColor("#21242a"))
            tp_grad.setColorAt(1.0, QColor("#181a1f"))

        painter.setPen(QPen(self.COL_ACCENT if pressed else QColor("#444c5a"),
                            1.2))
        painter.setBrush(QBrush(tp_grad))
        painter.drawPath(path)

        painter.setPen(QPen(QColor(255, 255, 255, 25), 1.0))
        painter.drawLine(
            QPointF(tp_rect.left() + 8.0, tp_rect.top() + 1.5),
            QPointF(tp_rect.right() - 8.0, tp_rect.top() + 1.5),
        )

    def _draw_share_options_ps(self, painter: QPainter,
                              buttons: set[str]) -> None:
        share_active = "share" in buttons
        share_rect = QRectF(130.0, 72.0, 11.0, 20.0)
        self._draw_pill_button(painter, share_rect, share_active, "share")

        options_active = "options" in buttons
        options_rect = QRectF(299.0, 72.0, 11.0, 20.0)
        self._draw_pill_button(painter, options_rect, options_active,
                               "options")

        ps_active = "ps" in buttons
        ps_center = QPointF(220.0, 152.0)
        ps_r = 11.0

        painter.setPen(QPen(QColor("#111317"), 1.8))
        painter.setBrush(QBrush(QColor("#131519")))
        painter.drawEllipse(ps_center, ps_r + 1.2, ps_r + 1.2)

        ps_grad = QLinearGradient(ps_center.x(), ps_center.y() - ps_r,
                                  ps_center.x(), ps_center.y() + ps_r)
        if ps_active:
            ps_grad.setColorAt(0.0, self.COL_ACCENT.lighter(120))
            ps_grad.setColorAt(1.0, self.COL_ACCENT.darker(110))
        else:
            ps_grad.setColorAt(0.0, QColor("#353a47"))
            ps_grad.setColorAt(0.5, QColor("#22252d"))
            ps_grad.setColorAt(1.0, QColor("#181a20"))

        painter.setPen(QPen(self.COL_ACCENT if ps_active
                            else QColor("#444c5a"), 1.1))
        painter.setBrush(QBrush(ps_grad))
        painter.drawEllipse(ps_center, ps_r, ps_r)

        # "PS" legible en el centro.
        font = QFont("Sans Serif")
        font.setPixelSize(10)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QPen(QColor("#000000") if ps_active
                            else QColor("#ffffff")))
        painter.drawText(QRectF(ps_center.x() - ps_r, ps_center.y() - ps_r,
                                ps_r * 2.0, ps_r * 2.0),
                         Qt.AlignmentFlag.AlignCenter, "PS")

    def _draw_pill_button(self, painter: QPainter, rect: QRectF, active: bool,
                          kind: str) -> None:
        pozo = QRectF(rect.x() - 1.0, rect.y() - 1.0, rect.width() + 2.0,
                      rect.height() + 2.0)
        painter.setPen(QPen(QColor("#111317"), 1.2))
        painter.setBrush(QBrush(QColor("#14161a")))
        painter.drawRoundedRect(pozo, 6.0, 6.0)

        grad = QLinearGradient(rect.x(), rect.y(), rect.x(), rect.bottom())
        if active:
            grad.setColorAt(0.0, self.COL_ACCENT)
            grad.setColorAt(1.0, self.COL_ACCENT.darker(130))
        else:
            grad.setColorAt(0.0, QColor("#363c48"))
            grad.setColorAt(1.0, QColor("#1e2127"))

        painter.setPen(QPen(self.COL_ACCENT if active
                            else QColor("#4c5464"), 1.1))
        painter.setBrush(QBrush(grad))
        painter.drawRoundedRect(rect, 5.0, 5.0)

        # Icono minimo, como en el DualShock 4 real.
        ink = QColor("#0d1014") if active else QColor("#9aa4b5")
        painter.setPen(QPen(ink, 1.0, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        cx = rect.center().x()
        cy = rect.center().y()
        if kind == "share":
            for dy in (-3.2, 0.0, 3.2):
                painter.drawLine(QPointF(cx - 2.2, cy + dy),
                                 QPointF(cx + 2.2, cy + dy))
        else:
            painter.drawLine(QPointF(cx - 2.4, cy - 3.4),
                             QPointF(cx + 2.4, cy - 3.4))
            painter.drawLine(QPointF(cx - 2.4, cy + 3.4),
                             QPointF(cx + 2.4, cy + 3.4))

    def _draw_dpad(self, painter: QPainter, buttons: set[str],
                   hat: tuple[int, int]) -> None:
        hx, hy = hat
        cx, cy = 112.0, 130.0
        arm_w = 16.0
        arm_len = 19.0
        gap = 5.0

        up_active = hy == -1
        down_active = hy == 1
        left_active = hx == -1
        right_active = hx == 1

        arms = [
            (QRectF(cx - arm_w * 0.5, cy - gap - arm_len, arm_w, arm_len),
             up_active, "up"),
            (QRectF(cx - arm_w * 0.5, cy + gap, arm_w, arm_len),
             down_active, "down"),
            (QRectF(cx - gap - arm_len, cy - arm_w * 0.5, arm_len, arm_w),
             left_active, "left"),
            (QRectF(cx + gap, cy - arm_w * 0.5, arm_len, arm_w),
             right_active, "right"),
        ]

        for rect, active, direction in arms:
            p = QPainterPath()
            p.addRoundedRect(rect, 3.2, 3.2)

            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            if active:
                grad.setColorAt(0.0, self.COL_ACCENT)
                grad.setColorAt(1.0, self.COL_ACCENT.darker(130))
            else:
                grad.setColorAt(0.0, QColor("#353a47"))
                grad.setColorAt(0.5, QColor("#242831"))
                grad.setColorAt(1.0, QColor("#181a20"))

            painter.setPen(QPen(self.COL_ACCENT if active
                                else QColor("#444d5c"), 1.2))
            painter.setBrush(QBrush(grad))
            painter.drawPath(p)

            chev = QPainterPath()
            if direction == "up":
                chev.moveTo(rect.center().x() - 3.5, rect.center().y() + 1.2)
                chev.lineTo(rect.center().x(), rect.center().y() - 2.5)
                chev.lineTo(rect.center().x() + 3.5, rect.center().y() + 1.2)
            elif direction == "down":
                chev.moveTo(rect.center().x() - 3.5, rect.center().y() - 1.2)
                chev.lineTo(rect.center().x(), rect.center().y() + 2.5)
                chev.lineTo(rect.center().x() + 3.5, rect.center().y() - 1.2)
            elif direction == "left":
                chev.moveTo(rect.center().x() + 1.2, rect.center().y() - 3.5)
                chev.lineTo(rect.center().x() - 2.5, rect.center().y())
                chev.lineTo(rect.center().x() + 1.2, rect.center().y() + 3.5)
            else:
                chev.moveTo(rect.center().x() - 1.2, rect.center().y() - 3.5)
                chev.lineTo(rect.center().x() + 2.5, rect.center().y())
                chev.lineTo(rect.center().x() - 1.2, rect.center().y() + 3.5)

            painter.setPen(
                QPen(
                    QColor("#ffffff") if active else QColor("#545d6e"),
                    1.7,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(chev)

        painter.setPen(QPen(QColor("#1a1d24"), 1.2))
        painter.setBrush(QBrush(QColor("#1e2229")))
        painter.drawRoundedRect(
            QRectF(cx - gap + 0.3, cy - gap + 0.3, gap * 2.0 - 0.6,
                   gap * 2.0 - 0.6), 1.5, 1.5)

    def _draw_face_buttons(self, painter: QPainter,
                           buttons: set[str]) -> None:
        cx, cy = 328.0, 130.0
        dist = 23.0
        radius = 12.0

        specs = [
            ("triangle", QPointF(cx, cy - dist), self.COL_TRIANGLE),
            ("circle", QPointF(cx + dist, cy), self.COL_CIRCLE),
            ("cross", QPointF(cx, cy + dist), self.COL_CROSS),
            ("square", QPointF(cx - dist, cy), self.COL_SQUARE),
        ]

        for name, pos, symbol_col in specs:
            pressed = name in buttons

            painter.setPen(QPen(QColor("#101216"), 1.3))
            painter.setBrush(QBrush(QColor("#121418")))
            painter.drawEllipse(pos, radius + 0.8, radius + 0.8)

            grad = QRadialGradient(pos.x() - 2.0, pos.y() - 2.0,
                                   radius * 1.2)
            if pressed:
                grad.setColorAt(0.0, symbol_col)
                grad.setColorAt(1.0, symbol_col.darker(150))
            else:
                grad.setColorAt(0.0, QColor("#3c4252"))
                grad.setColorAt(0.4, QColor("#22262f"))
                grad.setColorAt(1.0, QColor("#16181e"))

            painter.setPen(QPen(symbol_col if pressed
                                else QColor("#4c5466"), 1.1))
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(pos, radius, radius)

            if not pressed:
                hl_rect = QRectF(pos.x() - radius + 1.2,
                                 pos.y() - radius + 1.2,
                                 radius * 2.0 - 2.4, radius * 2.0 - 2.4)
                painter.setPen(QPen(QColor(255, 255, 255, 22), 0.8))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawArc(hl_rect, 45 * 16, 180 * 16)

            glyph_col = QColor("#0d1014") if pressed else symbol_col
            self._draw_symbol(painter, name, pos, glyph_col)

    def _draw_symbol(self, painter: QPainter, name: str, pos: QPointF,
                     color: QColor) -> None:
        painter.save()
        painter.setPen(QPen(color, 2.2, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if name == "triangle":
            r = 5.8
            p = QPainterPath()
            p.moveTo(pos.x(), pos.y() - r)
            p.lineTo(pos.x() + r * 0.95, pos.y() + r * 0.7)
            p.lineTo(pos.x() - r * 0.95, pos.y() + r * 0.7)
            p.closeSubpath()
            painter.drawPath(p)
        elif name == "circle":
            painter.drawEllipse(pos, 5.2, 5.2)
        elif name == "cross":
            d = 4.4
            painter.drawLine(QPointF(pos.x() - d, pos.y() - d),
                             QPointF(pos.x() + d, pos.y() + d))
            painter.drawLine(QPointF(pos.x() + d, pos.y() - d),
                             QPointF(pos.x() - d, pos.y() + d))
        elif name == "square":
            s = 4.6
            painter.drawRect(QRectF(pos.x() - s, pos.y() - s, s * 2.0,
                                    s * 2.0))

        painter.restore()

    def _draw_analog_stick(self, painter: QPainter, center: QPointF,
                          raw_x: int, raw_y: int, pressed: bool) -> None:
        well_r = 24.0
        cap_r = 16.0
        max_offset = 8.0

        painter.setPen(QPen(QColor("#111317"), 1.8))
        well_grad = QRadialGradient(center, well_r)
        well_grad.setColorAt(0.0, QColor("#0c0e12"))
        well_grad.setColorAt(0.7, QColor("#181a20"))
        well_grad.setColorAt(1.0, QColor("#2d333f"))
        painter.setBrush(QBrush(well_grad))
        painter.drawEllipse(center, well_r, well_r)

        nx = (max(0, min(255, raw_x)) - 128.0) / 127.0
        ny = (max(0, min(255, raw_y)) - 128.0) / 127.0
        mag = math.hypot(nx, ny)
        if mag > 1.0:
            nx /= mag
            ny /= mag

        dx = nx * max_offset
        dy = ny * max_offset
        cap_center = QPointF(center.x() + dx, center.y() + dy)

        painter.setPen(QPen(QColor("#121418"), 8.5, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawLine(center, cap_center)
        painter.setPen(QPen(QColor("#2d333f"), 6.5, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawLine(center, cap_center)

        cap_grad = QRadialGradient(cap_center.x() - 3.0,
                                   cap_center.y() - 3.0, cap_r * 1.3)
        if pressed:
            cap_grad.setColorAt(0.0, self.COL_ACCENT.lighter(130))
            cap_grad.setColorAt(1.0, self.COL_ACCENT.darker(120))
        else:
            cap_grad.setColorAt(0.0, QColor("#3f4553"))
            cap_grad.setColorAt(0.4, QColor("#22252c"))
            cap_grad.setColorAt(1.0, QColor("#121418"))

        painter.setPen(QPen(self.COL_ACCENT if pressed
                            else QColor("#464e5d"), 1.3))
        painter.setBrush(QBrush(cap_grad))
        painter.drawEllipse(cap_center, cap_r, cap_r)

        painter.setPen(QPen(QColor("#14161a"), 1.1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(cap_center, cap_r - 1.8, cap_r - 1.8)

        inner_grad = QRadialGradient(cap_center, cap_r * 0.6)
        inner_grad.setColorAt(0.0, QColor("#111317"))
        inner_grad.setColorAt(1.0, QColor("#21252d"))
        painter.setPen(QPen(QColor("#2b303b"), 1.1))
        painter.setBrush(QBrush(inner_grad))
        painter.drawEllipse(cap_center, cap_r * 0.6, cap_r * 0.6)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#353a47")))
        dot_r = 1.0
        dist_dot = cap_r * 0.78
        for angle in (0, 90, 180, 270):
            rad = math.radians(angle)
            px = cap_center.x() + dist_dot * math.cos(rad)
            py = cap_center.y() + dist_dot * math.sin(rad)
            painter.drawEllipse(QPointF(px, py), dot_r, dot_r)
