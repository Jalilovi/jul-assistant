from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from jul.actions import ActionError, ActionResult, calculate, open_app, weather
from jul.assistant import Assistant
from jul.settings import Settings
from jul.voice import LiveConversation, Playback, append_transcript


class CalculatorTests(unittest.TestCase):
    def test_basic_percent_and_decimal(self):
        self.assertEqual(calculate("(120 + 80) * %15"), 30)
        self.assertEqual(calculate("25% * 80"), 20)
        self.assertEqual(calculate("1,5 + 2"), 3.5)

    def test_unsafe_syntax_and_invalid_arithmetic(self):
        for expression in ("__import__('os')", "2 ** 80", "4 / 0", "3 // 2"):
            with self.subTest(expression=expression), self.assertRaises(ActionError):
                calculate(expression)


class ToolTests(unittest.TestCase):
    def test_routes_offline_requests(self):
        launch = Mock(return_value=ActionResult("Açıldı"))
        search = Mock(return_value=ActionResult("Araştırma"))
        assistant = Assistant(Settings(), search=search, launch=launch)
        self.assertEqual(assistant.chat("240 * %15").text, "Sonuç: 36")
        self.assertEqual(assistant.chat("Not Defteri aç").text, "Açıldı")
        launch.assert_called_once_with("not defteri")
        assistant.chat("Webde Python hakkında araştır")
        search.assert_called_once_with("Python hakkında")
        self.assertEqual(assistant.dispatch("shell", {}).text, "Bu araç kullanılamıyor.")

    def test_weather_city_is_kept_for_followup(self):
        forecast = Mock(return_value=ActionResult("Hava sonucu"))
        assistant = Assistant(Settings(), forecast=forecast)
        assistant.chat("Tiflis’te bugün hava nasıl?")
        assistant.chat("Peki yarın?")
        self.assertEqual([call.args for call in forecast.call_args_list],
                         [("Tiflis", "bugün"), ("Tiflis", "yarın")])
        voice = LiveConversation(assistant, Mock(), Event(), Queue())
        assistant.dispatch("weather", {"city": "", "day": "yarın"})
        self.assertEqual(forecast.call_args.args, ("Tiflis", "yarın"))
        self.assertIs(voice.assistant, assistant)

    def test_weather_network_error_preserves_calculator(self):
        def failing_forecast(city, day):
            return weather(city, day, fetch=Mock(side_effect=URLError("offline")))

        assistant = Assistant(Settings(), forecast=failing_forecast)
        self.assertIn("ulaşamadım", assistant.chat("Tiflis hava nasıl?").text)
        self.assertEqual(assistant.chat("2 + 2").text, "Sonuç: 4")

    def test_forecast_card_and_city_alias(self):
        fake = Mock(side_effect=[
            {"results": [{"name": "Tbilisi", "latitude": 41.7, "longitude": 44.8}]},
            {"daily": {"temperature_2m_min": [4, 5], "temperature_2m_max": [10, 12],
                       "weather_code": [0, 2]}},
        ])
        result = weather("Tiflis", "yarın", fetch=fake)
        self.assertEqual(fake.call_args_list[0].args[1]["name"], "Tbilisi")
        self.assertEqual(result.card, ("Tiflis", "Yarın · parçalı bulutlu", "5–12 °C"))

    def test_only_catalogued_application_can_launch(self):
        launch = Mock()
        apps = {"not defteri": Path("fake/notepad.exe"), "visual studio": Path("fake/vs.lnk"),
                "visual studio code": Path("fake/code.lnk")}
        open_app("Not Defteri", apps, launch)
        launch.assert_called_once_with(str(apps["not defteri"]))
        for query in ("cmd.exe /c echo", "visual", "https://example.com"):
            with self.assertRaises(ActionError):
                open_app(query, apps, launch)
        self.assertEqual(launch.call_count, 1)


class VoiceTests(unittest.TestCase):
    def test_transcript_and_playback(self):
        self.assertEqual(append_transcript("Peki", " yarın?"), "Peki yarın?")
        playback = Playback()
        playback.add(b"abcd")
        first, second = bytearray(2), bytearray(3)
        playback.callback(first, 1, None, None)
        playback.callback(second, 1, None, None)
        self.assertEqual(first, b"ab")
        self.assertEqual(second, b"cd\x00")
        self.assertFalse(playback.playing())

    def test_interrupted_turn_and_tool_response(self):
        from google.genai import types

        assistant = Assistant(Settings(), forecast=Mock(return_value=ActionResult("Serin")))
        emit, stop = Mock(), Event()
        voice = LiveConversation(assistant, emit, stop, Queue())
        calls = []

        class Session:
            async def receive(self):
                yield types.LiveServerMessage(server_content={
                    "input_transcription": {"text": "Tiflis’te hava nasıl?"}})
                yield types.LiveServerMessage(tool_call={"function_calls": [
                    {"id": "1", "name": "weather", "args": {"city": "Tiflis", "day": "bugün"}}
                ]})
                yield types.LiveServerMessage(server_content={
                    "output_transcription": {"text": "Serin."}, "turn_complete": True})
                stop.set()

            async def send_tool_response(self, function_responses):
                calls.extend(function_responses)

        async def inline_call(callback, *args):
            return callback(*args)

        with patch("jul.voice.asyncio.to_thread", inline_call):
            coroutine = voice.receive(Session())
            try:
                with self.assertRaises(StopIteration):
                    coroutine.send(None)
            finally:
                coroutine.close()
        self.assertEqual(calls[0].response, {"result": "Serin"})
        self.assertEqual(assistant.history[-1], ("model", "Serin."))
        voice.playback.add(b"samples")
        voice.playback.clear()
        self.assertFalse(voice.playback.playing())

    def test_settings_validate_vad_timeout(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"silence_ms": 1500}', encoding="utf-8")
            self.assertEqual(Settings.load(path).silence_ms, 1500)
            path.write_text('{"silence_ms": "fast"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                Settings.load(path)


if __name__ == "__main__":
    unittest.main()

