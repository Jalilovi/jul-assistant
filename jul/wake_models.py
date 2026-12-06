import os
import re
from collections import deque
from pathlib import Path
from unicodedata import normalize

CACHE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "JulAssistant" / "whisper-base"
MODEL_ID = "Systran/faster-whisper-base"
INPUT_RATE = 16000
BLOCK_FRAMES = 800


def wake_available():
    return all((CACHE / file).is_file() for file in ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt"))


def install_models(report=print):
    from faster_whisper.utils import download_model

    if not wake_available():
        report("Whisper uyandırma modeli indiriliyor…")
        download_model(MODEL_ID, output_dir=str(CACHE), use_auth_token=False)
    if not wake_available():
        raise OSError("Whisper modeli eksik.")
    report("Whisper uyandırma modeli hazır.")


def is_wake_phrase(text):
    plain = normalize("NFKD", text.casefold())
    plain = "".join(char for char in plain if not 0x0300 <= ord(char) <= 0x036F)
    words = " ".join(re.findall(r"[a-z]+", plain))
    return words in {
        "uyan jul", "uyan cul", "uyan gul", "uyan jules",
        "wake up jul", "wake up jules", "wake up jewel",
        "uyan", "kalk", "arise", "kalk jul", "kalk cul", "arise jul", "arise jewel", "arise jules",
    }


class WakeAudio:
    """Build bounded, in-memory speech candidates from 50 ms PCM blocks."""

    def __init__(self):
        self.lead_in = deque(maxlen=4)
        self.blocks = []
        self.voiced = 0
        self.quiet = 0

    def add(self, block, level):
        self.lead_in.append(block)
        loud = level >= 130
        if not self.blocks:
            if loud:
                self.blocks = list(self.lead_in)
                self.voiced = 1
            return None
        self.blocks.append(block)
        self.voiced += int(loud)
        self.quiet = 0 if loud else self.quiet + 1
        if self.quiet < 8 and len(self.blocks) < 65:
            return None
        candidate = b"".join(self.blocks) if self.voiced >= 5 else None
        self.blocks = []
        self.quiet = 0
        self.lead_in.clear()
        return candidate


class WakeDetector:
    def __init__(self):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(str(CACHE), device="cpu", compute_type="int8",
                                  cpu_threads=2, local_files_only=True)

    def match(self, pcm):
        import numpy as np

        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        # Short wake phrases are often too brief for reliable automatic language detection.
        for language in ("tr", "en"):
            segments, _ = self.model.transcribe(
                audio, language=language, beam_size=2, condition_on_previous_text=False,
                temperature=0, no_speech_threshold=0.5,
            )
            if is_wake_phrase(" ".join(segment.text for segment in segments)):
                return True
        return False

    def wait(self, stop):
        import numpy as np
        import sounddevice as sd

        speech = WakeAudio()
        with sd.RawInputStream(samplerate=INPUT_RATE, channels=1, dtype="int16",
                               blocksize=BLOCK_FRAMES) as mic:
            while not stop.is_set():
                block, overflow = mic.read(BLOCK_FRAMES)
                if overflow:
                    speech = WakeAudio()
                pcm = bytes(block)
                values = np.frombuffer(pcm, dtype="<i2").astype(np.float32)
                candidate = speech.add(pcm, float(np.sqrt(np.mean(values * values))))
                if candidate and not stop.is_set() and self.match(candidate):
                    return not stop.is_set()
        return False


if __name__ == "__main__":
    install_models()
