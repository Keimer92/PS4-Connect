"""Ventana principal de PSX Connect (PySide6)."""

from __future__ import annotations

import math
import subprocess
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPolygonF
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import (bluetooth, config, diagnostics, i18n, pads, service, singleton,
               theme, wiimote, xbox)
from .controller_view import (
    ControllerState,
    ControllerView,
    GamepadReader,
    RumblePlayer,
    drift_offsets,
    should_activate_tab,
)
from .graphs import LineGraph
from .inputdev import working_controller_mac

PRESETS = [
    ("color_blue", "0000FF"),
    ("color_red", "FF0000"),
    ("color_green", "00FF00"),
    ("color_white", "FFFFFF"),
    ("color_cyan", "00FFFF"),
    ("color_magenta", "FF00FF"),
    ("color_orange", "FF6000"),
    ("color_purple", "8000FF"),
]

DRIFT_THRESHOLD = 8.0

# Nombre del socket local para activar la ventana ya abierta.
ACTIVATION_SOCKET = "psx-connect-gui"

# Presets de motores: (clave i18n, motor izquierdo, derecho, milisegundos).
MOTOR_PRESETS = [
    ("motors_preset_soft", 70, 70, 700),
    ("motors_preset_medium", 140, 140, 800),
    ("motors_preset_strong", 255, 255, 1000),
    ("motors_preset_pulse", 220, 220, 180),
]

# Botones del mando que cuenta la tarjeta "Botones".
ALL_BUTTONS = {
    "cross", "circle", "square", "triangle",
    "l1", "r1", "l2", "r2", "share", "options",
    "l3", "r3", "ps", "touchpad", "up", "down", "left", "right",
}

# Botones del Wiimote que expone hid-wiimote por evdev.
WII_BUTTONS = {
    "a", "b", "one", "two", "home", "plus", "minus",
    "up", "down", "left", "right",
}


class CommandWorker(QThread):
    """Ejecuta un comando sin bloquear la interfaz."""

    done = Signal(int, str)

    def __init__(self, args: list[str], parent=None):
        super().__init__(parent)
        self.args = args
        self._proc: subprocess.Popen | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            proc.terminate()

    def run(self) -> None:  # pragma: no cover - depende del sistema
        try:
            self._proc = subprocess.Popen(
                self.args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True)
            out, err = self._proc.communicate(timeout=300)
            if self._cancelled:
                return
            self.done.emit(self._proc.returncode,
                           ((out or "") + (err or "")).strip())
        except subprocess.TimeoutExpired:
            self.cancel()
            if not self._cancelled:
                self.done.emit(1, "Tiempo de espera agotado")
        except (subprocess.SubprocessError, OSError) as exc:
            if not self._cancelled:
                self.done.emit(1, f"No se pudo ejecutar: {exc}")


class FunctionWorker(QThread):
    """Ejecuta una funcion lenta (diagnostico) fuera del hilo de la GUI."""

    done = Signal(object)

    def __init__(self, func, parent=None):
        super().__init__(parent)
        self.func = func
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:  # pragma: no cover - depende del sistema
        try:
            result = self.func()
        except Exception as exc:  # se muestra en el dialogo de resultado
            result = exc
        if not self._cancelled:
            self.done.emit(result)


def _app_icon() -> QIcon:
    """Icono de la aplicacion (logo PSX) con respaldo del tema."""
    icon = QIcon.fromTheme("psx-connect")
    if icon.isNull():
        icon = QIcon.fromTheme("input-gaming")
    return icon


def _swatch(color: str, size: int = 22) -> QLabel:
    label = QLabel()
    label.setFixedSize(size, size)
    label.setStyleSheet(
        f"background: #{color}; border: 1px solid {theme.BORDER};"
        " border-radius: 5px;")
    return label


def _set_chip(label: QLabel, ok: bool) -> None:
    """Colorea un chip de estado sin depender de objectName dinamico."""
    background = theme.CHIP_OK_BG if ok else theme.CHIP_OFF_BG
    foreground = theme.CHIP_OK_FG if ok else theme.CHIP_OFF_FG
    label.setStyleSheet(
        f"background: {background}; color: {foreground};"
        " border-radius: 12px; padding: 5px 12px; font-weight: 600;")


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 14, 16, 14)
    layout.setSpacing(8)
    return frame, layout


def _card_title(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("cardTitle")
    return label


def _metric_card(title: str) -> tuple[QFrame, QLabel, QVBoxLayout]:
    frame, layout = _card()
    layout.addWidget(_card_title(title))
    value = QLabel("—")
    value.setObjectName("metricValue")
    layout.addWidget(value)
    return frame, value, layout


class BatteryIndicator(QWidget):
    """Icono de bateria dibujado, con porcentaje y rayo al cargar."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._percent = -1
        self._status = "unknown"
        self.setMinimumSize(150, 34)
        self.setMaximumHeight(34)

    def set_battery(self, percent: int, status: str) -> None:
        if (percent, status) != (self._percent, self._status):
            self._percent = percent
            self._status = status
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        x, y, w, h = 2.0, 7.0, 50.0, 20.0
        painter.setPen(QPen(QColor(theme.BORDER), 2))
        painter.setBrush(QColor(theme.CARD))
        painter.drawRoundedRect(QRectF(x, y, w, h), 5, 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BORDER))
        painter.drawRoundedRect(QRectF(x + w + 2, y + h / 2 - 4, 4, 8), 2, 2)

        percent = self._percent
        if percent >= 0:
            if self._status in ("charging", "full"):
                color = theme.ACCENT
            elif percent <= 20:
                color = theme.RED
            elif percent <= 50:
                color = theme.AMBER
            else:
                color = theme.GREEN
            width = max(0.0, (w - 8) * min(100, percent) / 100.0)
            if width > 0:
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(
                    QRectF(x + 4, y + 4, width, h - 8), 2, 2)
            if self._status == "charging":
                bolt = [
                    QPointF(x + w * 0.54, y + 4),
                    QPointF(x + w * 0.40, y + h * 0.56),
                    QPointF(x + w * 0.51, y + h * 0.56),
                    QPointF(x + w * 0.46, y + h - 4),
                    QPointF(x + w * 0.64, y + h * 0.42),
                    QPointF(x + w * 0.53, y + h * 0.42),
                ]
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.CARD))
                painter.drawPolygon(QPolygonF(bolt))

        text = f"{percent}%" if percent >= 0 else "—"
        font = QFont()
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT))
        painter.drawText(QRectF(62, 0, 84, 34),
                         Qt.AlignmentFlag.AlignVCenter
                         | Qt.AlignmentFlag.AlignLeft, text)


def _battery_text(status: str) -> str:
    return {
        "charging": i18n.tr("battery_charging"),
        "discharging": i18n.tr("battery_discharging"),
        "full": i18n.tr("battery_full"),
    }.get(status, i18n.tr("battery_unknown"))


class BusyDialog(QDialog):
    """Aviso modal con barra indeterminada mientras corre una accion."""

    def __init__(self, parent: QWidget | None, text: str) -> None:
        super().__init__(parent)
        self.setWindowTitle("PSX Connect")
        self.setModal(True)
        self.setMinimumWidth(360)
        self.setObjectName("sheet")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)
        title = QLabel(text)
        title.setObjectName("padTitle")
        layout.addWidget(title)
        bar = QProgressBar()
        bar.setObjectName("gauge")
        bar.setRange(0, 0)
        bar.setTextVisible(False)
        layout.addWidget(bar)
        cancel = QPushButton(i18n.tr("cancel"))
        cancel.clicked.connect(self.reject)
        layout.addWidget(cancel, alignment=Qt.AlignmentFlag.AlignRight)


class ResultDialog(QDialog):
    """Resultado de una accion: filas clave/valor y un cuerpo opcional."""

    def __init__(self, parent: QWidget | None, title: str, ok: bool,
                 rows: list[tuple[str, str, bool | None]] | None = None,
                 body: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setObjectName("sheet")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("padTitle")
        head.addWidget(label)
        head.addStretch(1)
        chip = QLabel(i18n.tr("result_ok") if ok else i18n.tr("result_problem"))
        _set_chip(chip, ok)
        head.addWidget(chip)
        layout.addLayout(head)

        if rows:
            card, card_layout = _card()
            grid = QGridLayout()
            grid.setHorizontalSpacing(18)
            grid.setVerticalSpacing(8)
            grid.setColumnStretch(1, 1)
            for index, (key, value, state) in enumerate(rows):
                name = QLabel(key)
                name.setObjectName("muted")
                grid.addWidget(name, index, 0)
                text = QLabel(value)
                text.setWordWrap(True)
                if state is None:
                    text.setStyleSheet(f"color: {theme.TEXT};")
                else:
                    text.setStyleSheet(
                        f"color: {theme.GREEN if state else theme.RED};"
                        " font-weight: 600;")
                grid.addWidget(text, index, 1)
            card_layout.addLayout(grid)
            layout.addWidget(card)

        if body:
            body_label = QLabel(body)
            body_label.setWordWrap(True)
            body_label.setObjectName("muted")
            body_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(body_label)

        close = QPushButton(i18n.tr("close"))
        close.setObjectName("primary")
        close.clicked.connect(self.accept)
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)


class SilentPadWatcher(QThread):
    """Comprueba en segundo plano si los mandos Xbox envian datos."""

    found = Signal(object)

    def run(self) -> None:  # pragma: no cover - requiere hardware
        try:
            self.found.emit(xbox.silent_pads())
        except Exception:
            self.found.emit([])


class PadTab(QWidget):
    """Pestana de un mando: dibujo, metricas, drift y motores."""

    activity = Signal()

    def __init__(self, mac: str = "", device_path: str = "",
                 layout: str = "ps4", title: str = "", parent=None):
        super().__init__(parent)
        self.mac = mac.upper()
        self.device_path = device_path
        self.layout = layout
        self.title = title
        self.is_xbox = layout == "xbox"
        self.is_wii = layout == "wii"
        self.button_names = WII_BUTTONS if self.is_wii else ALL_BUTTONS
        self._state = ControllerState()
        self._drift_samples: list[ControllerState] = []
        self._drift_active = False
        self._motor_values = (0.0, 0.0)
        self._motor_until = 0.0
        self._tested: set[str] = set()
        self._battery = (-1, "unknown")
        self._connected = False

        self._motor_timer = QTimer(self)
        self._motor_timer.setInterval(50)
        self._motor_timer.timeout.connect(self._motor_tick)

        self._battery_timer = QTimer(self)
        self._battery_timer.setInterval(2000)
        self._battery_timer.timeout.connect(self._battery_tick)
        self._battery_timer.start()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        hero, hero_layout = _card()
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel(self.title or i18n.tr("pad_title"))
        title.setObjectName("padTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.connection_label = QLabel(i18n.tr("pad_waiting"))
        _set_chip(self.connection_label, False)
        head.addWidget(self.connection_label)
        hero_layout.addLayout(head)

        self.silent_label = QLabel(i18n.tr("pad_silent"))
        self.silent_label.setWordWrap(True)
        self.silent_label.setStyleSheet(
            f"color: {theme.AMBER}; font-weight: 600;"
            f" border: 1px solid {theme.AMBER}; border-radius: 8px;"
            " padding: 8px 10px;")
        self.silent_label.hide()
        hero_layout.addWidget(self.silent_label)

        self.view = ControllerView(layout=self.layout)
        self.view.setMinimumHeight(300)
        hero_layout.addWidget(self.view, 1)
        layout.addWidget(hero, 3)

        layout.addLayout(self._metrics_row())
        layout.addLayout(self._bottom_row(), 2)

        self.reader = GamepadReader(mac=self.mac, device_path=self.device_path,
                                    layout=self.layout, parent=self)
        self.reader.state_changed.connect(self._on_state)
        self.reader.connection_changed.connect(self._on_connection)
        self.reader.start()
        self.rumble = (RumblePlayer(self.device_path)
                       if self.is_xbox or self.is_wii else None)

    # -- construccion -----------------------------------------------------
    def _metrics_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)

        buttons_card, self.buttons_value, buttons_layout = _metric_card(
            i18n.tr("buttons_title"))
        self.buttons_value.setText(f"0/{len(self.button_names)}")
        sub = QLabel(i18n.tr("buttons_sub"))
        sub.setObjectName("muted")
        buttons_layout.addWidget(sub)
        buttons_layout.addStretch(1)
        row.addWidget(buttons_card, 1)

        if self.is_wii:
            dpad_card, self.dpad_value, dpad_layout = _metric_card(
                i18n.tr("wii_dpad_title"))
            self.dpad_value.setStyleSheet("font-size: 19px; font-weight: 700;")
            self.dpad_value.setText(i18n.tr("wii_dpad_center"))
            dpad_sub = QLabel(i18n.tr("wii_dpad_sub"))
            dpad_sub.setObjectName("muted")
            dpad_layout.addWidget(dpad_sub)
            dpad_layout.addStretch(1)
            row.addWidget(dpad_card, 1)
        else:
            sticks_card, self.sticks_value, sticks_layout = _metric_card(
                i18n.tr("sticks_title"))
            self.sticks_value.setStyleSheet("font-size: 19px; font-weight: 700;")
            sticks_sub = QLabel(i18n.tr("sticks_sub"))
            sticks_sub.setObjectName("muted")
            sticks_layout.addWidget(sticks_sub)
            sticks_layout.addStretch(1)
            row.addWidget(sticks_card, 1)

            trig_card, self.triggers_value, trig_layout = _metric_card(
                i18n.tr("triggers_title"))
            self.triggers_value.setText("L2 0% R2 0%")
            self.triggers_value.setStyleSheet(
                "font-size: 17px; font-weight: 700;")
            self.l2_bar = QProgressBar()
            self.r2_bar = QProgressBar()
            for bar in (self.l2_bar, self.r2_bar):
                bar.setObjectName("gauge")
                bar.setRange(0, 100)
                bar.setTextVisible(False)
            trig_layout.addLayout(self._bar_row("L2", self.l2_bar))
            trig_layout.addLayout(self._bar_row("R2", self.r2_bar))
            trig_layout.addStretch(1)
            row.addWidget(trig_card, 1)

        bat_card, bat_value, bat_layout = _metric_card(i18n.tr("battery_title"))
        bat_value.hide()
        self.battery_indicator = BatteryIndicator()
        self.battery_status = QLabel(i18n.tr("battery_unknown"))
        self.battery_status.setObjectName("muted")
        bat_layout.addWidget(self.battery_indicator)
        bat_layout.addWidget(self.battery_status)
        bat_layout.addStretch(1)
        row.addWidget(bat_card, 1)
        return row

    @staticmethod
    def _bar_row(text: str, bar: QProgressBar) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(text)
        label.setObjectName("muted")
        label.setFixedWidth(20)
        row.addWidget(label)
        row.addWidget(bar, 1)
        return row

    def _bottom_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        if self.is_wii:
            # El Wiimote no tiene sticks: no hay test de drift.
            row.addWidget(self._motors_card(), 1)
            return row
        row.addWidget(self._drift_card(), 1)
        row.addWidget(self._motors_card(), 1)
        return row

    def _drift_card(self) -> QFrame:
        card, layout = _card()
        layout.addWidget(_card_title(i18n.tr("drift_title")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        self.axis_labels: dict[str, QLabel] = {}
        for col, name in enumerate(("LX", "LY", "RX", "RY")):
            key = name.lower()
            title = QLabel(name)
            title.setObjectName("muted")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value = QLabel("128")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            value.setStyleSheet("font-weight: 700;")
            grid.addWidget(title, 0, col)
            grid.addWidget(value, 1, col)
            self.axis_labels[key] = value
        layout.addLayout(grid)

        self.drift_button = QPushButton(i18n.tr("drift_measure"))
        self.drift_button.clicked.connect(self.start_drift)
        self.drift_result = QLabel(i18n.tr("drift_idle"))
        self.drift_result.setObjectName("muted")
        self.drift_result.setWordWrap(True)
        layout.addWidget(self.drift_button)
        layout.addWidget(self.drift_result)

        self.drift_graph = LineGraph(
            [("LX", QColor("#2563eb")), ("LY", QColor("#12b76a")),
             ("RX", QColor("#f04438")), ("RY", QColor("#f79009"))],
            seconds=8.0, center=128.0, deadzone=float(DRIFT_THRESHOLD))
        layout.addWidget(self.drift_graph, 1)
        return card

    def _motors_card(self) -> QFrame:
        card, layout = _card()
        layout.addWidget(_card_title(i18n.tr("motors_title")))

        presets = QHBoxLayout()
        presets.setSpacing(6)
        for key, left, right, millis in MOTOR_PRESETS:
            button = QPushButton(i18n.tr(key))
            button.setObjectName("preset")
            button.clicked.connect(
                lambda _=False, l=left, r=right, m=millis:
                self.apply_preset(l, r, m))
            presets.addWidget(button)
        double = QPushButton(i18n.tr("motors_preset_double"))
        double.setObjectName("preset")
        double.clicked.connect(self.double_pulse)
        presets.addWidget(double)
        presets.addStretch(1)
        layout.addLayout(presets)

        self.left_slider = QSlider(Qt.Orientation.Horizontal)
        self.left_slider.setRange(0, 255)
        self.left_slider.setValue(180)
        self.right_slider = QSlider(Qt.Orientation.Horizontal)
        self.right_slider.setRange(0, 255)
        self.right_slider.setValue(180)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.addWidget(QLabel(i18n.tr("motors_left")), 0, 0)
        grid.addWidget(self.left_slider, 0, 1)
        grid.addWidget(QLabel(i18n.tr("motors_right")), 1, 0)
        grid.addWidget(self.right_slider, 1, 1)
        layout.addLayout(grid)

        self.rumble_button = QPushButton(i18n.tr("motors_test"))
        self.rumble_button.setObjectName("primary")
        self.rumble_button.clicked.connect(self.test_motors)
        self.motors_result = QLabel("")
        self.motors_result.setObjectName("muted")
        layout.addWidget(self.rumble_button)
        layout.addWidget(self.motors_result)

        self.motor_graph = LineGraph(
            [("L", QColor("#2563eb")), ("R", QColor("#f79009"))],
            seconds=4.0, center=None)
        layout.addWidget(self.motor_graph, 1)
        return card

    # -- eventos ----------------------------------------------------------
    def _on_state(self, state) -> None:
        previous = self._state
        self._state = state
        self.view.set_state(state)

        pressed = set(state.buttons)
        if state.hat[0] > 0:
            pressed.add("right")
        elif state.hat[0] < 0:
            pressed.add("left")
        if state.hat[1] > 0:
            pressed.add("down")
        elif state.hat[1] < 0:
            pressed.add("up")
        if not self.is_wii:
            if state.l2 > 20:
                pressed.add("l2")
            if state.r2 > 20:
                pressed.add("r2")
        new_pressed = pressed - self._tested
        self._tested |= pressed
        self.buttons_value.setText(
            f"{len(self._tested)}/{len(self.button_names)}")

        # Lleva la pestana de este mando al frente cuando se pulsa algo nuevo.
        if should_activate_tab(previous, state):
            self.activity.emit()

        if self.is_wii:
            directions = []
            if state.hat[1] < 0:
                directions.append("↑")
            if state.hat[1] > 0:
                directions.append("↓")
            if state.hat[0] < 0:
                directions.append("←")
            if state.hat[0] > 0:
                directions.append("→")
            self.dpad_value.setText(" ".join(directions)
                                    or i18n.tr("wii_dpad_center"))
            return

        for name, label in self.axis_labels.items():
            label.setText(str(getattr(state, name)))
        left = math.hypot(state.lx - 128, state.ly - 128) / 127.0
        right = math.hypot(state.rx - 128, state.ry - 128) / 127.0
        self.sticks_value.setText(f"L {left:.2f} R {right:.2f}")
        color = theme.RED if max(left, right) > 0.10 else theme.TEXT
        self.sticks_value.setStyleSheet(
            f"color: {color}; font-size: 19px; font-weight: 700;")

        l2 = round(state.l2 / 255 * 100)
        r2 = round(state.r2 / 255 * 100)
        self.triggers_value.setText(f"L2 {l2}% R2 {r2}%")
        self.l2_bar.setValue(l2)
        self.r2_bar.setValue(r2)

        self.drift_graph.add_sample(
            {"LX": state.lx, "LY": state.ly, "RX": state.rx, "RY": state.ry})
        if self._drift_active:
            self._drift_samples.append(state)

    def _on_connection(self, connected: bool) -> None:
        self._connected = connected
        self.connection_label.setText(
            i18n.tr("pad_connected") if connected
            else i18n.tr("pad_waiting"))
        _set_chip(self.connection_label, connected)
        if not connected:
            self.view.set_state(ControllerState())
            if not self.is_wii:
                self.drift_graph.clear()
            self._battery = (-1, "unknown")
            self._update_battery()

    def set_silent(self, silent: bool) -> None:
        """Muestra u oculta el aviso de mando detectado pero sin datos."""
        self.silent_label.setVisible(bool(silent and self.is_xbox))

    def _battery_tick(self) -> None:
        if not self._connected or self.is_xbox:
            return
        if self.is_wii:
            percent = wiimote.battery_percent(self.mac)
            if percent is not None:
                self._battery = (percent, "discharging")
                self._update_battery()
            return
        data = pads.get_battery(self.mac)
        if data is not None:
            self._battery = data
            self._update_battery()

    def _update_battery(self) -> None:
        percent, status = self._battery
        self.battery_indicator.set_battery(percent, status)
        self.battery_status.setText(_battery_text(status))

    def start_drift(self) -> None:
        self._drift_samples = []
        self._drift_active = True
        self.drift_button.setEnabled(False)
        self.drift_result.setStyleSheet("")
        self.drift_result.setText(i18n.tr("drift_measuring"))
        QTimer.singleShot(3000, self.finish_drift)

    def finish_drift(self) -> None:
        self._drift_active = False
        self.drift_button.setEnabled(True)
        offsets = drift_offsets(self._drift_samples)
        if offsets is None:
            self.drift_result.setText(i18n.tr("drift_no_data"))
            return
        detail = ", ".join(f"{key.upper()} {value:+.0f}"
                           for key, value in offsets.items())
        worst = max(abs(value) for value in offsets.values())
        if worst > DRIFT_THRESHOLD:
            self.drift_result.setStyleSheet(f"color: {theme.RED};")
            self.drift_result.setText(i18n.tr("drift_found", detail=detail))
        else:
            self.drift_result.setStyleSheet(f"color: {theme.GREEN};")
            self.drift_result.setText(i18n.tr("drift_ok"))

    def apply_preset(self, left: int, right: int, millis: int) -> None:
        self.left_slider.setValue(left)
        self.right_slider.setValue(right)
        self._send_rumble(left, right, millis)

    def double_pulse(self) -> None:
        self.left_slider.setValue(200)
        self.right_slider.setValue(200)
        self._send_rumble(200, 200, 220)
        QTimer.singleShot(500, lambda: self._send_rumble(200, 200, 220))

    def _send_rumble(self, left: int, right: int, millis: int) -> None:
        if self.rumble is not None:
            if self.is_wii:
                # El Wiimote tiene un solo motor.
                left = right = max(left, right)
            ok = self.rumble.play(left, right, millis)
            QTimer.singleShot(millis + 20, self.rumble.stop)
            self.motors_result.setText(
                i18n.tr("motors_sent") if ok else i18n.tr("motors_failed"))
        else:
            pads.send_command(self.mac, f"rumble {left} {right} {millis}")
            self.motors_result.setText(i18n.tr("motors_sent"))
        self._motor_values = (float(left), float(right))
        self._motor_until = time.monotonic() + millis / 1000.0
        self.motor_graph.add_sample({"L": left, "R": right})
        self._motor_timer.start()

    def test_motors(self) -> None:
        self._send_rumble(self.left_slider.value(), self.right_slider.value(),
                          1000)

    def _motor_tick(self) -> None:
        if time.monotonic() < self._motor_until:
            left, right = self._motor_values
        else:
            left = right = 0.0
            self._motor_timer.stop()
        self.motor_graph.add_sample({"L": left, "R": right})

    def set_led(self, color: QColor | None) -> None:
        self.view.set_led(color)

    def stop(self, wait: bool = True) -> None:
        self._battery_timer.stop()
        self._motor_timer.stop()
        self.reader.stop()
        if wait:
            self.reader.wait(2000)
        if self.rumble is not None:
            self.rumble.close()


class MainWindow(QMainWindow):
    def __init__(self, start_reader: bool = True):
        super().__init__()
        i18n.init()
        self._worker: CommandWorker | None = None
        self._really_quit = False
        self._busy: BusyDialog | None = None
        self._theme_mode = config.load().theme
        self.tray: QSystemTrayIcon | None = None
        self.tray_menu: QMenu | None = None
        self.pad_tabs: dict[str, PadTab] = {}
        self._tab_order: dict[str, int] = {}
        self._next_order = {"ps4": 1, "xbox": 1, "wii": 1}
        self._placeholder: QLabel | None = None
        self._silent_worker: SilentPadWatcher | None = None
        self._silent_paths: set[str] = set()
        self._silent_next = 0.0

        self.setWindowTitle("PSX Connect")
        self.setWindowIcon(_app_icon())
        self.resize(1280, 900)
        self._build_ui()
        self._setup_tray()

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(1000)
        self._sync_timer.timeout.connect(self.sync_tabs)
        self._sync_timer.start()
        self.sync_tabs()
        QTimer.singleShot(0, self.refresh)

    # -- construccion -----------------------------------------------------
    def _build_ui(self, wait_tabs: bool = True) -> None:
        self.teardown_tabs(wait=wait_tabs)

        central = QWidget()
        central.setObjectName("root")
        central.setMinimumHeight(760)

        scroll = QScrollArea()
        scroll.setObjectName("scrollRoot")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(central)
        self.setCentralWidget(scroll)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(20, 18, 20, 14)
        outer.setSpacing(14)

        outer.addWidget(self._header())

        columns = QHBoxLayout()
        columns.setSpacing(14)
        left = QWidget()
        left.setObjectName("root")
        left.setFixedWidth(330)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(14)
        left_layout.addWidget(self._status_card())
        left_layout.addWidget(self._led_card())
        left_layout.addWidget(self._actions_card())
        left_layout.addStretch(1)

        right = QVBoxLayout()
        right.setSpacing(14)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self._placeholder = None
        right.addWidget(self.tabs, 1)

        columns.addWidget(left, 0)
        columns.addLayout(right, 1)
        outer.addLayout(columns, 1)

        self.statusBar().showMessage(i18n.tr("status_ready"))

    def _header(self) -> QWidget:
        box = QWidget()
        box.setObjectName("root")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)

        logo = QLabel()
        logo.setObjectName("appLogo")
        pixmap = _app_icon().pixmap(48, 48)
        if not pixmap.isNull():
            logo.setPixmap(pixmap)
            logo.setFixedSize(48, 48)
            logo.setScaledContents(True)
            row.addWidget(logo)

        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel("PSX Connect")
        title.setObjectName("pageTitle")
        subtitle = QLabel(i18n.tr("app_subtitle"))
        subtitle.setObjectName("subtitle")
        text.addWidget(title)
        text.addWidget(subtitle)
        row.addLayout(text)
        row.addStretch(1)

        self.header_chip = QLabel(i18n.tr("status_disconnected_chip"))
        _set_chip(self.header_chip, False)
        row.addWidget(self.header_chip)

        self.header_battery = BatteryIndicator()
        row.addWidget(self.header_battery)

        row.addWidget(QLabel(i18n.tr("theme") + ":"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItem(i18n.tr("theme_dark"), "dark")
        self.theme_combo.addItem(i18n.tr("theme_light"), "light")
        self.theme_combo.addItem(i18n.tr("theme_system"), "system")
        index = self.theme_combo.findData(self._theme_mode)
        if index >= 0:
            self.theme_combo.setCurrentIndex(index)
        self.theme_combo.currentIndexChanged.connect(self._theme_changed)
        row.addWidget(self.theme_combo)

        row.addWidget(QLabel(i18n.tr("language") + ":"))
        self.language_combo = QComboBox()
        self.language_combo.addItem("Español", "es")
        self.language_combo.addItem("English", "en")
        index = self.language_combo.findData(i18n.LANG)
        if index >= 0:
            self.language_combo.setCurrentIndex(index)
        self.language_combo.currentIndexChanged.connect(self._language_changed)
        row.addWidget(self.language_combo)
        return box

    def _status_card(self) -> QFrame:
        card, layout = _card()
        layout.addWidget(_card_title(i18n.tr("status_title")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)

        self.service_badge = QLabel()
        self.controller_value = QLabel("-")
        self.input_value = QLabel("-")
        self.userspace_value = QLabel("-")
        self.led_value = QLabel("-")
        self.xbox_value = QLabel("-")
        self.wii_value = QLabel("-")
        self.led_swatch = _swatch("444444", 18)

        rows = [
            (i18n.tr("status_service"), self.service_badge),
            (i18n.tr("status_controller"), self.controller_value),
            (i18n.tr("status_input"), self.input_value),
            (i18n.tr("status_userspace"), self.userspace_value),
            (i18n.tr("status_led"), self._hbox(self.led_swatch, self.led_value)),
            (i18n.tr("status_xbox"), self.xbox_value),
            (i18n.tr("status_wii"), self.wii_value),
        ]
        for i, (label, widget) in enumerate(rows):
            key = QLabel(label)
            key.setObjectName("muted")
            grid.addWidget(key, i, 0)
            if isinstance(widget, QLabel):
                grid.addWidget(widget, i, 1,
                               alignment=Qt.AlignmentFlag.AlignLeft)
            else:
                grid.addWidget(widget, i, 1)
        layout.addLayout(grid)

        refresh = QPushButton(i18n.tr("button_refresh"))
        refresh.clicked.connect(self.refresh)
        layout.addWidget(refresh, alignment=Qt.AlignmentFlag.AlignRight)
        return card

    def _led_card(self) -> QFrame:
        card, layout = _card()
        layout.addWidget(_card_title(i18n.tr("led_title")))
        presets = QHBoxLayout()
        presets.setSpacing(6)
        for key, value in PRESETS:
            button = QPushButton()
            button.setToolTip(i18n.tr(key))
            button.setFixedSize(26, 26)
            button.setStyleSheet(
                f"QPushButton {{ background: #{value}; border: 1px solid"
                f" {theme.BORDER}; border-radius: 6px; }}"
                "QPushButton:hover { border: 2px solid #667085; }")
            button.clicked.connect(lambda _=False, v=value: self.set_led(v))
            presets.addWidget(button)
        presets.addStretch(1)
        layout.addLayout(presets)

        buttons = QHBoxLayout()
        choose = QPushButton(i18n.tr("led_pick"))
        choose.clicked.connect(self.pick_color)
        auto = QPushButton(i18n.tr("led_auto"))
        auto.clicked.connect(lambda: self.set_led("auto"))
        buttons.addWidget(choose)
        buttons.addWidget(auto)
        layout.addLayout(buttons)
        return card

    def _actions_card(self) -> QFrame:
        card, layout = _card()
        layout.addWidget(_card_title(i18n.tr("actions_title")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.action_buttons: list[QPushButton] = []

        actions = [
            (i18n.tr("action_test"), self.action_test, "primary"),
            (i18n.tr("action_diagnose"), self.action_diagnose, ""),
            (i18n.tr("action_uninstall"), self._uninstall, "danger"),
        ]
        for i, (label, callback, style) in enumerate(actions):
            button = QPushButton(label)
            button.setMinimumHeight(34)
            if style:
                button.setObjectName(style)
            button.clicked.connect(callback)
            grid.addWidget(button, i // 2, i % 2)
            self.action_buttons.append(button)
        layout.addLayout(grid)
        return card

    @staticmethod
    def _hbox(*widgets) -> QWidget:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for widget in widgets:
            row.addWidget(widget)
        row.addStretch(1)
        return box

    # -- pestanas de mandos ------------------------------------------------
    def sync_tabs(self) -> None:
        current = pads.list_pads()
        xbox_devices = {f"xbox:{d.path}": d for d in xbox.event_devices()}
        # hid-wiimote no publica la MAC en uniq: se asocian por orden los
        # Wiimotes conectados (BlueZ) con sus entradas evdev del kernel.
        wii_macs = [d.mac for d in bluetooth.connected_wiimotes()]
        wii_devices = {
            f"wii:{mac}": (mac, event)
            for mac, event in zip(sorted(wii_macs),
                                  wiimote.event_devices())
        }
        keys = set(current) | set(xbox_devices) | set(wii_devices)
        for key in list(self.pad_tabs):
            if key in keys:
                continue
            tab = self.pad_tabs.pop(key)
            tab.stop()
            index = self.tabs.indexOf(tab)
            if index >= 0:
                self.tabs.removeTab(index)
            tab.deleteLater()

        for mac in sorted(current):
            if mac not in self.pad_tabs:
                if mac not in self._tab_order:
                    self._tab_order[mac] = self._next_order["ps4"]
                    self._next_order["ps4"] += 1
                tab = PadTab(mac=mac)
                tab.activity.connect(lambda t=tab: self._activate_tab(t))
                self.pad_tabs[mac] = tab
                self.tabs.addTab(tab, "")
        for key in sorted(xbox_devices):
            if key not in self.pad_tabs:
                if key not in self._tab_order:
                    self._tab_order[key] = self._next_order["xbox"]
                    self._next_order["xbox"] += 1
                device = xbox_devices[key]
                tab = PadTab(device_path=device.path, layout="xbox",
                             title=device.name)
                tab.activity.connect(lambda t=tab: self._activate_tab(t))
                self.pad_tabs[key] = tab
                self.tabs.addTab(tab, "")
        for key in sorted(wii_devices):
            if key not in self.pad_tabs:
                if key not in self._tab_order:
                    self._tab_order[key] = self._next_order["wii"]
                    self._next_order["wii"] += 1
                mac, event = wii_devices[key]
                tab = PadTab(mac=mac, device_path=event.path, layout="wii",
                             title=event.name)
                tab.activity.connect(lambda t=tab: self._activate_tab(t))
                self.pad_tabs[key] = tab
                self.tabs.addTab(tab, "")

        if self.pad_tabs:
            if self._placeholder is not None:
                index = self.tabs.indexOf(self._placeholder)
                if index >= 0:
                    self.tabs.removeTab(index)
                self._placeholder.deleteLater()
                self._placeholder = None
            ps4_keys = sorted((k for k in self.pad_tabs
                               if not k.startswith(("xbox:", "wii:"))),
                              key=lambda k: self._tab_order[k])
            xbox_keys = sorted((k for k in self.pad_tabs
                                if k.startswith("xbox:")),
                               key=lambda k: self._tab_order[k])
            wii_keys = sorted((k for k in self.pad_tabs
                               if k.startswith("wii:")),
                              key=lambda k: self._tab_order[k])
            for mac in ps4_keys:
                tab = self.pad_tabs[mac]
                index = self.tabs.indexOf(tab)
                self.tabs.setTabText(
                    index, i18n.tr("tab_pad", n=self._tab_order[mac]))
                self.tabs.setTabToolTip(index, mac)
            for key in xbox_keys:
                tab = self.pad_tabs[key]
                index = self.tabs.indexOf(tab)
                self.tabs.setTabText(
                    index, i18n.tr("tab_xbox", n=self._tab_order[key]))
                self.tabs.setTabToolTip(index, xbox_devices[key].label)
            for key in wii_keys:
                tab = self.pad_tabs[key]
                index = self.tabs.indexOf(tab)
                self.tabs.setTabText(
                    index, i18n.tr("tab_wii", n=self._tab_order[key]))
                self.tabs.setTabToolTip(index, wii_devices[key][0])
        elif self._placeholder is None:
            self._placeholder = QLabel(i18n.tr("tab_no_pad"))
            self._placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tabs.addTab(self._placeholder, i18n.tr("tab_no_pad"))

        self._update_header(current, bool(xbox_devices), bool(wii_devices))
        self._update_led_views()
        self._start_silent_check(bool(xbox_devices))

    def _start_silent_check(self, has_xbox: bool) -> None:
        if not has_xbox:
            if self._silent_paths:
                self._silent_paths = set()
                self._apply_silent()
            return
        if self._silent_worker is not None and self._silent_worker.isRunning():
            return
        now = time.monotonic()
        if now < self._silent_next:
            return
        self._silent_next = now + 5.0
        worker = SilentPadWatcher(self)
        worker.found.connect(self._on_silent_pads)
        worker.finished.connect(self._silent_done)
        worker.finished.connect(worker.deleteLater)
        self._silent_worker = worker
        worker.start()

    def _silent_done(self) -> None:
        self._silent_worker = None

    def _on_silent_pads(self, devices) -> None:
        self._silent_paths = {device.path for device in devices}
        self._apply_silent()

    def _apply_silent(self) -> None:
        for key, tab in self.pad_tabs.items():
            if key.startswith("xbox:"):
                tab.set_silent(tab.device_path in self._silent_paths)

    def _activate_tab(self, tab) -> None:
        if self.tabs.currentWidget() is not tab:
            self.tabs.setCurrentWidget(tab)

    def _update_header(self, current: dict[str, str],
                       xbox_present: bool = False,
                       wii_present: bool = False) -> None:
        connected = bool(current) or xbox_present or wii_present
        if connected:
            self.header_chip.setText(i18n.tr("status_connected_chip"))
            if current:
                mac = sorted(current)[0]
                percent, status = pads.get_battery(mac) or (-1, "unknown")
                self.header_battery.set_battery(percent, status)
            elif wii_present:
                wiimotes = bluetooth.connected_wiimotes()
                mac = wiimotes[0].mac if wiimotes else ""
                percent = wiimote.battery_percent(mac)
                self.header_battery.set_battery(
                    percent if percent is not None else -1,
                    "discharging" if percent is not None else "unknown")
            else:
                self.header_battery.set_battery(-1, "unknown")
        else:
            self.header_chip.setText(i18n.tr("status_disconnected_chip"))
            self.header_battery.set_battery(-1, "unknown")
        _set_chip(self.header_chip, connected)

    def teardown_tabs(self, wait: bool = True) -> None:
        worker = getattr(self, "_silent_worker", None)
        if worker is not None:
            if wait:
                worker.wait(3000)
            else:
                worker.requestInterruption()
                if worker.isRunning():
                    worker.finished.connect(worker.deleteLater)
                else:
                    worker.deleteLater()
            self._silent_worker = None
        for tab in list(self.pad_tabs.values()):
            tab.stop(wait=wait)
            if hasattr(self, "tabs"):
                index = self.tabs.indexOf(tab)
                if index >= 0:
                    self.tabs.removeTab(index)
            # Desvincular siempre del widget padre: evita que la destruccion
            # del QTabWidget viejo borre un tab cuyo QThread aun corre.
            tab.setParent(None)
            if not wait:
                tab.hide()
                if tab.reader.isRunning():
                    tab.reader.finished.connect(tab.deleteLater)
                else:
                    tab.deleteLater()
            else:
                tab.deleteLater()
        self.pad_tabs.clear()
        if hasattr(self, "tabs"):
            self.tabs.clear()

    def _update_led_views(self) -> None:
        color = self._led_qcolor()
        for tab in self.pad_tabs.values():
            tab.set_led(color)

    # -- bandeja ----------------------------------------------------------
    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = None
            return
        icon = _app_icon()
        if icon.isNull():
            icon = self.style().standardIcon(
                self.style().StandardPixmap.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(icon, self)
        self.tray.setToolTip(i18n.tr("tray_tooltip"))
        self._build_tray_menu()
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _build_tray_menu(self) -> None:
        if self.tray is None:
            return
        self.tray_menu = QMenu()
        show = self.tray_menu.addAction(i18n.tr("tray_show"))
        show.triggered.connect(self._show_window)
        self.tray_menu.addSeparator()
        quit_action = self.tray_menu.addAction(i18n.tr("tray_quit"))
        quit_action.triggered.connect(self._quit)
        self.tray.setContextMenu(self.tray_menu)

    def _tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.hide()
            else:
                self._show_window()

    def _show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit(self) -> None:
        self._really_quit = True
        # Pasar por closeEvent: alli se detienen los hilos lectores antes de
        # que Qt destruya la ventana. Llamar a QApplication.quit() directamente
        # dejaba los QThread vivos y abortaba el proceso (SIGABRT).
        self.close()

    # -- estado -----------------------------------------------------------
    def refresh(self) -> None:
        active = service.is_active()
        self.service_badge.setText(
            i18n.tr("status_active") if active else i18n.tr("status_inactive"))
        _set_chip(self.service_badge, active)

        device = bluetooth.find_controller()
        if device and bluetooth.is_connected(device.mac):
            self.controller_value.setText(i18n.tr("status_short_connected"))
            self.controller_value.setToolTip(device.mac)
        elif device:
            self.controller_value.setText(i18n.tr("status_short_paired"))
            self.controller_value.setToolTip(device.mac)
        else:
            self.controller_value.setText(i18n.tr("status_short_missing"))
            self.controller_value.setToolTip("")

        mac = working_controller_mac()
        self.input_value.setText(mac or i18n.tr("status_no_input"))
        self.userspace_value.setText(
            i18n.tr("status_userspace_ok") if service.userspacehid_ok()
            else i18n.tr("status_userspace_pending"))

        led = config.load().led
        self.led_value.setText(led)
        color = led if led.lower() != "auto" and len(led) == 6 else "444444"
        self.led_swatch.setStyleSheet(
            f"background: #{color}; border: 1px solid {theme.BORDER};"
            " border-radius: 5px;")
        xbox_devices = xbox.detect()
        if xbox_devices:
            self.xbox_value.setText(
                ", ".join(d.name for d in xbox_devices))
            self.xbox_value.setToolTip(
                "\n".join(d.label for d in xbox_devices))
        elif xbox.xpad_loaded():
            self.xbox_value.setText(i18n.tr("status_xbox_ready"))
            self.xbox_value.setToolTip("")
        else:
            self.xbox_value.setText(i18n.tr("status_xbox_missing"))
            self.xbox_value.setToolTip("")
        wii_devices = wiimote.detect()
        if wii_devices:
            self.wii_value.setText(", ".join(d.name for d in wii_devices))
            self.wii_value.setToolTip(
                "\n".join(d.label for d in wii_devices))
        elif wiimote.driver_available():
            self.wii_value.setText(i18n.tr("status_wii_ready"))
            self.wii_value.setToolTip("")
        else:
            self.wii_value.setText(i18n.tr("status_wii_missing"))
            self.wii_value.setToolTip("")
        self.sync_tabs()

    def _led_qcolor(self) -> QColor | None:
        led = config.load().led
        if led.lower() == "auto" or len(led) != 6:
            return None
        return QColor("#" + led)

    # -- tema -------------------------------------------------------------
    def _theme_changed(self) -> None:
        mode = self.theme_combo.currentData()
        if mode == self._theme_mode:
            return
        self._theme_mode = mode
        try:
            config.set_theme(mode)
        except (ValueError, OSError):
            pass
        theme.apply(mode)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.stylesheet())
        # El cambio de tema no necesita reconstruir la UI ni reiniciar los
        # lectores; basta con reaplicar estilos y repintar.
        color = config.load().led
        color = color if color.lower() != "auto" and len(color) == 6 else "444444"
        if hasattr(self, "led_swatch"):
            self.led_swatch.setStyleSheet(
                f"background: #{color}; border: 1px solid {theme.BORDER};"
                " border-radius: 5px;")
        self.update()

    # -- idioma -----------------------------------------------------------
    def _language_changed(self) -> None:
        lang = self.language_combo.currentData()
        if lang == i18n.LANG:
            return
        i18n.set_language(lang)
        # No esperar a que los hilos lectores terminen: la reconstruccion se
        # sentia lenta (varios segundos). Los hilos viejos se paran y se
        # liberan solos al finalizar.
        self._build_ui(wait_tabs=False)
        if self.tray is not None:
            self.tray.hide()
            self.tray.deleteLater()
            self.tray = None
            self._setup_tray()
        self.sync_tabs()
        self.refresh()

    # -- acciones ---------------------------------------------------------
    def _set_busy(self, busy: bool) -> None:
        for button in self.action_buttons:
            button.setEnabled(not busy)

    def _run(self, args: list[str], busy_text: str, title: str) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self._set_busy(True)
        self.statusBar().showMessage(busy_text)
        dialog = BusyDialog(self, busy_text)
        dialog.rejected.connect(self._cancel_worker)
        self._busy = dialog
        dialog.show()

        worker = CommandWorker(args, self)
        worker.done.connect(
            lambda code, out: self._finish(code, out, title))
        self._worker = worker
        worker.start()

    def _run_function(self, func, busy_text: str, on_done) -> None:
        """Ejecuta una funcion lenta en segundo plano."""
        if self._worker is not None and self._worker.isRunning():
            return
        self._set_busy(True)
        self.statusBar().showMessage(busy_text)
        dialog = BusyDialog(self, busy_text)
        dialog.rejected.connect(self._cancel_worker)
        self._busy = dialog
        dialog.show()

        worker = FunctionWorker(func, self)
        worker.done.connect(lambda result: self._finish_function(result,
                                                                 on_done))
        self._worker = worker
        worker.start()

    def _close_busy(self) -> None:
        if self._busy is not None:
            # close() dispara rejected en QDialog; no debe cancelar la accion.
            self._busy.blockSignals(True)
            self._busy.close()
            self._busy.deleteLater()
            self._busy = None

    def _cancel_worker(self) -> None:
        worker = self._worker
        if worker is not None:
            worker.cancel()
            worker.wait(3000)
        self._worker = None
        self._close_busy()
        self._set_busy(False)
        self.statusBar().showMessage(i18n.tr("status_ready"))

    def _finish(self, code: int, output: str, title: str) -> None:
        self._worker = None
        self._close_busy()
        self._set_busy(False)
        self.statusBar().showMessage(i18n.tr("status_ready"))
        body = output or i18n.tr("no_output", code=code)
        ResultDialog(self, title, code == 0, body=body).exec()
        self.refresh()

    def _finish_function(self, result, on_done) -> None:
        self._worker = None
        self._close_busy()
        self._set_busy(False)
        self.statusBar().showMessage(i18n.tr("status_ready"))
        if isinstance(result, Exception):
            ResultDialog(self, i18n.tr("action_diagnose"), False,
                         body=str(result)).exec()
            return
        on_done(result)

    def _show_rows(self, title: str,
                   rows: list[tuple[str, str, bool | None]]) -> None:
        ok = all(state is not False for _key, _value, state in rows)
        ResultDialog(self, title, ok, rows=rows).exec()

    def action_test(self) -> None:
        self._run(service.command("test") + ["--seconds", "25"],
                  i18n.tr("test_running"), i18n.tr("action_test"))

    def action_diagnose(self) -> None:
        self._run_function(diagnostics.diagnose_items,
                           i18n.tr("diag_running"),
                           lambda rows: self._show_rows(
                               i18n.tr("action_diagnose"), rows))

    def _uninstall(self) -> None:
        answer = QMessageBox.question(
            self, i18n.tr("dialog_uninstall_title"),
            i18n.tr("dialog_uninstall_text"))
        if answer == QMessageBox.StandardButton.Yes:
            self._run(service.command("uninstall"),
                      i18n.tr("uninstall_running"),
                      i18n.tr("action_uninstall"))

    def set_led(self, value: str) -> None:
        try:
            saved = config.set_led(value)
        except ValueError as exc:
            QMessageBox.warning(self, i18n.tr("led_invalid_title"), str(exc))
            return
        # Aplicacion inmediata a todos los mandos (sin esperar al sondeo).
        if len(saved) == 6 and saved.lower() != "auto":
            pads.broadcast_command(f"led commit {saved}")
        self.statusBar().showMessage(i18n.tr("led_saved", value=saved))
        self.refresh()

    def pick_color(self) -> None:
        current = config.load().led
        initial = QColor("#444444")
        if len(current) == 6 and current.lower() != "auto":
            initial = QColor("#" + current)
        dialog = QColorDialog(initial, self)
        dialog.setWindowTitle(i18n.tr("led_title"))
        # Dialogo Qt (no nativo): permite vista previa mientras se mueve
        # el cursor por la paleta y los selectores de tono/saturacion.
        dialog.setOption(QColorDialog.ColorDialogOption.DontUseNativeDialog,
                         True)
        last = [0.0]

        def preview(color: QColor) -> None:
            now = time.monotonic()
            if not color.isValid() or now - last[0] < 0.05:
                return
            last[0] = now
            pads.broadcast_command(
                f"led preview {color.name()[1:].upper()}")

        dialog.currentColorChanged.connect(preview)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        color = dialog.selectedColor()
        if accepted and color.isValid():
            self.set_led(color.name()[1:].upper())
        else:
            pads.broadcast_command("led restore")

    # -- cierre -----------------------------------------------------------
    def closeEvent(self, event) -> None:
        if self.tray is not None and not self._really_quit:
            event.ignore()
            self.hide()
            return
        if hasattr(self, "_sync_timer"):
            self._sync_timer.stop()
        self.teardown_tabs()
        event.accept()
        QApplication.quit()


def run(argv: list[str] | None = None, start_hidden: bool = False) -> int:
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setApplicationName("PSX Connect")
    app.setApplicationDisplayName("PSX Connect")
    app.setDesktopFileName("psx-connect")
    app.setWindowIcon(_app_icon())
    theme.apply(config.load().theme)
    app.setStyleSheet(theme.stylesheet())
    app.setQuitOnLastWindowClosed(False)

    lock = singleton.acquire(singleton.GUI)
    if lock is None:
        # Ya hay una ventana abierta: se le pide que se muestre y esta
        # instancia termina sin tocar el estado ni la bandeja.
        if not _notify_existing():
            QMessageBox.information(
                None, i18n.tr("already_running_title"),
                i18n.tr("already_running_text"))
        return 0

    try:
        window = MainWindow()
        server = _activation_server(window)
        # Con --tray no se abre la ventana: queda solo el icono de la
        # bandeja. Si el escritorio no ofrece bandeja, se muestra igual.
        if not (start_hidden and window.tray is not None):
            window.showMaximized()
        return app.exec()
    finally:
        # Red de seguridad: si se sale por cualquier via distinta de
        # closeEvent, los QThread deben estar parados antes de destruir la
        # ventana; si no, Qt aborta con SIGABRT.
        if "window" in locals() and window is not None:
            window.teardown_tabs()
        if "server" in locals() and server is not None:
            server.close()
        lock.release()


def _notify_existing() -> bool:
    """Pide a la instancia abierta que muestre su ventana."""
    socket = QLocalSocket()
    for _ in range(10):
        socket.connectToServer(ACTIVATION_SOCKET)
        if socket.waitForConnected(100):
            break
        socket.abort()
        time.sleep(0.05)
    else:
        return False
    socket.write(b"show\n")
    socket.flush()
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


def _activation_server(window: MainWindow) -> QLocalServer | None:
    """Escucha peticiones de nuevas instancias para traer la ventana al frente."""
    server = QLocalServer(window)
    if not server.listen(ACTIVATION_SOCKET):
        # Socket huerfano de un cierre anormal: se limpia y se reintenta.
        QLocalServer.removeServer(ACTIVATION_SOCKET)
        if not server.listen(ACTIVATION_SOCKET):
            return None
    connections: list[QLocalSocket] = []

    def handle(connection: QLocalSocket) -> None:
        connection.readAll()
        window.showMaximized()
        window.raise_()
        window.activateWindow()

    def incoming() -> None:
        while server.hasPendingConnections():
            connection = server.nextPendingConnection()
            if connection is None:
                continue
            connections.append(connection)
            connection.readyRead.connect(lambda c=connection: handle(c))
            connection.disconnected.connect(
                lambda c=connection: connections.remove(c)
                if c in connections else None)

    server.newConnection.connect(incoming)
    return server
