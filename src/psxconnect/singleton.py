"""Bloqueo de instancia unica para el puente y la interfaz grafica.

Usa `flock` sobre un archivo en el directorio de estado del usuario. El
bloqueo lo mantiene el propio descriptor abierto, asi que el nucleo lo libera
solo cuando el proceso termina (incluso si muere de golpe). No se borra el
archivo: borrarlo permitiria que dos procesos creasen bloqueos distintos
sobre inodos diferentes.
"""

from __future__ import annotations

import fcntl
import os
from pathlib import Path

from . import paths

# Nombres de los bloqueos. El puente y las pruebas comparten `bridge` para
# que no puedan abrir a la vez los mismos canales HID.
BRIDGE = "bridge"
GUI = "gui"


class InstanceLock:
    """Bloqueo exclusivo y no bloqueante de una instancia."""

    def __init__(self, name: str, path: Path | None = None) -> None:
        self.name = name
        self.path = path or (paths.STATE_DIR / f"{name}.lock")
        self._fd: int | None = None

    @property
    def held(self) -> bool:
        return self._fd is not None

    def acquire(self) -> bool:
        """Intenta tomar el bloqueo. Devuelve False si ya lo tiene otro."""
        if self._fd is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return False
        try:
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        except OSError:
            pass
        self._fd = fd
        return True

    def release(self) -> None:
        if self._fd is None:
            return
        try:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            os.close(self._fd)
            self._fd = None

    def __enter__(self) -> "InstanceLock":
        if not self.acquire():
            raise RuntimeError(f"ya hay otra instancia ({self.name})")
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


def acquire(name: str, path: Path | None = None) -> InstanceLock | None:
    """Devuelve el bloqueo tomado, o None si ya esta en uso."""
    lock = InstanceLock(name, path)
    return lock if lock.acquire() else None


def is_running(name: str, path: Path | None = None) -> bool:
    """Indica si otra instancia mantiene el bloqueo (sin tomarlo)."""
    target = path or (paths.STATE_DIR / f"{name}.lock")
    try:
        fd = os.open(target, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def owner_pid(name: str, path: Path | None = None) -> int | None:
    """PID de la instancia que mantiene el bloqueo, si es legible."""
    target = path or (paths.STATE_DIR / f"{name}.lock")
    try:
        text = target.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError):
        return None
    try:
        return int(text.splitlines()[0])
    except (ValueError, IndexError):
        return None
