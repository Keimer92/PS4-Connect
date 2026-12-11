"""Configuracion de PS4 Connect (`led = RRGGBB`, `lang = es|en`)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import paths

LED_RE = re.compile(r"^#?([0-9A-Fa-f]{6})$")
AUTO_VALUES = {"auto", "default", "none"}
LANGUAGES = ("es", "en")
THEMES = ("dark", "light", "system")


@dataclass
class Config:
    led: str = "auto"
    lang: str = ""
    theme: str = "dark"

    def rgb(self) -> tuple[int, int, int] | None:
        """Color como (r, g, b), o None si no hay que tocar el LED."""
        if self.led.lower() in AUTO_VALUES:
            return None
        match = LED_RE.match(self.led.strip())
        if not match:
            return None
        value = match.group(1)
        return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def normalize_led(value: str) -> str:
    """Valida y normaliza un color: `RRGGBB` en mayusculas o `auto`."""
    value = value.strip().lstrip("#")
    if value.lower() == "auto":
        return "auto"
    match = LED_RE.match(value)
    if not match:
        raise ValueError(f"Color no valido: {value!r} (usa RRGGBB o auto)")
    return match.group(1).upper()


def parse(text: str) -> Config:
    config = Config()
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key = key.strip().lower()
        value = value.strip()
        if key == "led":
            config.led = value or "auto"
        elif key == "lang":
            config.lang = value.lower()
        elif key == "theme":
            value = value.lower()
            config.theme = value if value in THEMES else "dark"
    return config


def load(path: Path | None = None) -> Config:
    target = path or paths.CONFIG_FILE
    try:
        return parse(target.read_text(encoding="utf-8"))
    except OSError:
        return Config()


def set_value(key: str, value: str, path: Path | None = None) -> str:
    """Guarda una clave conservando el resto del archivo. Devuelve el valor."""
    target = path or paths.CONFIG_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        lines = target.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    out: list[str] = []
    replaced = False
    for line in lines:
        old_key, sep, _ = line.partition("=")
        if sep and old_key.strip().lower() == key.lower():
            if not replaced:
                out.append(f"{key} = {value}")
                replaced = True
            continue
        out.append(line)
    if not replaced:
        out.append(f"{key} = {value}")
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    return value


def set_led(value: str, path: Path | None = None) -> str:
    return set_value("led", normalize_led(value), path)


def set_lang(value: str, path: Path | None = None) -> str:
    value = value.strip().lower()
    if value not in LANGUAGES:
        raise ValueError(f"Idioma no valido: {value!r} (usa es o en)")
    return set_value("lang", value, path)


def set_theme(value: str, path: Path | None = None) -> str:
    value = value.strip().lower()
    if value not in THEMES:
        raise ValueError(f"Tema no valido: {value!r} (usa dark, light o system)")
    return set_value("theme", value, path)
