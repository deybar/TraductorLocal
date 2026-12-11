"""
Gestor Persistente de Historial de Traducciones en Markdown (.md).
Almacena las traducciones realizadas (popup o prueba manual) en %LOCALAPPDATA%\SuiteIALocal\
para consulta offline y repaso de vocabulario, fuera de los repositorios Git.
"""

import os
import re
import threading
from datetime import datetime
from typing import Optional, List, Dict


def get_default_history_path() -> str:
    base_dir = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    target_dir = os.path.join(base_dir, "SuiteIALocal")
    return os.path.join(target_dir, "historial_traducciones.md")


_BLOCK_HEADER_RE = re.compile(
    r"^###\s+(?P<ts>\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s+·\s+`(?P<pair>[^`]+)`\s+\(`(?P<origin>[^`]+)`\)\s*$"
)


class TranslationHistoryManager:
    def __init__(self, filepath: Optional[str] = None):
        raw_path = (filepath or "").strip()
        self.filepath = os.path.abspath(raw_path) if raw_path else os.path.abspath(get_default_history_path())
        self._lock = threading.Lock()

    def _ensure_header_unlocked(self):
        parent = os.path.dirname(self.filepath)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        if not os.path.exists(self.filepath) or os.path.getsize(self.filepath) == 0:
            header = (
                "---\n"
                'titulo: "Historial de Traducciones Locales (Suite IA Local)"\n'
                'modo: "100% Offline / Privado (Local en PC)"\n'
                "---\n\n"
                "# 📚 Historial de Traducciones Locales\n\n"
            )
            with open(self.filepath, "w", encoding="utf-8") as fh:
                fh.write(header)

    @staticmethod
    def _quote_lines(text: str) -> str:
        clean = (text or "").replace("\r\n", "\n").strip()
        return "\n".join(f"> {line}" if line else ">" for line in clean.splitlines())

    def append_entry(
        self,
        original: str,
        translated: str,
        src_lang: str,
        dst_lang: str,
        origin: str = "popup",
    ) -> bool:
        orig_clean = (original or "").strip()
        trans_clean = (translated or "").strip()
        if not orig_clean or not trans_clean:
            return False

        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        pair = f"{(src_lang or 'en').upper()} ➔ {(dst_lang or 'es').upper()}"
        origin_clean = (origin or "popup").strip()

        block = (
            f"### {ts} · `{pair}` (`{origin_clean}`)\n\n"
            "**Original:**\n"
            f"{self._quote_lines(orig_clean)}\n\n"
            "**Traducción:**\n"
            f"{trans_clean}\n\n"
            "---\n\n"
        )

        with self._lock:
            try:
                self._ensure_header_unlocked()
                with open(self.filepath, "a", encoding="utf-8") as fh:
                    fh.write(block)
                    fh.flush()
                return True
            except Exception:
                return False

    def get_recent_entries(self, limit: int = 50) -> List[Dict[str, str]]:
        """Lee los bloques guardados más recientes (orden inverso cronológico)."""
        with self._lock:
            if not os.path.exists(self.filepath):
                return []
            try:
                with open(self.filepath, "r", encoding="utf-8") as fh:
                    lines = fh.read().splitlines()
            except Exception:
                return []

        entries: List[Dict[str, str]] = []
        current: Optional[Dict[str, str]] = None
        section = None
        orig_lines: List[str] = []
        trans_lines: List[str] = []

        def _flush():
            nonlocal current, orig_lines, trans_lines, section
            if current is not None:
                current["original"] = "\n".join(orig_lines).strip()
                current["translated"] = "\n".join(trans_lines).strip()
                entries.append(current)
            current = None
            orig_lines = []
            trans_lines = []
            section = None

        for ln in lines:
            m = _BLOCK_HEADER_RE.match(ln.strip())
            if m:
                _flush()
                current = {
                    "timestamp": m.group("ts"),
                    "pair": m.group("pair"),
                    "origin": m.group("origin"),
                    "original": "",
                    "translated": "",
                }
                continue
            if current is None:
                continue
            stripped = ln.strip()
            if stripped == "---":
                _flush()
                continue
            if stripped == "**Original:**":
                section = "orig"
                continue
            if stripped == "**Traducción:**":
                section = "trans"
                continue
            if section == "orig":
                if ln.startswith("> "):
                    orig_lines.append(ln[2:])
                elif ln.startswith(">"):
                    orig_lines.append(ln[1:])
                elif stripped:
                    orig_lines.append(ln)
            elif section == "trans":
                trans_lines.append(ln)

        _flush()
        entries.reverse()
        if limit > 0:
            return entries[:limit]
        return entries

    def clear_history(self) -> bool:
        with self._lock:
            try:
                if os.path.exists(self.filepath):
                    os.remove(self.filepath)
                self._ensure_header_unlocked()
                return True
            except Exception:
                return False

    def open_history_file(self) -> bool:
        with self._lock:
            try:
                self._ensure_header_unlocked()
            except Exception:
                return False
        try:
            os.startfile(self.filepath)
            return True
        except Exception:
            return False

    def open_history_folder(self) -> bool:
        folder = os.path.dirname(self.filepath)
        try:
            os.makedirs(folder, exist_ok=True)
            os.startfile(folder)
            return True
        except Exception:
            return False
