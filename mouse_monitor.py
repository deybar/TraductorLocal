"""
Monitor Global de Mouse y Captura de Texto Seleccionado para Windows.
Detecta selecciones con el ratón (arrastrar o doble clic) en cualquier ventana
y captura el texto de forma limpia mediante la API nativa de Windows,
restaurando el portapapeles previo del usuario y evitando disparos concurrentes.
"""

import re
import time
import math
import ctypes
import ctypes.wintypes
import threading
import logging
from html.parser import HTMLParser
from typing import Callable, Optional, List
from pynput import mouse
import pyperclip

logger = logging.getLogger("TraductorLocal.MouseMonitor")

# Constantes de la API de Windows
VK_CONTROL = 0x11
VK_C = 0x43
KEYEVENTF_KEYUP = 0x0002

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
_CF_HTML = user32.RegisterClipboardFormatW("HTML Format")

_MD_STRUCTURE_RE = re.compile(
    r"(?m)(^\s*#{1,6}\s+|^\s*[-*+]\s+|^\s*\d+\.\s+|^\s*>\s+|```|\*\*[^*\n]+\*\*|`[^`\n]+`|^\s*\|.+\|\s*$)"
)


class _ClipboardHTMLToMarkdown(HTMLParser):
    """Convierte fragmentos HTML del portapapeles de navegadores (Chrome/Edge/GitHub/Notion) a Markdown."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._list_stack: List[tuple] = []  # [("ul"|"ol", counter)]
        self._in_pre = False
        self._in_code = False
        self._in_blockquote = False
        self._in_table_row = False
        self._row_cells: List[str] = []
        self._is_header_row = False
        self._cell_buf: Optional[List[str]] = None
        self._skip_depth = 0

    def _emit(self, text: str):
        if self._skip_depth > 0:
            return
        if self._cell_buf is not None:
            self._cell_buf.append(text)
        else:
            self.parts.append(text)

    def _ensure_newline(self, count: int = 1):
        if self._cell_buf is not None:
            return
        cur = "".join(self.parts[-3:])
        trailing = len(cur) - len(cur.rstrip("\n"))
        if trailing < count and (self.parts or count == 0):
            self.parts.append("\n" * (count - trailing))

    def handle_starttag(self, tag: str, attrs):
        tag = tag.lower()
        if tag in ("script", "style", "svg", "noscript"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(tag[1])
            self._ensure_newline(2)
            self._emit("#" * level + " ")
        elif tag in ("p", "div", "section", "article"):
            if self.parts and not self._list_stack:
                self._ensure_newline(2 if tag == "p" else 1)
        elif tag == "br":
            self._emit("\n")
        elif tag == "hr":
            self._ensure_newline(2)
            self._emit("---\n\n")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "pre":
            self._in_pre = True
            self._ensure_newline(2)
            self._emit("```\n")
        elif tag == "code":
            self._in_code = True
            if not self._in_pre:
                self._emit("`")
        elif tag == "blockquote":
            self._in_blockquote = True
            self._ensure_newline(2)
            self._emit("> ")
        elif tag == "ul":
            self._ensure_newline(1)
            self._list_stack.append(["ul", 0])
        elif tag == "ol":
            self._ensure_newline(1)
            self._list_stack.append(["ol", 0])
        elif tag == "li":
            self._ensure_newline(1)
            depth = max(0, len(self._list_stack) - 1)
            indent = "    " * depth
            if self._list_stack and self._list_stack[-1][0] == "ol":
                self._list_stack[-1][1] += 1
                self._emit(f"{indent}{self._list_stack[-1][1]}. ")
            else:
                self._emit(f"{indent}- ")
        elif tag == "tr":
            self._in_table_row = True
            self._row_cells = []
            self._is_header_row = False
        elif tag in ("th", "td"):
            if tag == "th":
                self._is_header_row = True
            self._cell_buf = []

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if tag in ("script", "style", "svg", "noscript"):
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._ensure_newline(2)
        elif tag in ("p",):
            self._ensure_newline(2)
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "code":
            if not self._in_pre:
                self._emit("`")
            self._in_code = False
        elif tag == "pre":
            self._ensure_newline(1)
            self._emit("```\n\n")
            self._in_pre = False
        elif tag == "blockquote":
            self._in_blockquote = False
            self._ensure_newline(2)
        elif tag in ("ul", "ol"):
            if self._list_stack:
                self._list_stack.pop()
            if not self._list_stack:
                self._ensure_newline(2)
        elif tag in ("th", "td"):
            if self._cell_buf is not None:
                cell_txt = " ".join("".join(self._cell_buf).split()).strip()
                self._row_cells.append(cell_txt)
                self._cell_buf = None
        elif tag == "tr":
            if self._row_cells:
                self._ensure_newline(1)
                self.parts.append("| " + " | ".join(self._row_cells) + " |\n")
                if self._is_header_row:
                    self.parts.append("| " + " | ".join(":---" for _ in self._row_cells) + " |\n")
            self._in_table_row = False
            self._row_cells = []

    def handle_data(self, data: str):
        if self._skip_depth > 0 or not data:
            return
        if self._in_pre:
            self._emit(data)
            return
        # Colapsar espacios/saltos de HTML que no son texto significativo
        cleaned = re.sub(r"[ \t\r\n]+", " ", data)
        if not cleaned.strip():
            # Evitar insertar espacios al inicio de una línea nueva
            if self.parts and not self.parts[-1].endswith(("\n", " ", "**", "*", "`")):
                self._emit(" ")
            return
        self._emit(cleaned)

    def get_markdown(self) -> str:
        raw = "".join(self.parts)
        # Limpiar espacios sobrantes al final de cada línea y normalizar saltos múltiples
        lines = [ln.rstrip() for ln in raw.replace("\r\n", "\n").split("\n")]
        out = "\n".join(lines)
        out = re.sub(r"\n{3,}", "\n\n", out)
        # Eliminar negritas o cursivas vacías accidentales
        out = out.replace("****", "").replace("** **", " ")
        return out.strip()


def html_fragment_to_markdown(cf_html_raw: str) -> str:
    """Extrae el fragmento HTML (entre StartFragment/EndFragment) y lo convierte a Markdown."""
    if not cf_html_raw:
        return ""
    m = re.search(r"<!--StartFragment-->(.*)<!--EndFragment-->", cf_html_raw, flags=re.DOTALL | re.IGNORECASE)
    fragment = m.group(1) if m else cf_html_raw
    parser = _ClipboardHTMLToMarkdown()
    parser.feed(fragment)
    parser.close()
    return parser.get_markdown()


def _read_clipboard_html() -> str:
    """Lee el formato 'HTML Format' (CF_HTML) del portapapeles de Windows si está presente."""
    if not _CF_HTML:
        return ""
    if not user32.IsClipboardFormatAvailable(_CF_HTML):
        return ""
    if not user32.OpenClipboard(0):
        return ""
    try:
        handle = user32.GetClipboardData(_CF_HTML)
        if not handle:
            return ""
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalSize.restype = ctypes.c_size_t
        kernel32.GlobalSize.argtypes = [ctypes.c_void_p]

        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            size = kernel32.GlobalSize(handle)
            raw_bytes = ctypes.string_at(ptr, size)
            raw_bytes = raw_bytes.split(b"\x00", 1)[0]
            return raw_bytes.decode("utf-8", errors="ignore")
        finally:
            kernel32.GlobalUnlock(handle)
    except Exception:
        return ""
    finally:
        user32.CloseClipboard()


def simulate_ctrl_c():
    """Envía Ctrl+C de forma nativa a la ventana activa con códigos de escaneo de hardware."""
    scan_ctrl = user32.MapVirtualKeyW(VK_CONTROL, 0)
    scan_c = user32.MapVirtualKeyW(VK_C, 0)

    # 1. Presionar Ctrl
    user32.keybd_event(VK_CONTROL, scan_ctrl, 0, 0)
    time.sleep(0.02)

    # 2. Presionar C
    user32.keybd_event(VK_C, scan_c, 0, 0)
    time.sleep(0.02)

    # 3. Soltar C
    user32.keybd_event(VK_C, scan_c, KEYEVENTF_KEYUP, 0)
    time.sleep(0.02)

    # 4. Soltar Ctrl
    user32.keybd_event(VK_CONTROL, scan_ctrl, KEYEVENTF_KEYUP, 0)


def _is_window_chrome_drag(x: int, y: int) -> bool:
    """Detecta si el punto cae en la barra de título o scrollbar derecho de la ventana activa."""
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        rect = ctypes.wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False
        if rect.left <= x <= rect.right and rect.top <= y <= rect.bottom:
            if (y - rect.top) < 34:
                return True
            if (rect.right - x) < 24:
                return True
    except Exception:
        pass
    return False


class SelectionMonitor:
    def __init__(
        self,
        on_selection_detected: Callable[[str, int, int], None],
        on_click_outside: Optional[Callable[[int, int], None]] = None,
        drag_threshold_px: int = 6,
        settle_delay_ms: int = 90
    ):
        self.on_selection_detected = on_selection_detected
        self.on_click_outside = on_click_outside
        self.drag_threshold_px = drag_threshold_px
        self.settle_delay_sec = settle_delay_ms / 1000.0

        self.enabled = True
        self._listener: Optional[mouse.Listener] = None
        self._capture_lock = threading.Lock()

        self._press_x = 0
        self._press_y = 0
        self._press_time = 0.0

        self._last_click_time = 0.0
        self._last_click_x = 0
        self._last_click_y = 0

    def start(self):
        """Inicia el listener en un hilo de fondo."""
        if self._listener is None:
            self._listener = mouse.Listener(
                on_click=self._on_click
            )
            self._listener.daemon = True
            self._listener.start()
            logger.info("Monitor de ratón iniciado correctamente.")

    def stop(self):
        """Detiene el listener."""
        if self._listener:
            self._listener.stop()
            self._listener = None
            logger.info("Monitor de ratón detenido.")

    def _on_click(self, x: int, y: int, button: mouse.Button, pressed: bool):
        if not self.enabled:
            return

        # Si se pulsa cualquier botón secundario, notificar clic fuera
        if button != mouse.Button.left:
            if pressed and self.on_click_outside:
                self.on_click_outside(int(x), int(y))
            return

        now = time.time()

        if pressed:
            self._press_x = int(x)
            self._press_y = int(y)
            self._press_time = now

            if self.on_click_outside:
                self.on_click_outside(int(x), int(y))
        else:
            release_x = int(x)
            release_y = int(y)

            # Distancia de arrastre
            dist = math.hypot(release_x - self._press_x, release_y - self._press_y)
            is_drag = dist >= self.drag_threshold_px

            # Doble clic sobre una palabra
            time_diff = now - self._last_click_time
            pos_diff = math.hypot(release_x - self._last_click_x, release_y - self._last_click_y)
            is_double_click = (time_diff < 0.45) and (pos_diff < 10)

            self._last_click_time = now
            self._last_click_x = release_x
            self._last_click_y = release_y

            if is_drag or is_double_click:
                logger.debug(f"Gesto detectado (drag={is_drag}, dist={dist:.1f}px, double_click={is_double_click}) en ({release_x}, {release_y})")
                threading.Thread(
                    target=self._capture_selection_worker,
                    args=(release_x, release_y),
                    daemon=True
                ).start()

    def capture_selected_text(self) -> str:
        """
        Captura de forma segura el texto actualmente seleccionado mediante Ctrl+C temporal,
        restaurando el portapapeles previo del usuario. Retorna '' si no hay selección nueva.
        """
        if not self._capture_lock.acquire(timeout=0.35):
            return ""
        try:
            seq_before = user32.GetClipboardSequenceNumber()
            prev_clipboard = ""
            try:
                prev_clipboard = pyperclip.paste()
            except Exception:
                pass

            simulate_ctrl_c()

            clipboard_changed = False
            for _ in range(25):
                time.sleep(0.01)
                if user32.GetClipboardSequenceNumber() != seq_before:
                    clipboard_changed = True
                    break

            if not clipboard_changed:
                time.sleep(0.06)

            new_text = ""
            for _ in range(5):
                try:
                    new_text = pyperclip.paste()
                    break
                except Exception:
                    time.sleep(0.02)

            html_md = ""
            if clipboard_changed:
                try:
                    raw_html = _read_clipboard_html()
                    if raw_html:
                        candidate_md = html_fragment_to_markdown(raw_html)
                        if candidate_md and _MD_STRUCTURE_RE.search(candidate_md):
                            html_md = candidate_md
                except Exception:
                    html_md = ""

            if clipboard_changed and prev_clipboard:
                time.sleep(0.02)
                try:
                    pyperclip.copy(prev_clipboard)
                except Exception:
                    pass

            if not new_text or not new_text.strip():
                return ""

            clean_text = html_md if html_md else new_text.strip()
            if (clean_text == prev_clipboard.strip()) and not clipboard_changed:
                return ""
            return clean_text
        finally:
            self._capture_lock.release()

    def _capture_selection_worker(self, x: int, y: int):
        if not self._capture_lock.acquire(blocking=False):
            return

        try:
            # Filtrar arrastres sobre barra de título o scrollbar
            if _is_window_chrome_drag(x, y):
                logger.debug("Gesto ignorado por estar en barra de título o scrollbar.")
                return

            # 1. Espera pequeña para que la aplicación actualice el resaltado de selección
            time.sleep(self.settle_delay_sec)

            # 2. Número de secuencia del portapapeles de Windows antes de copiar
            seq_before = user32.GetClipboardSequenceNumber()

            # Guardar portapapeles previo
            prev_clipboard = ""
            try:
                prev_clipboard = pyperclip.paste()
            except Exception:
                pass

            # 3. Enviar Ctrl+C
            simulate_ctrl_c()

            # 4. Esperar de forma reactiva hasta 250ms a que la app actualice el portapapeles
            clipboard_changed = False
            for _ in range(25):
                time.sleep(0.01)
                if user32.GetClipboardSequenceNumber() != seq_before:
                    clipboard_changed = True
                    break

            # 5. Si no cambió el número de secuencia, esperar un breve momento extra
            if not clipboard_changed:
                time.sleep(0.06)

            # 6. Leer el contenido del portapapeles (texto plano + HTML enriquecido si viene de navegador)
            new_text = ""
            for _ in range(5):
                try:
                    new_text = pyperclip.paste()
                    break
                except Exception:
                    time.sleep(0.02)

            html_md = ""
            if clipboard_changed:
                try:
                    raw_html = _read_clipboard_html()
                    if raw_html:
                        candidate_md = html_fragment_to_markdown(raw_html)
                        if candidate_md and _MD_STRUCTURE_RE.search(candidate_md):
                            html_md = candidate_md
                except Exception:
                    html_md = ""

            # 7. Restaurar el portapapeles original del usuario si cambió
            if clipboard_changed and prev_clipboard:
                time.sleep(0.02)
                try:
                    pyperclip.copy(prev_clipboard)
                except Exception:
                    pass

            if not new_text or not new_text.strip():
                logger.debug("No se capturó texto o la selección estaba vacía.")
                return

            clean_text = html_md if html_md else new_text.strip()

            # Si el texto es idéntico al previo y no cambió la secuencia, no hubo nueva selección
            if (clean_text == prev_clipboard.strip()) and not clipboard_changed:
                logger.debug("El texto es idéntico al que ya estaba copiado y no hubo copia nueva.")
                return

            logger.info(f"¡Texto seleccionado capturado con éxito! ({len(clean_text)} caracteres): {repr(clean_text[:40])}...")
            self.on_selection_detected(clean_text, x, y)
        finally:
            self._capture_lock.release()
