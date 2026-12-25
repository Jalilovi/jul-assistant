from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.error import URLError

from jul.actions import ActionError, ActionResult, calculate, open_app, packaged_apps, weather
from jul.assistant import Assistant, control_command, provider_error
from jul.settings import Settings, SettingsFileError
from jul.voice import LiveConversation, Playback, ReconnectLive, append_transcript, live_config
from jul.wake_models import WakeAudio, is_wake_phrase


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
        search = Mock(return_value=ActionResult("Araştırma", (("Örnek", "https://example.com"),)))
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

    def test_notepad_uses_packaged_windows_app_for_both_names(self):
        catalog = Mock(stdout='{"Name":"Notepad","AppID":"Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"}')
        with patch("jul.actions.subprocess.run", return_value=catalog):
            apps = packaged_apps()
        launch = Mock()
        for label in ("Not Defteri", "Notepad", "not defterini"):
            open_app(label, apps, launch)
        self.assertEqual(launch.call_count, 3)
        self.assertEqual(launch.call_args.args, ("shell:AppsFolder\\Microsoft.WindowsNotepad_8wekyb3d8bbwe!App",))

    def test_local_controls_from_reported_conversation(self):
        self.assertEqual(control_command("Kendini kapatabilir misin?"), "quit")
        self.assertEqual(control_command("Kendini kapatmanı istemiştim de neyse. Mikrofonumu kapatabilir misin peki?"), "mute")
        self.assertEqual(control_command("Jül, uykuya geç."), "sleep")
        for query in ("Bilgisayarı kapatabilir misin?", "Kendini kapatma", "mikrofonu nasıl kapatırım?"):
            self.assertIsNone(control_command(query))


class VoiceTests(unittest.TestCase):
    def test_speaker_echo_is_blocked_until_after_playback(self):
        conversation = LiveConversation(Assistant(Settings()), Mock(), Event(), Queue())
        conversation.capture(b"before", 0, None, None)
        self.assertEqual(conversation.audio_in.get_nowait(), b"before")
        conversation.playback.add(b"abcd")
        conversation.capture(b"echo", 0, None, None)
        self.assertTrue(conversation.audio_in.empty())
        with patch("jul.voice.time.monotonic", return_value=10):
            conversation.playback.callback(bytearray(4), 2, None, None)
        conversation.playback.finish()
        self.assertTrue(conversation.playback.blocks_microphone(10.2))
        self.assertFalse(conversation.playback.blocks_microphone(10.5))
        with patch("jul.voice.time.monotonic", return_value=10.5):
            conversation.capture(b"after", 0, None, None)
        self.assertEqual(conversation.audio_in.get_nowait(), b"after")

    def test_live_voice_and_resume_handle(self):
        config = live_config(Settings(), "resume-test")
        self.assertEqual(config.speech_config.voice_config.prebuilt_voice_config.voice_name, "Charon")
        self.assertEqual(config.session_resumption.handle, "resume-test")
        self.assertEqual(config.realtime_input_config.automatic_activity_detection.silence_duration_ms, 1700)

    def test_live_reconnects_after_server_requests_new_connection(self):
        conversation = LiveConversation(Assistant(Settings()), Mock(), Event(), Queue())
        with (
            patch.object(conversation, "connect", new=AsyncMock(side_effect=[ReconnectLive(), None])) as connect,
            patch("jul.voice.asyncio.sleep", new=AsyncMock()),
        ):
            coroutine = conversation.run()
            try:
                with self.assertRaises(StopIteration):
                    coroutine.send(None)
            finally:
                coroutine.close()
        self.assertEqual(connect.await_count, 2)

    def test_gemini_errors_distinguish_quota_and_model(self):
        self.assertIn("kota", provider_error(Mock(code=429, rcvd=None)))
        self.assertIn("404", provider_error(Mock(code=404, rcvd=None)))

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

    def test_voice_mute_stops_capture_without_calling_gemini_tools(self):
        from google.genai import types

        emit, stop = Mock(), Event()
        voice = LiveConversation(Assistant(Settings()), emit, stop, Queue())

        class Session:
            async def receive(self):
                yield types.LiveServerMessage(server_content={
                    "input_transcription": {"text": "Mikrofonumu kapatabilir misin?", "finished": True}
                })

        coroutine = voice.receive(Session())
        try:
            with self.assertRaises(StopIteration):
                coroutine.send(None)
        finally:
            coroutine.close()
        self.assertTrue(stop.is_set())
        emit.assert_any_call("assistant_control", "mute")
        voice.capture(b"audio", 0, None, None)
        self.assertTrue(voice.audio_in.empty())

    def test_voice_clock_replaces_response_when_model_skips_tool(self):
        from google.genai import types

        assistant = Assistant(Settings())
        assistant.dispatch = Mock(return_value=ActionResult("Gürcistan yerel saati 18:25."))
        emit, stop = Mock(), Event()
        voice = LiveConversation(assistant, emit, stop, Queue())

        class Session:
            async def receive(self):
                yield types.LiveServerMessage(server_content={
                    "input_transcription": {"text": "Gürcistan’da saat kaç?", "finished": True},
                    "output_transcription": {"text": "Saat 17:25."},
                    "model_turn": {"parts": [{"inline_data": {
                        "data": b"fake-clock-audio", "mime_type": "audio/pcm"
                    }}]},
                    "turn_complete": True,
                })
                stop.set()

        async def inline_call(callback, *args):
            return callback(*args)

        with patch("jul.voice.asyncio.to_thread", inline_call):
            coroutine = voice.receive(Session())
            try:
                with self.assertRaises(StopIteration):
                    coroutine.send(None)
            finally:
                coroutine.close()
        assistant.dispatch.assert_called_once_with("current_time", {"place": "gürcistan"})
        emit.assert_any_call("assistant", "Gürcistan yerel saati 18:25.")
        self.assertFalse(voice.playback.playing())

    def test_settings_validate_vad_timeout(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"silence_ms": 1500}', encoding="utf-8")
            self.assertEqual(Settings.load(path).silence_ms, 1500)
            path.write_text('{"silence_ms": "fast"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                Settings.load(path)

    def test_settings_save_keeps_api_key_and_migrates_legacy_model(self):
        with TemporaryDirectory() as directory, patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            path = Path(directory) / "settings.json"
            path.write_text('{"api_key": "example", "text_model": "gemini-2.5-flash"}', encoding="utf-8")
            saved = Settings.save({"fullscreen": False}, path)
            self.assertEqual(saved.api_key, "example")
            self.assertEqual(saved.text_model, "gemini-3.5-flash-lite")
            self.assertFalse(saved.fullscreen)

    def test_settings_save_preserves_corrupt_or_non_object_config(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for original in ('{"api_key": "example", broken', '["not an object"]'):
                with self.subTest(original=original):
                    path.write_text(original, encoding="utf-8")
                    with self.assertRaises(SettingsFileError):
                        Settings.save({"fullscreen": False}, path)
                    self.assertEqual(path.read_text(encoding="utf-8"), original)

    def test_wake_requires_complete_phrase_and_filters_short_noises(self):
        for text in ("Uyan Jül!", "Uyan Cül.", "Wake up, Jewel.", "Arise!", "Uyan", "Kalk"):
            self.assertTrue(is_wake_phrase(text))
        for text in ("Jül", "wake up", "bugün uyan Jül dedim"):
            self.assertFalse(is_wake_phrase(text))
        speech = WakeAudio()
        self.assertIsNone(speech.add(b"noise", 500))
        for _ in range(8):
            self.assertIsNone(speech.add(b"quiet", 0))
        for _ in range(12):
            self.assertIsNone(speech.add(b"speech", 500))
        for _ in range(7):
            self.assertIsNone(speech.add(b"quiet", 0))
        self.assertIn(b"speech", speech.add(b"quiet", 0))


if __name__ == "__main__":
    unittest.main()

