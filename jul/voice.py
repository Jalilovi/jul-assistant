import asyncio
import json
import queue
import threading
import time
from collections import deque

from .assistant import RULES, TOOLS, provider_error
from .settings import MODELS, ROOT

INPUT_RATE = 16000
OUTPUT_RATE = 24000
IDLE_SECONDS = 120


class WakeDetector:
    def __init__(self):
        import vosk

        vosk.SetLogLevel(-1)
        self.recognizers = []
        for name, phrases in MODELS:
            model = vosk.Model(str(ROOT / "models" / name))
            recognizer = vosk.KaldiRecognizer(
                model, INPUT_RATE, json.dumps(sorted(phrases | {"[unk]"}), ensure_ascii=False)
            )
            self.recognizers.append((model, recognizer, phrases))

    def match(self, block):
        for _, recognizer, phrases in self.recognizers:
            if recognizer.AcceptWaveform(block):
                result = json.loads(recognizer.Result()).get("text", "")
            else:
                result = json.loads(recognizer.PartialResult()).get("partial", "")
            if result.strip() in phrases:
                return True
        return False

    def wait(self, stop):
        import sounddevice as sd

        for _, recognizer, _ in self.recognizers:
            recognizer.Reset()
        with sd.RawInputStream(samplerate=INPUT_RATE, channels=1, dtype="int16", blocksize=800) as mic:
            while not stop.is_set():
                block, _ = mic.read(800)
                if not stop.is_set() and self.match(bytes(block)):
                    return True
        return False


def wake_available():
    return all((ROOT / "models" / name / "am" / "final.mdl").is_file() for name, _ in MODELS)


def live_config(settings):
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=RULES,
        tools=TOOLS,
        input_audio_transcription={},
        output_audio_transcription={},
        realtime_input_config={"automatic_activity_detection": {
            "end_of_speech_sensitivity": "END_SENSITIVITY_LOW",
            "silence_duration_ms": settings.silence_ms,
        }},
    )


def append_transcript(previous, fragment):
    if fragment.startswith(previous):
        return fragment
    return previous + fragment


class Playback:
    def __init__(self):
        self.chunks = deque()
        self.pending = bytearray()
        self.lock = threading.Lock()

    def add(self, chunk):
        with self.lock:
            self.chunks.append(chunk)

    def clear(self):
        with self.lock:
            self.chunks.clear()
            self.pending.clear()

    def playing(self):
        with self.lock:
            return bool(self.chunks or self.pending)

    def callback(self, outdata, frames, timing, status):
        with self.lock:
            while self.chunks and len(self.pending) < len(outdata):
                self.pending.extend(self.chunks.popleft())
            chunk = self.pending[:len(outdata)]
            del self.pending[:len(chunk)]
        outdata[:] = chunk + bytes(len(outdata) - len(chunk))


class LiveConversation:
    def __init__(self, assistant, emit, stop, text_inbox):
        self.assistant = assistant
        self.emit = emit
        self.stop = stop
        self.text_inbox = text_inbox
        self.audio_in = queue.Queue(maxsize=40)
        self.playback = Playback()
        self.user_text = ""
        self.reply_text = ""
        self.user_was_shown = False
        self.last_activity = time.monotonic()

    def capture(self, data, frames, timing, status):
        if not self.stop.is_set():
            try:
                self.audio_in.put_nowait(bytes(data))
            except queue.Full:
                pass

    async def send(self, session):
        from google.genai import types

        while not self.stop.is_set() and time.monotonic() - self.last_activity < IDLE_SECONDS:
            try:
                message = self.text_inbox.get_nowait()
            except queue.Empty:
                pass
            else:
                self.last_activity = time.monotonic()
                await session.send_realtime_input(text=message)
            try:
                block = self.audio_in.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.015)
            else:
                await session.send_realtime_input(audio=types.Blob(
                    data=block, mime_type=f"audio/pcm;rate={INPUT_RATE}"
                ))

    def show_user(self):
        if self.user_text.strip() and not self.user_was_shown:
            self.emit("user", self.user_text.strip())
            self.user_was_shown = True

    def finish_turn(self):
        self.show_user()
        if self.reply_text.strip():
            self.emit("assistant", self.reply_text.strip())
        if self.user_text.strip() and self.reply_text.strip():
            history = self.assistant.history + [
                ("user", self.user_text.strip()), ("model", self.reply_text.strip())
            ]
            self.assistant.history = history[-12:]
        self.user_text = self.reply_text = ""
        self.user_was_shown = False
        self.emit("status", "Dinliyor")

    async def receive(self, session):
        from google.genai import types

        while not self.stop.is_set():
            async for msg in session.receive():
                if self.stop.is_set():
                    return
                if msg.go_away:
                    return
                if msg.tool_call:
                    self.last_activity = time.monotonic()
                    self.show_user()
                    self.emit("status", "Yanıtlıyor")
                    responses = []
                    for call in msg.tool_call.function_calls or ():
                        if self.stop.is_set():
                            return
                        result = await asyncio.to_thread(
                            self.assistant.dispatch, call.name, dict(call.args or {})
                        )
                        if result.card or result.sources:
                            self.emit("details", result)
                        responses.append(types.FunctionResponse(
                            id=call.id, name=call.name, response={"result": result.text}
                        ))
                    if responses:
                        await session.send_tool_response(function_responses=responses)
                content = msg.server_content
                if not content:
                    continue
                self.last_activity = time.monotonic()
                if content.interrupted:
                    self.playback.clear()
                    self.finish_turn()
                if content.input_transcription and content.input_transcription.text:
                    self.user_text = append_transcript(self.user_text, content.input_transcription.text)
                if content.output_transcription and content.output_transcription.text:
                    self.reply_text = append_transcript(self.reply_text, content.output_transcription.text)
                if msg.data:
                    self.emit("status", "Yanıtlıyor")
                    self.playback.add(msg.data)
                if content.turn_complete:
                    self.finish_turn()

    async def monitor(self):
        last = ""
        while not self.stop.is_set():
            label = "Konuşuyor" if self.playback.playing() else ""
            if last != label:
                self.emit("playback", label)
                last = label
            await asyncio.sleep(0.08)

    async def run(self):
        import sounddevice as sd
        from google import genai

        self.emit("status", "Gemini’ye bağlanıyor")
        config = live_config(self.assistant.settings)
        # Preserve relevant context when the user switches from text to speech.
        if self.assistant.city:
            config.system_instruction = RULES + "\nSon başarılı hava sorgusunun şehri: " + self.assistant.city
        async with genai.Client(api_key=self.assistant.settings.api_key,
                                http_options={"timeout": 12000}).aio as client:
            async with client.live.connect(model=self.assistant.settings.live_model, config=config) as session:
                if self.stop.is_set():
                    return
                with sd.RawInputStream(samplerate=INPUT_RATE, channels=1, dtype="int16",
                                       blocksize=800, callback=self.capture), \
                     sd.RawOutputStream(samplerate=OUTPUT_RATE, channels=1, dtype="int16",
                                        blocksize=960, callback=self.playback.callback):
                    self.last_activity = time.monotonic()
                    self.emit("status", "Dinliyor")
                    tasks = [asyncio.create_task(coro) for coro in
                             (self.send(session), self.receive(session), self.monitor())]
                    try:
                        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                        for task in done:
                            task.result()
                    finally:
                        self.playback.clear()
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)

    def start(self):
        try:
            asyncio.run(self.run())
        except ImportError:
            self.emit("notice", "Ses için önce requirements.txt paketlerini kur.")
        except Exception as exc:
            if getattr(exc, "code", None) == 1008 or exc.__class__.__name__.startswith("ConnectionClosed"):
                message = "Gemini ses bağlantısı kapandı. Model erişimini ve API anahtarını kontrol et."
            elif exc.__class__.__name__ == "PortAudioError":
                message = "Mikrofonu ve ses çıkışını Windows ses ayarlarından kontrol et."
            else:
                message = provider_error(exc)
            if not self.stop.is_set():
                self.emit("notice", message)

