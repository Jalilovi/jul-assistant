import tkinter as tk
from dataclasses import replace
import unittest
from unittest.mock import patch

from jul.settings import Settings
from jul.ui import TrayApp


class WindowTests(unittest.TestCase):
    def test_small_panel_reserves_space_for_text_and_microphone(self):
        with (
            patch("jul.ui.acquire_instance", return_value=True),
            patch("jul.ui.get_preference", side_effect=lambda name, value: value),
            patch("jul.ui.listen_hotkey"),
            patch.object(Settings, "load", return_value=Settings(fullscreen=False, animations=False)),
            patch.object(TrayApp, "make_tray"),
        ):
            try:
                app = TrayApp()
            except tk.TclError as exc:
                self.skipTest(f"Tk display unavailable: {exc}")
        self.addCleanup(lambda: app.finish_shutdown() if app.root.winfo_exists() else None)
        for width, height in ((365, 440), (445, 585)):
            with self.subTest(width=width, height=height):
                app.root.geometry(f"{width}x{height}")
                app.root.update_idletasks()
                self.assertTrue(app.entry.winfo_ismapped())
                self.assertTrue(app.mic.winfo_ismapped())
                self.assertTrue(app.privacy.winfo_ismapped())
                self.assertGreater(app.entry.winfo_width(), 100)

        app.entry.insert(0, "240 * %15")
        app.send_text()
        event, result = app.events.get(timeout=3)
        self.assertEqual(event, "text_done")
        self.assertEqual(result.text, "Sonuç: 36")

        app.toggle_fullscreen()
        app.root.update_idletasks()
        self.assertTrue(app.root.attributes("-fullscreen"))
        self.assertTrue(app.entry.winfo_ismapped())
        app.open_settings()
        app.root.update_idletasks()
        self.assertTrue(app.settings_window.winfo_ismapped())
        app.settings_window.destroy()
        app.leave_fullscreen()
        app.root.update_idletasks()
        self.assertFalse(app.root.attributes("-fullscreen"))

        app.assistant.settings = replace(app.assistant.settings, animations=True)
        app.show_panel(waking=True)
        app.root.update_idletasks()
        self.assertTrue(app.wake_canvas.winfo_ismapped())
        self.assertIsNotNone(app.wake_animation_id)
        app.mode = "live"
        app.entry.insert(0, "Mikrofonumu kapatabilir misin?")
        with patch.object(app, "save_preference"):
            app.send_text()
        self.assertTrue(app.voice_stop.is_set())
        self.assertFalse(app.wake_enabled)
        self.assertTrue(app.text_inbox.empty())

        with patch.object(app, "finish_shutdown") as finish:
            app.shutdown()
            self.assertTrue(app.root.winfo_exists())
            finish.assert_not_called()
            app.fade_close(14)
            finish.assert_called_once()
