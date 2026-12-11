#!/usr/bin/env python3
"""GUI para compilar e instalar el RPM de PSX Connect."""

from __future__ import annotations

import glob
import os
import shutil
import sys

from PySide6.QtCore import QProcess
from PySide6.QtGui import QIcon, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

ROOT = os.path.dirname(os.path.abspath(__file__))
BUILD_SCRIPT = os.path.join(ROOT, "build-rpm.sh")
RPM_DIR = os.path.join(ROOT, "rpmbuild", "RPMS")


class BuildWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Compilar PSX Connect (RPM)")
        self.setWindowIcon(QIcon.fromTheme("system-software-install"))
        self.resize(900, 580)
        self._install_after = False
        self._phase = "build"

        self._process = QProcess(self)
        self._process.setWorkingDirectory(ROOT)
        self._process.readyReadStandardOutput.connect(self._read_output)
        self._process.readyReadStandardError.connect(self._read_error)
        self._process.finished.connect(self._finished)
        self._process.errorOccurred.connect(self._process_error)

        self._build_ui()
        self._superinstall = shutil.which("superinstall")
        self.superinstall_check.setChecked(bool(self._superinstall))
        self.superinstall_check.setEnabled(bool(self._superinstall))

    # -- interfaz ---------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        title = QLabel(
            "<h2 style='margin:0'>Compilar e instalar PSX Connect</h2>"
            "<span style='color:gray'>Genera el RPM del proyecto y lo instala "
            "en el sistema</span>")
        layout.addWidget(title)

        buttons = QHBoxLayout()
        self.build_button = QPushButton("Compilar")
        self.build_button.clicked.connect(lambda: self.start(install=False))
        self.install_button = QPushButton("Compilar e instalar")
        self.install_button.clicked.connect(lambda: self.start(install=True))
        self.superinstall_check = QCheckBox("Instalar con SuperInstall")
        self.superinstall_check.setToolTip(
            "Si se desmarca, la instalacion se hace con pkexec rpm -U")
        buttons.addWidget(self.build_button)
        buttons.addWidget(self.install_button)
        buttons.addSpacing(12)
        buttons.addWidget(self.superinstall_check)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(20000)
        layout.addWidget(self.log_view, 1)

    # -- proceso ----------------------------------------------------------
    def _running(self) -> bool:
        return self._process.state() != QProcess.ProcessState.NotRunning

    def _set_busy(self, busy: bool) -> None:
        self.build_button.setEnabled(not busy)
        self.install_button.setEnabled(not busy)

    def start(self, install: bool) -> None:
        if self._running():
            return
        self._install_after = install
        self._phase = "build"
        self.log_view.clear()
        self.progress.setRange(0, 0)
        self._set_busy(True)
        self._append(f"$ ./build-rpm.sh\n")
        self._process.start("bash", [BUILD_SCRIPT])

    def _read_output(self) -> None:
        data = bytes(self._process.readAllStandardOutput())
        self._append(data.decode(errors="replace"))

    def _read_error(self) -> None:
        data = bytes(self._process.readAllStandardError())
        self._append(data.decode(errors="replace"))

    def _finished(self, code: int, _status) -> None:
        if self._phase == "build":
            if code != 0:
                self._append(f"\n[La compilacion fallo (codigo {code})]\n")
                self._done(code)
                return
            if self._install_after:
                self._install()
                return
            self._append("\n[Compilacion correcta]\n")
            self._done(0)
        else:
            self._append(
                f"\n[Instalacion {'correcta' if code == 0 else 'fallida'} "
                f"(codigo {code})]\n")
            if code == 0:
                self._append(
                    "\nSi el servicio estaba instalado en el usuario, ejecuta:\n"
                    "  psxconnect install\n"
                    "para migrarlo a la version del paquete del sistema.\n")
            self._done(code)

    def _process_error(self, error) -> None:
        self._append(f"\n[Error de proceso: {error}]\n")
        self._done(1)

    def _done(self, _code: int) -> None:
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self._set_busy(False)

    def newest_rpm(self) -> str | None:
        files = glob.glob(os.path.join(RPM_DIR, "noarch", "*.rpm"))
        return max(files, key=os.path.getmtime) if files else None

    def _install(self) -> None:
        self._install_after = False
        rpm = self.newest_rpm()
        if not rpm:
            self._append("\n[No se encontro el RPM generado]\n")
            self._done(1)
            return
        if self.superinstall_check.isChecked() and self._superinstall:
            self._append(f"\nAbriendo SuperInstall con:\n  {rpm}\n")
            QProcess.startDetached(self._superinstall, [rpm])
            self._append(
                "\nTras instalar, si el servicio estaba en el usuario:\n"
                "  psxconnect install\n")
            self._done(0)
            return
        self._phase = "install"
        self.progress.setRange(0, 0)
        self._set_busy(True)
        self._append(f"\n$ pkexec rpm -U --replacepkgs {rpm}\n")
        self._process.start("pkexec", ["rpm", "-U", "--replacepkgs", rpm])

    def _append(self, text: str) -> None:
        if not text:
            return
        self.log_view.moveCursor(QTextCursor.MoveOperation.End)
        self.log_view.insertPlainText(text)
        scrollbar = self.log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("PSX Connect")
    app.setDesktopFileName("psx-connect")
    window = BuildWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
