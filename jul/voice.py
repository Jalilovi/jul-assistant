import asyncio
import queue
import threading
import time
from collections import deque

from .assistant import LIVE_TOOLS, RULES, control_command, provider_code, provider_error

INPUT_RATE = 16000
OUTPUT_RATE = 24000
IDLE_SECONDS = 120
ECHO_TAIL = 0.45


class ReconnectLive(Exception):
    pass


def live_config(settings, handle=None):
    from google.genai import types

    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=RULES,
        tools=LIVE_TOOLS,
        speech_config={"voice_config": {"prebuilt_voice_config": {"voice_name": "Charon"}}},
        session_resumption={"handle": handle},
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
        self.streaming = False
        self.quiet_after = 0.0

    def add(self, chunk):
        with self.lock:
            self.streaming = True
            self.chunks.append(chunk)

    def finish(self):
        with self.lock:
            self.streaming = False

    def clear(self):
        with self.lock:
            self.chunks.clear()
            self.pending.clear()
            self.streaming = False

    def blocks_microphone(self, now=None):
        now = time.monotonic() if now is None else now
        with self.lock:
            return self.streaming or bool(self.chunks or self.pending) or now < self.quiet_after

    def playing(self):
        with self.lock:
            return bool(self.chunks or self.pending)

    def suppress_for(self, seconds):
        with self.lock:
            self.quiet_after = max(self.quiet_after, time.monotonic() + seconds)

    def callback(self, outdata, frames, timing, status):
        with self.lock:
            while self.chunks and len(self.pending) < len(outdata):
                self.pending.extend(self.chunks.popleft())
            chunk = self.pending[:len(outdata)]
            del self.pending[:len(chunk)]
            if chunk:
                delay = max(0, timing.outputBufferDacTime - timing.currentTime) if timing else 0
                self.quiet_after = max(self.quiet_after,
                                       time.monotonic() + delay + len(chunk) / (2 * OUTPUT_RATE) + ECHO_TAIL)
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
        self.resume_handle = None
        self.handled = set()

    def capture(self, data, frames, timing, status):
        if not self.stop.is_set() and not self.playback.blocks_microphone():
            try:
                self.audio_in.put_nowait(bytes(data))
            except queue.Full:
                pass

    def discard_audio(self):
        while True:
            try:
                self.audio_in.get_nowait()
            except queue.Empty:
                return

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
                if not self.playback.blocks_microphone() and not self.stop.is_set():
                    await session.send_realtime_input(audio=types.Blob(
                        data=block, mime_type=f"audio/pcm;rate={INPUT_RATE}"
                    ))

    def show_user(self):
        if self.user_text.strip() and not self.user_was_shown:
            self.emit("user", self.user_text.strip())
            self.user_was_shown = True

    def apply_control(self):
        if command := control_command(self.user_text):
            self.show_user()
            self.stop.set()
            self.playback.clear()
            self.emit("assistant_control", command)
            return True
        return False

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
        self.handled.clear()
        self.playback.finish()
        if not self.playback.blocks_microphone():
            self.emit("status", "Dinliyor")

    async def receive(self, session):
        from google.genai import types

        while not self.stop.is_set():
            async for msg in session.receive():
                if self.stop.is_set():
                    return
                update = msg.session_resumption_update
                if update and update.resumable and update.new_handle:
                    self.resume_handle = update.new_handle
                if msg.go_away:
                    self.playback.finish()
                    deadline = time.monotonic() + 3.0
                    while self.playback.blocks_microphone() and time.monotonic() < deadline:
                        if self.stop.is_set():
                            return
                        await asyncio.sleep(0.05)
                    raise ReconnectLive()
                content = msg.server_content
                if content and content.input_transcription and content.input_transcription.text:
                    transcript = content.input_transcription
                    self.user_text = append_transcript(self.user_text, transcript.text)
                    if transcript.finished and self.apply_control():
                        return
                if msg.tool_call:
                    self.last_activity = time.monotonic()
                    self.show_user()
                    self.emit("status", "Yanıtlıyor")
                    responses = []
                    for call in msg.tool_call.function_calls or ():
                        if self.stop.is_set():
                            return
                        if call.name == "assistant_control":
                            if self.apply_control():
                                return
                            result_text = "Yerel komut ses dökümünde doğrulanamadı. İşlem yapılmadı."
                        else:
                            local = self.assistant.local_request(self.user_text)
                            args = local[1] if local and local[0] == call.name else dict(call.args or {})
                            result = await asyncio.to_thread(
                                self.assistant.dispatch, call.name, args
                            )
                            result_text = result.text
                            if result.card or result.sources:
                                self.emit("details", result)
                            self.handled.add(call.name)
                        responses.append(types.FunctionResponse(
                            id=call.id, name=call.name, response={"result": result_text}
                        ))
                    if responses:
                        await session.send_tool_response(function_responses=responses)
                if not content:
                    continue
                self.last_activity = time.monotonic()
                if content.interrupted:
                    self.playback.clear()
                    self.finish_turn()
                if content.turn_complete and self.apply_control():
                    return
                if content.output_transcription and content.output_transcription.text:
                    self.reply_text = append_transcript(self.reply_text, content.output_transcription.text)
                local = self.assistant.local_request(self.user_text)
                required = local and local[0] in (
                    "identity", "current_time", "schedule_alert", "list_alerts", "cancel_alert", "web_search"
                )
                fallback = required and local[0] not in self.handled
                if msg.data and not fallback:
                    audio = msg.data
                    self.playback.add(audio)
                    self.discard_audio()
                if content.turn_complete:
                    if fallback:
                        self.playback.clear()
                        result = await asyncio.to_thread(self.assistant.dispatch, *local)
                        self.reply_text = result.text
                        if result.card or result.sources:
                            self.emit("details", result)
                    self.finish_turn()

    async def monitor(self):
        last = ""
        while not self.stop.is_set():
            label = "Konuşuyor" if self.playback.blocks_microphone() else ""
            if last != label:
                self.emit("playback", label)
                self.emit("status", label or "Dinliyor")
                last = label
            await asyncio.sleep(0.08)

    async def connect(self):
        import sounddevice as sd
        from google import genai

        self.emit("status", "Gemini’ye bağlanıyor")
        config = live_config(self.assistant.settings, self.resume_handle)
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

    async def run(self):
        for attempt in range(3):
            if self.stop.is_set():
                return
            try:
                await self.connect()
                return
            except Exception as exc:
                code = provider_code(exc)
                transient = isinstance(exc, (ReconnectLive, TimeoutError)) or code in (
                    1001, 1006, 1011, 1012, 1013, 500, 502, 503, 504
                )
                if not transient or attempt == 2:
                    raise
                self.user_text = self.reply_text = ""
                self.user_was_shown = False
                self.handled.clear()
                self.discard_audio()
                self.emit("playback", "")
                self.emit("status", "Gemini’ye yeniden bağlanıyor")
                await asyncio.sleep(0.65 * (attempt + 1))

    def start(self):
        try:
            asyncio.run(self.run())
        except ImportError:
            self.emit("notice", "Ses için önce requirements.txt paketlerini kur.")
        except Exception as exc:
            if exc.__class__.__name__ == "PortAudioError":
                message = "Mikrofonu ve ses çıkışını Windows ses ayarlarından kontrol et."
            else:
                message = provider_error(exc)
            if not self.stop.is_set():
                self.emit("notice", message)

