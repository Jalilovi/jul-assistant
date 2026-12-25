from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from jul.actions import ActionResult
from jul.assistant import Assistant
from jul.personal import Alerts, current_time
from jul.search import public_search
from jul.settings import Settings


class PersonalTests(unittest.TestCase):
    def test_identity_and_georgia_time_route_without_model(self):
        assistant = Assistant(Settings())
        self.assertIn("Sezo (Jalilovi)", assistant.chat("Seni kim yaptı?").text)
        self.assertIn("Sezo", assistant.chat("Səni kim yaradıb?").text)
        instant = datetime(2026, 12, 6, 14, 25, tzinfo=timezone.utc)
        with patch("jul.assistant.current_time", side_effect=lambda place: current_time(place, now=instant)):
            for message in ("Gürcistan’da saat kaç?", "İnternette ara mısın? Gürcistanda saat kaç?"):
                self.assertEqual(assistant.chat(message).text, "Gürcistan yerel saati 18:25.")

    def test_alert_survives_restart_and_fires_once(self):
        current = datetime(2026, 12, 6, 18, 10, tzinfo=timezone.utc)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "alerts.sqlite3"
            store = Alerts(path, now=lambda: current)
            assistant = Assistant(Settings(), alerts=store)
            self.assertIn("18:15", assistant.chat("Beş dakika sonra biyoloji çalışmayı hatırlat.").text)
            self.assertIn("07:00", assistant.chat("Yarın saat 07:00 için alarm kur.").text)
            self.assertIn("biyoloji", assistant.chat("Hatırlatıcıları listele.").text)
            self.assertIn("iptal", assistant.chat("Alarmı 2 iptal et.").text)
            self.assertEqual(store.pop_due(), [])
            current += timedelta(minutes=6)
            restarted = Alerts(path, now=lambda: current)
            self.assertEqual(restarted.pop_due(), [(1, "reminder", "biyoloji çalışmayı")])
            self.assertEqual(store.pop_due(), [])

    def test_only_affirmative_requests_create_alerts(self):
        now = datetime(2026, 12, 6, 18, 10, tzinfo=timezone.utc)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "alerts.sqlite3"
            assistant = Assistant(Settings(), alerts=Alerts(path, now=lambda: now))
            for message in (
                "Beş dakika sonra biyoloji çalışmayı hatırlatma.",
                "Yarın saat 07:00 alarm kurmak istemiyorum.",
                "Yarın saat 07:00 alarm kurmalı mıyım?",
            ):
                with self.subTest(message=message):
                    self.assertIsNone(assistant.local_request(message))
            self.assertFalse(path.exists())
            assistant.chat("Beş dakika sonra biyoloji çalışmayı hatırlatabilir misin?")
            result = assistant.chat("Yarın saat 07:00 için alarm kurabilir misin?")
            rows = assistant.alerts.list().text
            self.assertIn("biyoloji çalışmayı", rows)
            self.assertNotIn("hatırlatabilir misin", rows)
            self.assertIn("07:00", result.text)
            self.assertIn("Alarm", rows)

    def test_search_uses_sources_when_gemini_search_unavailable(self):
        assistant = Assistant(Settings(), search=Mock(return_value=ActionResult("Ulaşılamadı")))
        request = Mock(return_value={"pages": [
            {"title": "Python", "key": "Python", "excerpt": "<b>Programlama dili</b>"}
        ]})
        with patch("jul.assistant.public_search", side_effect=lambda q, key: public_search(q, key, request)):
            result = assistant.chat("İnternette Python arar mısın?")
            self.assertEqual(result.sources[0], ("Python", "https://tr.wikipedia.org/wiki/Python"))
            self.assertIn("Programlama dili", result.text)
            self.assertEqual(assistant.chat("Sen arar mısın?").text, result.text)
