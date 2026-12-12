"""
Aplicación Principal: Traductor Local Offline con Selección de Ratón y Popup Flotante.
100% privado, local y seguro.
Incluye:
- Protección contra instancias múltiples (Single Instance Guard).
- Soporte para 5 temas visuales configurables.
- Ajuste de opacidad / transparencia en vivo.
- Icono discreto y compacto cerca del cursor.
- Popup con auto-ajuste y arrastre por la pantalla.
"""

import os
import sys
import json
import time
import threading
import logging

_DLL_DIR_HANDLES = []


def _register_frozen_dll_dirs():
    """Registra _internal y todas las carpetas *.libs para evitar fallos de delvewheel (p. ej. _sentencepiece)."""
    if not getattr(sys, "frozen", False) or not hasattr(os, "add_dll_directory"):
        return
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    candidates = [base]
    try:
        for entry in os.listdir(base):
            full = os.path.join(base, entry)
            if os.path.isdir(full) and entry.endswith(".libs"):
                candidates.append(full)
    except OSError:
        pass
    for d in candidates:
        if os.path.isdir(d):
            try:
                _DLL_DIR_HANDLES.append(os.add_dll_directory(d))
            except OSError:
                pass


_register_frozen_dll_dirs()

if "--version" in sys.argv:
    print("TraductorLocal v2.0.1")
    sys.exit(0)

if "--check-imports" in sys.argv:
    try:
        from PyQt6 import QtWidgets  # noqa: F401
        import ctranslate2  # noqa: F401
        import sentencepiece as _spm
        _spm.SentencePieceProcessor()
        import argostranslate.package  # noqa: F401
        import pynput.keyboard  # noqa: F401
        import translator_engine  # noqa: F401
        print("IMPORTS_OK", flush=True)
        sys.exit(0)
    except Exception as exc:
        print(f"IMPORT_CHECK_FAILED: {exc}", flush=True)
        sys.exit(1)

if "--prepare-models" in sys.argv:
    try:
        from translator_engine import LocalTranslator
        _prep = LocalTranslator(on_status_changed=lambda m: print(m, flush=True))
        _prep._load_or_install_models()
        sys.exit(0 if _prep.is_ready else 1)
    except Exception as exc:
        print(f"Error preparando modelos: {exc}", flush=True)
        sys.exit(1)

IS_FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if IS_FROZEN else __file__))
if IS_FROZEN:
    _local_app = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    USER_DATA_DIR = os.path.join(_local_app, "SuiteIALocal", "TraductorLocal")
    os.makedirs(USER_DATA_DIR, exist_ok=True)
else:
    USER_DATA_DIR = APP_DIR

os.chdir(USER_DATA_DIR if IS_FROZEN else APP_DIR)
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

LOG_FILE = os.path.join(USER_DATA_DIR, "traductor.log")
log_handlers = [logging.FileHandler(LOG_FILE, encoding="utf-8", mode="a")]
if sys.stdout is not None:
    log_handlers.append(logging.StreamHandler(sys.stdout))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=log_handlers
)
logger = logging.getLogger("TraductorLocal.Main")

from PyQt6.QtCore import Qt, QObject, pyqtSignal, QPoint, QTimer
from PyQt6.QtWidgets import (
    QApplication, QSystemTrayIcon, QMenu, QWidget,
    QVBoxLayout, QHBoxLayout, QTextEdit, QPushButton, QLabel,
    QFrame, QComboBox, QSlider, QGroupBox, QCheckBox
)
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QCloseEvent, QCursor
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from translator_engine import LocalTranslator
from mouse_monitor import SelectionMonitor
from floating_button import FloatingTranslateButton
from popup_window import TranslationPopup
from theme_config import THEMES, load_config, save_config, get_theme_data
from window_utils import VirtualDesktopHelper, ensure_widget_on_screen
from glossary_manager import GlossaryManager
from glossary_dialog import GlossaryDialog
from history_manager import TranslationHistoryManager
from hotkey_manager import GlobalHotkeyManager, HOTKEY_PRESETS

SOCKET_NAME = "TraductorLocal_SingleInstance_2026"

def ensure_single_instance(app, on_activate_cb, on_quit_cb=None) -> bool:
    """
    Verifica si ya existe otra instancia del programa en ejecución.
    - Si existe: le envía la señal 'ACTIVATE' para traer la ventana existente al frente y retorna False.
    - Si es la primera instancia: crea el servidor local y retorna True.
    """
    test_socket = QLocalSocket()
    test_socket.connectToServer(SOCKET_NAME)
    if test_socket.waitForConnected(800):
        logger.info("Ya existe otra instancia en ejecución. Enviando comando de activación...")
        test_socket.write(b"ACTIVATE")
        test_socket.flush()
        test_socket.waitForBytesWritten(500)
        # Esperar confirmación (ACK) o cierre del servidor para evitar cerrar el Named Pipe
        # antes de que la instancia existente alcance a leer el comando en Windows.
        test_socket.waitForReadyRead(500)
        test_socket.disconnectFromServer()
        if test_socket.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            test_socket.waitForDisconnected(300)
        return False

    # Limpiar posibles sockets huérfanos tras cierres forzados
    QLocalServer.removeServer(SOCKET_NAME)
    server = QLocalServer()
    if server.listen(SOCKET_NAME):
        def handle_connection():
            while server.hasPendingConnections():
                client = server.nextPendingConnection()
                if not client:
                    continue
                try:
                    if client.bytesAvailable() > 0 or client.waitForReadyRead(500):
                        data = client.readAll().data().decode("utf-8", errors="ignore")
                        client.write(b"OK")
                        client.flush()
                        client.waitForBytesWritten(200)
                        if "QUIT" in data:
                            logger.info("Recibida orden de cierre remoto (QUIT).")
                            if on_quit_cb:
                                on_quit_cb()
                            else:
                                app.quit()
                        elif "ACTIVATE" in data:
                            logger.info("Recibida petición de activación desde otra instancia. Mostrando ventana...")
                            on_activate_cb()
                    else:
                        logger.warning("Conexión IPC recibida sin datos; activando ventana por defecto.")
                        on_activate_cb()
                finally:
                    client.disconnectFromServer()
                    client.deleteLater()
        server.newConnection.connect(handle_connection)
        app._instance_server = server
        return True
    return True

class SignalBridge(QObject):
    selection_detected = pyqtSignal(str, int, int)
    click_outside = pyqtSignal(int, int)
    translation_ready = pyqtSignal(str, str, str, str, QPoint)
    status_changed = pyqtSignal(str)
    hotkey_triggered = pyqtSignal()

class MainWindow(QWidget):
    """Ventana principal que incluye traducción manual y el panel de configuración de apariencia."""
    theme_updated = pyqtSignal(dict)
    opacity_updated = pyqtSignal(int)
    history_toggled = pyqtSignal(bool)
    open_history_requested = pyqtSignal()
    hotkey_changed = pyqtSignal(str)

    def __init__(self, translator: LocalTranslator, config: dict, on_minimize_to_tray_cb, on_quit_cb=None, glossary_manager=None, history_manager=None):
        super().__init__()
        self.translator = translator
        self.config = config
        self.glossary_manager = glossary_manager if glossary_manager is not None else GlossaryManager(
            self.config.get("glossary_library_path") or None
        )
        self.history_manager = history_manager
        self.on_minimize_to_tray_cb = on_minimize_to_tray_cb
        self.on_quit_cb = on_quit_cb

        self.setWindowTitle("Traductor Local Offline (EN ➔ ES / ES ➔ EN)")
        self.setWindowIcon(QIcon(create_tray_icon_pixmap()))
        self.resize(580, 520)
        self._init_ui()
        self.apply_theme(get_theme_data(self.config.get("theme", "Oscuro Clásico (Carbón)")))

    def _init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(12)

        # Banner informativo de estado
        self.banner = QFrame(self)
        self.banner.setObjectName("banner")
        banner_layout = QVBoxLayout(self.banner)
        banner_layout.setContentsMargins(12, 10, 12, 10)
        banner_layout.setSpacing(4)

        status_lbl = QLabel("🟢 TRADUCTOR LOCAL ACTIVO (OFFLINE / 100% PRIVADO)")
        status_lbl.setStyleSheet("color: #10b981; font-weight: bold; font-size: 13px;")
        banner_layout.addWidget(status_lbl)

        self.help_lbl = QLabel(
            "• Selecciona cualquier texto con el ratón en cualquier ventana para ver el icono [文A].\n"
            "• El popup se auto-ajusta al tamaño del texto y puedes arrastrarlo desde la barra superior."
        )
        self.help_lbl.setStyleSheet("font-size: 11px; line-height: 1.4;")
        banner_layout.addWidget(self.help_lbl)
        main_layout.addWidget(self.banner)

        # --- SECCIÓN: CONFIGURACIÓN VISUAL (TEMAS Y TRANSPARENCIA) ---
        self.config_box = QGroupBox("🎨 Configuración Visual y Apariencia", self)
        config_layout = QVBoxLayout(self.config_box)
        config_layout.setContentsMargins(12, 12, 12, 12)
        config_layout.setSpacing(10)

        # Selector de Tema
        theme_row = QHBoxLayout()
        theme_lbl = QLabel("Tema de color:")
        theme_lbl.setStyleSheet("font-weight: bold;")
        self.theme_combo = QComboBox(self)
        for theme_name in THEMES.keys():
            self.theme_combo.addItem(theme_name)

        curr_theme = self.config.get("theme", "Oscuro Clásico (Carbón)")
        idx = self.theme_combo.findText(curr_theme)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)
        self.theme_combo.currentTextChanged.connect(self._on_theme_changed)

        theme_row.addWidget(theme_lbl)
        theme_row.addWidget(self.theme_combo, 1)
        config_layout.addLayout(theme_row)

        # Selector de Opacidad/Transparencia
        opacity_row = QHBoxLayout()
        opacity_lbl = QLabel("Opacidad del popup:")
        opacity_lbl.setStyleSheet("font-weight: bold;")

        curr_opacity = self.config.get("opacity", 94)
        self.opacity_val_lbl = QLabel(f"{curr_opacity}%")
        self.opacity_val_lbl.setFixedWidth(40)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal, self)
        self.opacity_slider.setRange(70, 100)
        self.opacity_slider.setValue(curr_opacity)
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)

        opacity_row.addWidget(opacity_lbl)
        opacity_row.addWidget(self.opacity_slider, 1)
        opacity_row.addWidget(self.opacity_val_lbl)
        config_layout.addLayout(opacity_row)

        # Biblioteca de Glosario compartida + opción de conservar términos sin traducir
        glossary_row = QHBoxLayout()
        self.btn_glossary = QPushButton("📖 Biblioteca de Glosario...", self)
        self.btn_glossary.clicked.connect(self._open_glossary_dialog)
        glossary_row.addWidget(self.btn_glossary)

        self.chk_protect_glossary = QCheckBox("Conservar términos del glosario sin traducir", self)
        self.chk_protect_glossary.setChecked(bool(self.config.get("protect_glossary_terms", False)))
        self.chk_protect_glossary.toggled.connect(self._on_protect_glossary_toggled)
        glossary_row.addWidget(self.chk_protect_glossary, 1)
        config_layout.addLayout(glossary_row)

        # Historial persistente en Markdown + Atajo global configurable
        history_row = QHBoxLayout()
        self.chk_history = QCheckBox("Guardar historial (.md)", self)
        self.chk_history.setChecked(bool(self.config.get("history_enabled", True)))
        self.chk_history.toggled.connect(self._on_history_toggled)
        history_row.addWidget(self.chk_history)

        self.btn_open_history = QPushButton("📄 Abrir Historial (.md)", self)
        self.btn_open_history.clicked.connect(self.open_history_requested.emit)
        history_row.addWidget(self.btn_open_history)

        history_row.addStretch()

        hotkey_lbl = QLabel("Atajo global:")
        hotkey_lbl.setStyleSheet("font-weight: bold;")
        history_row.addWidget(hotkey_lbl)

        self.hotkey_combo = QComboBox(self)
        for preset in HOTKEY_PRESETS:
            self.hotkey_combo.addItem(preset)
        curr_hotkey = str(self.config.get("global_hotkey", "Ctrl+Alt+T") or "Ctrl+Alt+T")
        h_idx = self.hotkey_combo.findText(curr_hotkey)
        if h_idx >= 0:
            self.hotkey_combo.setCurrentIndex(h_idx)
        self.hotkey_combo.currentTextChanged.connect(self._on_hotkey_combo_changed)
        history_row.addWidget(self.hotkey_combo)
        config_layout.addLayout(history_row)

        main_layout.addWidget(self.config_box)

        # --- SECCIÓN: PRUEBA MANUAL DE TRADUCCIÓN ---
        self.manual_lbl = QLabel("Prueba rápida manual:")
        main_layout.addWidget(self.manual_lbl)

        self.input_edit = QTextEdit(self)
        self.input_edit.setPlaceholderText("Escribe o pega texto en inglés o español para probar...")
        self.input_edit.setMaximumHeight(75)
        main_layout.addWidget(self.input_edit)

        btn_row = QHBoxLayout()
        self.btn_translate = QPushButton("Traducir Ahora", self)
        self.btn_translate.clicked.connect(self._do_translate)
        btn_row.addWidget(self.btn_translate)

        self.btn_minimize = QPushButton("Minimizar a la Bandeja", self)
        self.btn_minimize.clicked.connect(self.hide)
        btn_row.addWidget(self.btn_minimize)
        btn_row.addStretch()

        self.btn_quit = QPushButton("Salir", self)
        self.btn_quit.clicked.connect(self._request_quit)
        btn_row.addWidget(self.btn_quit)
        main_layout.addLayout(btn_row)

        self.res_lbl = QLabel("Resultado:")
        main_layout.addWidget(self.res_lbl)

        self.output_edit = QTextEdit(self)
        self.output_edit.setReadOnly(True)
        self.output_edit.setMaximumHeight(85)
        main_layout.addWidget(self.output_edit)

    def _on_theme_changed(self, theme_name: str):
        self.config["theme"] = theme_name
        save_config(self.config)
        theme_data = get_theme_data(theme_name)
        self.apply_theme(theme_data)
        self.theme_updated.emit(theme_data)

    def _on_opacity_slider_changed(self, val: int):
        self.config["opacity"] = val
        self.opacity_val_lbl.setText(f"{val}%")
        save_config(self.config)
        self.opacity_updated.emit(val)

    def _on_protect_glossary_toggled(self, checked: bool):
        self.config["protect_glossary_terms"] = bool(checked)
        save_config(self.config)
        self.translator.set_protect_glossary_terms(bool(checked))

    def _on_history_toggled(self, checked: bool):
        self.config["history_enabled"] = bool(checked)
        save_config(self.config)
        self.history_toggled.emit(bool(checked))

    def _on_hotkey_combo_changed(self, hotkey_spec: str):
        self.config["global_hotkey"] = hotkey_spec
        save_config(self.config)
        self.hotkey_changed.emit(hotkey_spec)

    def _open_glossary_dialog(self):
        theme_map = {
            "Oscuro Clásico (Carbón)": "dark_carbon",
            "Oscuro Gris (Grafito / Slate)": "dark_slate",
            "Oscuro Café (Moca Cálido)": "dark_mocha",
            "Oscuro Noche (Midnight Azul)": "midnight",
            "Claro Suave (Nord Minimal)": "nord_light",
        }
        t_key = theme_map.get(self.config.get("theme", ""), "dark_carbon")
        dlg = GlossaryDialog(self.glossary_manager, theme_key=t_key)
        dlg.library_changed.connect(lambda: self.translator.set_glossary_manager(self.glossary_manager))
        dlg.exec()

    def apply_theme(self, theme: dict):
        bg = theme.get("bg", "#18181b")
        card_bg = theme.get("card_bg", "#121214")
        input_bg = theme.get("input_bg", "#09090b")
        border = theme.get("border", "#27272a")
        border_focus = theme.get("border_focus", "#52525b")
        text_primary = theme.get("text_primary", "#f4f4f5")
        text_secondary = theme.get("text_secondary", "#a1a1aa")
        btn_bg = theme.get("btn_bg", "#27272a")
        btn_hover = theme.get("btn_hover", "#3f3f46")
        btn_text = theme.get("btn_text", "#e4e4e7")
        badge_bg = theme.get("badge_bg", "#3f3f46")

        self.setStyleSheet(f"""
            QWidget {{
                background-color: {bg};
                color: {text_primary};
                font-family: 'Segoe UI', sans-serif;
            }}
            QGroupBox {{
                background-color: {card_bg};
                border: 1px solid {border};
                border-radius: 8px;
                font-weight: bold;
                margin-top: 10px;
                padding-top: 10px;
                color: {text_primary};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 4px;
            }}
            QFrame#banner {{
                background-color: {card_bg};
                border: 1px solid {border};
                border-radius: 8px;
            }}
            QTextEdit {{
                background-color: {input_bg};
                color: {text_primary};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 6px;
                font-size: 13px;
            }}
            QTextEdit:focus {{
                border: 1px solid {border_focus};
            }}
            QComboBox {{
                background-color: {btn_bg};
                color: {btn_text};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 5px 10px;
                font-size: 12px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {card_bg};
                color: {text_primary};
                selection-background-color: {btn_hover};
                border: 1px solid {border};
            }}
            QPushButton {{
                background-color: {btn_bg};
                color: {btn_text};
                font-weight: bold;
                border: 1px solid {border};
                border-radius: 6px;
                padding: 7px 14px;
                font-size: 12px;
            }}
            QPushButton:hover {{
                background-color: {btn_hover};
                border: 1px solid {border_focus};
                color: {text_primary};
            }}
            QSlider::groove:horizontal {{
                border: 1px solid {border};
                height: 6px;
                background: {input_bg};
                border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{
                background: {badge_bg};
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                background: {text_primary};
                border: 1px solid {border};
                width: 16px;
                margin-top: -5px;
                margin-bottom: -5px;
                border-radius: 8px;
            }}
        """)
        self.help_lbl.setStyleSheet(f"color: {text_secondary}; font-size: 11px; line-height: 1.4;")

    def _do_translate(self):
        txt = self.input_edit.toPlainText().strip()
        if not txt:
            return
        self.output_edit.setPlainText("Traduciendo localmente...")
        threading.Thread(target=self._worker, args=(txt,), daemon=True).start()

    def _worker(self, txt: str):
        res, src, dst = self.translator.translate(txt)
        if self.history_manager is not None and bool(self.config.get("history_enabled", True)):
            self.history_manager.append_entry(txt, res, src, dst, origin="manual")
        QTimer.singleShot(0, lambda: self.output_edit.setPlainText(f"[{src.upper()} ➔ {dst.upper()}]\n{res}"))

    def _request_quit(self):
        if self.on_quit_cb:
            self.on_quit_cb()
        else:
            QApplication.quit()

    def closeEvent(self, event: QCloseEvent):
        event.ignore()
        self.hide()
        if self.on_minimize_to_tray_cb:
            self.on_minimize_to_tray_cb()

def create_tray_icon_pixmap(color_hex: str = "#27272a") -> QPixmap:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color_hex))
    painter.setPen(QColor("#52525b"))
    painter.drawRoundedRect(2, 2, 28, 28, 8, 8)

    painter.setPen(QColor("#f4f4f5"))
    painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "文")
    painter.end()
    return pixmap

class ApplicationManager:
    def __init__(self, app: QApplication):
        self.app = app
        self.config = load_config()
        self.active_theme = get_theme_data(self.config.get("theme", "Oscuro Clásico (Carbón)"))
        self.is_incognito = False
        self._runtime_status_path = self._get_runtime_status_path()

        self.bridge = SignalBridge()

        # Biblioteca compartida de glosario (externa al repositorio)
        self.glossary_manager = GlossaryManager(self.config.get("glossary_library_path") or None)
        self.history_manager = TranslationHistoryManager(self.config.get("history_file") or None)

        # Componentes
        self.translator = LocalTranslator(
            on_status_changed=self._on_translator_status,
            glossary_manager=self.glossary_manager,
            protect_glossary_terms=bool(self.config.get("protect_glossary_terms", False)),
        )
        self.floating_btn = FloatingTranslateButton(theme_data=self.active_theme)
        self.popup = TranslationPopup(
            theme_data=self.active_theme,
            opacity_percent=self.config.get("opacity", 94)
        )
        self.main_window = MainWindow(
            self.translator,
            self.config,
            on_minimize_to_tray_cb=self._show_tray_hint,
            on_quit_cb=self._quit,
            glossary_manager=self.glossary_manager,
            history_manager=self.history_manager,
        )

        # Conectar cambios de tema, opacidad y configuración en vivo
        self.main_window.theme_updated.connect(self._handle_theme_change)
        self.main_window.opacity_updated.connect(self.popup.set_popup_opacity)
        self.main_window.open_history_requested.connect(self.history_manager.open_history_file)
        self.main_window.hotkey_changed.connect(self._handle_hotkey_changed)

        # Conectar señales del puente
        self.bridge.selection_detected.connect(self._handle_selection)
        self.bridge.click_outside.connect(self._handle_click_outside)
        self.bridge.translation_ready.connect(self._handle_translation_ready)
        self.bridge.hotkey_triggered.connect(self._on_global_hotkey_triggered)

        # Conectar eventos de widgets
        self.floating_btn.clicked_translate.connect(self._on_button_clicked)
        self.popup.request_retranslate.connect(self._on_retranslate_requested)

        # Monitor de mouse y atajo global configurable
        self.monitor = SelectionMonitor(
            on_selection_detected=lambda txt, x, y: self.bridge.selection_detected.emit(txt, x, y),
            on_click_outside=lambda x, y: self.bridge.click_outside.emit(x, y)
        )
        self.hotkey_manager = GlobalHotkeyManager(
            self.config.get("global_hotkey", "Ctrl+Alt+T"),
            on_trigger=lambda: self.bridge.hotkey_triggered.emit(),
        )

        self._setup_tray()
        self._publish_runtime_status()

    @staticmethod
    def _get_runtime_status_path() -> str:
        base_dir = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        status_dir = os.path.join(base_dir, "SuiteIALocal")
        try:
            os.makedirs(status_dir, exist_ok=True)
        except Exception:
            pass
        return os.path.join(status_dir, "status_traductor_local.json")

    def _publish_runtime_status(self, state_override: str = ""):
        if not self._runtime_status_path:
            return
        if state_override:
            state_val = state_override
        elif not self.monitor.enabled:
            state_val = "paused"
        else:
            state_val = "active"
        payload = {
            "app_id": "traductor_local",
            "state": state_val,
            "elapsed_seconds": 0,
            "is_paused": bool(not self.monitor.enabled),
            "is_incognito": bool(self.is_incognito),
            "bg_jobs": 0,
            "pid": os.getpid(),
            "updated_at": time.time(),
        }
        tmp_path = f"{self._runtime_status_path}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp_path, self._runtime_status_path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass

    def enter_incognito_mode(self):
        self.is_incognito = True
        self.main_window.hide()
        self.floating_btn.hide_button()
        if hasattr(self, "tray") and self.tray:
            self.tray.setToolTip("Traductor Local")
        self._publish_runtime_status()
        logger.info("Modo incógnito activado en Traductor Local.")

    def activate_main_window(self):
        """Restaura y enfoca la ventana principal cuando se intenta abrir una segunda instancia."""
        if self.is_incognito:
            self.is_incognito = False
            if hasattr(self, "tray") and self.tray:
                self.tray.setToolTip("Traductor Local Offline (EN ➔ ES / ES ➔ EN)")
            self._publish_runtime_status()
        ensure_widget_on_screen(self.main_window, prefer_cursor_screen=True, bottom_docked=False)
        VirtualDesktopHelper.move_widget_to_current_desktop(self.main_window, activate=True)
        self.main_window.setWindowState(
            (self.main_window.windowState() & ~Qt.WindowState.WindowMinimized)
            | Qt.WindowState.WindowActive
        )
        self.main_window.show()
        self.main_window.showNormal()
        self.main_window.raise_()
        self.main_window.activateWindow()
        # En Windows, evitar que la ventana quede detrás de otras al activarse desde otro proceso
        if sys.platform == "win32":
            try:
                import ctypes
                hwnd = int(self.main_window.winId())
                HWND_TOPMOST = -1
                HWND_NOTOPMOST = -2
                SWP_NOMOVE = 0x0002
                SWP_NOSIZE = 0x0001
                SWP_SHOWWINDOW = 0x0040
                ctypes.windll.user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
                ctypes.windll.user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
            except Exception:
                pass

    def _handle_theme_change(self, theme_data: dict):
        self.active_theme = theme_data
        self.floating_btn.apply_theme(theme_data)
        self.popup.apply_theme(theme_data)
        self.tray.setIcon(QIcon(create_tray_icon_pixmap(theme_data.get("badge_bg", "#27272a"))))

    def _show_tray_hint(self):
        if self.is_incognito:
            return
        self.tray.showMessage(
            "Traductor Local",
            "El traductor sigue funcionando en segundo plano. Selecciona texto en cualquier ventana para traducir.",
            QSystemTrayIcon.MessageIcon.Information,
            2500
        )

    def _on_translator_status(self, msg: str):
        logger.info(f"Estado del motor: {msg}")
        self.bridge.status_changed.emit(msg)

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self.app)
        self.tray.setIcon(QIcon(create_tray_icon_pixmap(self.active_theme.get("badge_bg", "#27272a"))))
        self.tray.setToolTip("Traductor Local Offline (EN ➔ ES / ES ➔ EN)")

        menu = QMenu()

        show_action = menu.addAction("Abrir configuración y traductor...")
        show_action.triggered.connect(self.activate_main_window)

        history_action = menu.addAction("📄 Abrir Historial (.md)")
        history_action.triggered.connect(self.history_manager.open_history_file)

        incog_action = menu.addAction("🕶️ Modo Incógnito (Ocultar alertas)")
        incog_action.triggered.connect(self.enter_incognito_mode)

        menu.addSeparator()

        self.status_action = menu.addAction("🟢 Monitoreo de ratón activo")
        self.status_action.setEnabled(False)

        self.toggle_action = menu.addAction("Pausar captura de ratón")
        self.toggle_action.triggered.connect(self._toggle_monitor)

        menu.addSeparator()

        quit_action = menu.addAction("Salir del Traductor")
        quit_action.triggered.connect(self._quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.main_window.isVisible():
                self.main_window.hide()
            else:
                self.activate_main_window()

    def _toggle_monitor(self):
        if self.monitor.enabled:
            self.monitor.enabled = False
            self.toggle_action.setText("Reanudar captura de ratón")
            self.status_action.setText("🟡 Monitoreo pausado")
            self.floating_btn.hide_button()
            logger.info("Monitoreo de ratón pausado por el usuario.")
        else:
            self.monitor.enabled = True
            self.toggle_action.setText("Pausar captura de ratón")
            self.status_action.setText("🟢 Monitoreo de ratón activo")
            logger.info("Monitoreo de ratón reanudado por el usuario.")
        self._publish_runtime_status()

    def _handle_selection(self, text: str, x: int, y: int):
        if not text or len(text.strip()) < 1:
            return
        logger.info(f"Mostrando botón flotante en ({x}, {y}) para texto: {repr(text[:30])}...")
        self.floating_btn.show_at(text, x, y)

    def _handle_click_outside(self, x: int, y: int):
        if self.floating_btn.isVisible():
            btn_rect = self.floating_btn.geometry()
            if not btn_rect.contains(x, y):
                self.floating_btn.hide_button()

        if self.popup.isVisible() and not self.popup.is_pinned:
            popup_rect = self.popup.geometry()
            if not popup_rect.contains(x, y):
                self.popup.dismiss_if_unpinned()

    def _on_button_clicked(self, text: str, pos: QPoint):
        logger.info(f"Clic en botón flotante para traducir: {repr(text[:30])}...")
        self.popup.was_manually_moved = False
        self.popup.set_loading(text, pos)
        threading.Thread(target=self._translate_worker, args=(text, None, pos), daemon=True).start()

    def _on_retranslate_requested(self, text: str, forced_source: str):
        pos = self.popup.pos()
        self.popup.set_loading(text, pos)
        threading.Thread(target=self._translate_worker, args=(text, forced_source, pos), daemon=True).start()

    def _translate_worker(self, text: str, forced_source: str, pos: QPoint):
        translated, src, dst = self.translator.translate(text, forced_source)
        logger.info(f"Traducción completada [{src} -> {dst}]: {repr(translated[:40])}...")
        self.bridge.translation_ready.emit(text, translated, src, dst, pos)

    def _handle_hotkey_changed(self, hotkey_spec: str):
        self.hotkey_manager.set_hotkey(hotkey_spec)

    def _on_global_hotkey_triggered(self):
        pos = QCursor.pos()

        def _capture_and_translate():
            selected = self.monitor.capture_selected_text()
            if selected:
                QTimer.singleShot(0, lambda: self._on_button_clicked(selected, pos))
            else:
                QTimer.singleShot(0, self.activate_main_window)

        threading.Thread(target=_capture_and_translate, daemon=True).start()

    def _handle_translation_ready(self, orig: str, trans: str, src: str, dst: str, pos: QPoint):
        self.popup.display_translation(orig, trans, src, dst, pos)
        if bool(self.config.get("history_enabled", True)):
            self.history_manager.append_entry(orig, trans, src, dst, origin="popup")

    def start(self):
        self.monitor.start()
        self.hotkey_manager.start()
        self.translator.initialize_models_async()

        self.activate_main_window()

        logger.info("Aplicación iniciada. Esperando interacciones...")
        return self.app.exec()

    def _quit(self):
        logger.info("Cerrando Traductor Local...")
        self._publish_runtime_status(state_override="closed")
        self.hotkey_manager.stop()
        self.monitor.stop()
        self.app.quit()

if __name__ == "__main__":
    logger.info("=== INICIANDO PROCESO TRADUCTOR LOCAL ===")

    # Identificador explícito de aplicación para la barra de tareas de Windows
    try:
        import ctypes
        myappid = "traductorlocal.offline.app.1"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(create_tray_icon_pixmap()))

    manager = None

    def on_activate():
        if manager:
            manager.activate_main_window()

    def on_quit():
        if manager:
            manager._quit()
        else:
            app.quit()

    # Protección de Instancia Única
    if not ensure_single_instance(app, on_activate, on_quit_cb=on_quit):
        logger.info("Ya había una instancia corriendo. Esta segunda instancia se cierra de inmediato.")
        sys.exit(0)

    manager = ApplicationManager(app)
    sys.exit(manager.start())
