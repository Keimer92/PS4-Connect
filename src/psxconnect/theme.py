"""Paleta y hoja de estilos (temas claro, oscuro y segun el sistema)."""

from __future__ import annotations

MODES = ("dark", "light", "system")

LIGHT = {
    "BG": "#f4f6f9",
    "CARD": "#ffffff",
    "BORDER": "#e4e7ec",
    "TEXT": "#101828",
    "MUTED": "#667085",
    "ACCENT": "#2563eb",
    "ACCENT_DARK": "#1d4ed8",
    "GREEN": "#12b76a",
    "AMBER": "#f79009",
    "RED": "#f04438",
    "CHIP_OK_BG": "#ecfdf3",
    "CHIP_OK_FG": "#067647",
    "CHIP_OFF_BG": "#fef3f2",
    "CHIP_OFF_FG": "#b42318",
    "LOG_BG": "#0f172a",
    "LOG_FG": "#d0d5dd",
    "LOG_BORDER": "#1d2939",
    "GRAPH_BG": "#fbfcfe",
    "GRAPH_BORDER": "#e4e7ec",
    "GRAPH_GRID": "#eef2f7",
    "GRAPH_TEXT": "#667085",
    "GRAPH_CENTER": "#cbd5e1",
    "STAGE_BG": "#f8fafc",
    "SCROLL_HANDLE": "#d0d5dd",
}

DARK = {
    "BG": "#0b0f14",
    "CARD": "#151b23",
    "BORDER": "#252d38",
    "TEXT": "#e6eaf0",
    "MUTED": "#94a3b8",
    "ACCENT": "#3b82f6",
    "ACCENT_DARK": "#2563eb",
    "GREEN": "#22c55e",
    "AMBER": "#f59e0b",
    "RED": "#ef4444",
    "CHIP_OK_BG": "#123524",
    "CHIP_OK_FG": "#4ade80",
    "CHIP_OFF_BG": "#3a1d1d",
    "CHIP_OFF_FG": "#f87171",
    "LOG_BG": "#080b10",
    "LOG_FG": "#cbd5e1",
    "LOG_BORDER": "#1e2632",
    "GRAPH_BG": "#0f151d",
    "GRAPH_BORDER": "#252d38",
    "GRAPH_GRID": "#1c2430",
    "GRAPH_TEXT": "#94a3b8",
    "GRAPH_CENTER": "#39465a",
    "STAGE_BG": "#111823",
    "SCROLL_HANDLE": "#39465a",
}

# Valores iniciales (oscuro). `apply()` los actualiza.
globals().update(DARK)
DARK_MODE = True


def _system_is_dark() -> bool:
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is None:
            return True
        scheme = app.styleHints().colorScheme()
        if scheme == Qt.ColorScheme.Light:
            return False
        if scheme == Qt.ColorScheme.Dark:
            return True
    except Exception:
        pass
    return True


def is_dark(mode: str) -> bool:
    if mode == "system":
        return _system_is_dark()
    return mode != "light"


def apply(mode: str) -> bool:
    """Activa la paleta del modo dado y devuelve si es oscura."""
    global DARK_MODE
    dark = is_dark(mode)
    globals().update(DARK if dark else LIGHT)
    DARK_MODE = dark
    return dark


def stylesheet() -> str:
    return f"""
QMainWindow, QWidget#root {{ background: {BG}; }}
QLabel {{ color: {TEXT}; background: transparent; }}
QLabel#pageTitle {{ font-size: 26px; font-weight: 700; }}
QLabel#subtitle {{ color: {MUTED}; font-size: 13px; }}
QLabel#cardTitle {{ color: {MUTED}; font-size: 11px; font-weight: 700; }}
QLabel#metricValue {{ color: {TEXT}; font-size: 24px; font-weight: 700; }}
QLabel#padTitle {{ color: {TEXT}; font-size: 20px; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; font-size: 12px; }}
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER};
               border-radius: 16px; }}
QPushButton {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER};
               border-radius: 10px; padding: 7px 14px; }}
QPushButton:hover {{ background: {STAGE_BG}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {MUTED}; border-color: {BORDER}; }}
QPushButton#primary {{ background: {ACCENT}; color: white;
                       border: 1px solid {ACCENT}; }}
QPushButton#primary:hover {{ background: {ACCENT_DARK}; }}
QPushButton#danger {{ color: {RED}; border: 1px solid {RED};
                      background: transparent; }}
QPushButton#danger:hover {{ background: {CHIP_OFF_BG}; }}
QPushButton#preset {{ padding: 4px 10px; font-size: 12px;
                      border-radius: 8px; color: {MUTED}; }}
QPushButton#preset:hover {{ color: {TEXT}; background: {STAGE_BG}; }}
QDialog#sheet {{ background: {CARD}; }}
QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 16px;
                margin-right: 4px; border-radius: 10px; font-weight: 600; }}
QTabBar::tab:selected {{ background: {CARD}; color: {TEXT};
                         border: 1px solid {BORDER}; }}
QPlainTextEdit {{ background: {LOG_BG}; color: {LOG_FG};
                  border: 1px solid {LOG_BORDER}; border-radius: 12px;
                  padding: 8px; font-family: "JetBrains Mono","DejaVu Sans Mono",
                  monospace; font-size: 12px; }}
QComboBox {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER};
             border-radius: 8px; padding: 5px 10px; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {CARD}; color: {TEXT};
                               border: 1px solid {BORDER};
                               selection-background-color: {ACCENT};
                               selection-color: white; }}
QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER};
            padding: 4px; }}
QMenu {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER}; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QMessageBox, QDialog {{ background: {BG}; }}
QProgressBar#gauge {{ background: {BORDER}; border: none; border-radius: 4px;
                      max-height: 8px; min-height: 8px; }}
QProgressBar#gauge::chunk {{ background: {ACCENT}; border-radius: 4px; }}
QSlider::groove:horizontal {{ height: 6px; background: {BORDER};
                              border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; border-radius: 8px;
                              background: {ACCENT}; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea#scrollRoot, QScrollArea#scrollRoot > QWidget#qt_scrollarea_viewport
{{ background: {BG}; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {SCROLL_HANDLE}; border-radius: 5px;
                               min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QStatusBar {{ background: {CARD}; color: {MUTED};
              border-top: 1px solid {BORDER}; }}
"""
