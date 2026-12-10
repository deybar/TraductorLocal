"""
Gestor de Atajo Global Configurable para TraductorLocal mediante pynput.keyboard.GlobalHotKeys.
"""

import logging
import threading
from typing import Callable, Optional
from pynput import keyboard

logger = logging.getLogger("TraductorLocal.Hotkey")

HOTKEY_PRESETS = ["Ctrl+Alt+T", "Ctrl+Shift+T", "Ctrl+Alt+Q", "Desactivado"]

_MODIFIER_MAP = {
    "ctrl": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "shift": "<shift>",
    "win": "<cmd>",
    "cmd": "<cmd>",
    "super": "<cmd>",
}


def normalize_to_pynput(display_hotkey: str) -> Optional[str]:
    """
    Convierte una cadena legible ('Ctrl+Alt+T') al formato requerido por pynput ('<ctrl>+<alt>+t').
    Retorna None si está desactivado o es inválido.
    """
    raw = (display_hotkey or "").strip()
    if not raw or raw.lower() in ("desactivado", "disabled", "none", "off"):
        return None

    parts = [p.strip().lower() for p in raw.split("+") if p.strip()]
    if len(parts) < 2:
        return None

    mods = []
    key_token: Optional[str] = None
    for part in parts:
        clean_part = part.strip("<>")
        if clean_part in _MODIFIER_MAP:
            tok = _MODIFIER_MAP[clean_part]
            if tok not in mods:
                mods.append(tok)
        elif len(clean_part) == 1 and clean_part.isalnum():
            key_token = clean_part
        elif clean_part in ("space", "tab", "enter", "esc") or (
            clean_part.startswith("f") and clean_part[1:].isdigit()
        ):
            key_token = f"<{clean_part}>"
        else:
            return None

    if not mods or not key_token:
        return None
    return "+".join(mods + [key_token])


class GlobalHotkeyManager:
    def __init__(self, display_hotkey: str, on_trigger: Callable[[], None]):
        self.display_hotkey = (display_hotkey or "Ctrl+Alt+T").strip()
        self.on_trigger = on_trigger
        self._listener: Optional[keyboard.GlobalHotKeys] = None
        self._lock = threading.Lock()
        self.is_active = False

    def start(self) -> bool:
        with self._lock:
            self._stop_unlocked()
            combo = normalize_to_pynput(self.display_hotkey)
            if not combo:
                self.is_active = False
                return False
            try:
                listener = keyboard.GlobalHotKeys({combo: self._handle_press})
                listener.daemon = True
                listener.start()
                self._listener = listener
                self.is_active = True
                logger.info("Atajo global activo: %s (%s)", self.display_hotkey, combo)
                return True
            except Exception as exc:
                logger.warning("No se pudo registrar atajo global '%s': %s", self.display_hotkey, exc)
                self._listener = None
                self.is_active = False
                return False

    def _stop_unlocked(self):
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
        self.is_active = False

    def stop(self):
        with self._lock:
            self._stop_unlocked()

    def set_hotkey(self, display_hotkey: str) -> bool:
        self.display_hotkey = (display_hotkey or "Desactivado").strip()
        return self.start()

    def _handle_press(self):
        if callable(self.on_trigger):
            try:
                self.on_trigger()
            except Exception as exc:
                logger.warning("Error ejecutando callback de atajo global: %s", exc)
