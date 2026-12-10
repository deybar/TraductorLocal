"""
Pruebas automatizadas para Issue #1 de TraductorLocal:
- TranslationHistoryManager (append, parseo reciente, clear en directorio temporal)
- normalize_to_pynput y ciclo de vida de GlobalHotkeyManager
- Instanciación headless de MainWindow con controles de historial y atajo global
"""

import os
import tempfile
import unittest

from PyQt6.QtWidgets import QApplication

from history_manager import TranslationHistoryManager
from hotkey_manager import GlobalHotkeyManager, HOTKEY_PRESETS, normalize_to_pynput
from main import MainWindow
from theme_config import DEFAULT_CONFIG
from translator_engine import LocalTranslator


class TestHistoryAndHotkey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls._app = QApplication.instance() or QApplication([])

    def test_history_manager_append_read_clear(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            hist_path = os.path.join(tmpdir, "historial_test.md")
            hm = TranslationHistoryManager(filepath=hist_path)

            ok1 = hm.append_entry(
                "Latency remains stable across channels.",
                "La latencia se mantiene estable entre canales.",
                "en",
                "es",
                origin="popup",
            )
            ok2 = hm.append_entry(
                "Prueba de captura manual.",
                "Manual capture test.",
                "es",
                "en",
                origin="manual",
            )
            self.assertTrue(ok1 and ok2)
            self.assertTrue(os.path.exists(hist_path))

            recent = hm.get_recent_entries(limit=10)
            self.assertEqual(len(recent), 2)
            self.assertEqual(recent[0]["origin"], "manual")
            self.assertEqual(recent[1]["origin"], "popup")
            self.assertIn("Latency remains stable", recent[1]["original"])

            self.assertTrue(hm.clear_history())
            self.assertEqual(hm.get_recent_entries(), [])

    def test_hotkey_normalization_and_lifecycle(self):
        self.assertEqual(normalize_to_pynput("Ctrl+Alt+T"), "<ctrl>+<alt>+t")
        self.assertEqual(normalize_to_pynput("Ctrl+Shift+T"), "<ctrl>+<shift>+t")
        self.assertEqual(normalize_to_pynput("Ctrl+Alt+Q"), "<ctrl>+<alt>+q")
        self.assertIsNone(normalize_to_pynput("Desactivado"))
        self.assertIsNone(normalize_to_pynput(""))
        self.assertIsNone(normalize_to_pynput("InvalidKeyOnly"))

        mgr = GlobalHotkeyManager("Desactivado", on_trigger=lambda: None)
        self.assertFalse(mgr.start())
        mgr.set_hotkey("Ctrl+Alt+T")
        mgr.stop()
        self.assertFalse(mgr.is_active)

    def test_main_window_controls_headless(self):
        cfg = dict(DEFAULT_CONFIG)
        translator = LocalTranslator()
        win = MainWindow(translator, cfg, on_minimize_to_tray_cb=lambda: None)
        self.assertTrue(win.chk_history.isChecked())
        items = [win.hotkey_combo.itemText(i) for i in range(win.hotkey_combo.count())]
        self.assertEqual(items, HOTKEY_PRESETS)
        win.close()


if __name__ == "__main__":
    unittest.main()
