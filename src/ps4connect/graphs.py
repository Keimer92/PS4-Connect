"""Graficas en tiempo real para el test de drift y de motores."""

from __future__ import annotations

import time
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import i18n, theme


def _colors() -> dict[str, QColor]:
    """Colores resueltos en cada pintado para seguir el tema activo."""
    return {
        "bg": QColor(theme.GRAPH_BG),
        "border": QColor(theme.GRAPH_BORDER),
        "grid": QColor(theme.GRAPH_GRID),
        "text": QColor(theme.GRAPH_TEXT),
        "center": QColor(theme.GRAPH_CENTER),
        "deadzone": QColor(theme.ACCENT),
    }


class LineGraph(QWidget):
    """Historico temporal de varias series (valores 0..255 por defecto)."""

    def __init__(self, series: list[tuple[str, QColor]],
                 seconds: float = 8.0, y_min: float = 0.0,
                 y_max: float = 255.0, center: float | None = None,
                 deadzone: float = 0.0, parent=None):
        super().__init__(parent)
        self.series = series
        self.seconds = seconds
        self.y_min = y_min
        self.y_max = y_max
        self.center = center
        self.deadzone = deadzone
        self.samples: deque[tuple[float, dict[str, float]]] = deque(
            maxlen=int(seconds * 130))
        self.setMinimumHeight(96)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(),
                           self.sizePolicy().verticalPolicy())

    def add_sample(self, values: dict[str, float],
                   when: float | None = None) -> None:
        now = when if when is not None else time.monotonic()
        self.samples.append((now, values))
        while self.samples and self.samples[0][0] < now - self.seconds:
            self.samples.popleft()
        self.update()

    def clear(self) -> None:
        self.samples.clear()
        self.update()

    def current(self) -> dict[str, float]:
        return dict(self.samples[-1][1]) if self.samples else {}

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colors = _colors()
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(colors["border"], 1))
        painter.setBrush(colors["bg"])
        painter.drawRoundedRect(rect, 6, 6)

        margin = 10.0
        plot = rect.adjusted(margin, 20.0, -margin, -14.0)
        if plot.width() <= 1 or plot.height() <= 1:
            return

        painter.setFont(QFont("Sans Serif", 7))
        painter.setPen(QPen(colors["text"]))
        painter.drawText(QPointF(margin, 13.0), f"{int(self.seconds)} s")

        span = max(1.0, self.y_max - self.y_min)

        def y_of(value: float) -> float:
            value = max(self.y_min, min(self.y_max, value))
            return plot.bottom() - (value - self.y_min) / span * plot.height()

        # Rejilla horizontal.
        painter.setPen(QPen(colors["grid"], 1))
        for value in (self.y_min, (self.y_min + self.y_max) / 2, self.y_max):
            y = y_of(value)
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QPen(colors["text"]))
            painter.drawText(QPointF(plot.left() + 2, y - 2), f"{int(value)}")
            painter.setPen(QPen(colors["grid"], 1))

        # Banda de zona muerta y linea central.
        if self.center is not None:
            if self.deadzone:
                band = QRectF(plot.left(), y_of(self.center + self.deadzone),
                              plot.width(),
                              y_of(self.center - self.deadzone)
                              - y_of(self.center + self.deadzone))
                deadzone = QColor(colors["deadzone"])
                deadzone.setAlpha(28)
                painter.fillRect(band, deadzone)
            painter.setPen(QPen(colors["center"], 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(plot.left(), y_of(self.center)),
                             QPointF(plot.right(), y_of(self.center)))

        if not self.samples:
            painter.setPen(QPen(colors["text"]))
            painter.drawText(plot, Qt.AlignmentFlag.AlignCenter,
                             i18n.tr("graph_no_data"))
            return

        now = self.samples[-1][0]
        start = now - self.seconds

        painter.setClipRect(plot)
        for name, color in self.series:
            path = QPainterPath()
            started = False
            last_x = -100.0
            for when, values in self.samples:
                if name not in values:
                    continue
                x = plot.left() + (when - start) / self.seconds * plot.width()
                if x < plot.left():
                    continue
                y = y_of(values[name])
                if not started:
                    path.moveTo(x, y)
                    started = True
                elif x - last_x >= 1.0:
                    path.lineTo(x, y)
                last_x = x
            painter.setPen(QPen(color, 1.6))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
        painter.setClipping(False)

        # Leyenda con el valor actual.
        legend_x = plot.left() + 4
        current = self.current()
        for name, color in self.series:
            painter.setPen(QPen(color, 2))
            painter.drawLine(QPointF(legend_x, 8), QPointF(legend_x + 10, 8))
            value = current.get(name)
            label = f"{name} {int(value)}" if value is not None else name
            painter.setPen(QPen(colors["text"]))
            painter.drawText(QPointF(legend_x + 13, 11), label)
            legend_x += 13 + painter.fontMetrics().horizontalAdvance(label) + 12
