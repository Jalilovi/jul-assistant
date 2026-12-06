import json
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_CONFIG = ROOT / "Gemini_API.json"
MODELS = (
    ("vosk-model-small-tr-0.3", frozenset(("uyan jül", "uyan cül", "uyan jul"))),
    ("vosk-model-small-en-us-0.15", frozenset(("wake up jul", "wake up jewel", "wake up jules"))),
)


@dataclass(frozen=True)
class Settings:
    api_key: str = ""
    live_model: str = "gemini-3.1-flash-live-preview"
    text_model: str = "gemini-2.5-flash"
    silence_ms: int = 1500
    start_with_windows: bool = True
    wake_word_enabled: bool = True

    @classmethod
    def load(cls, path=LOCAL_CONFIG):
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        if not isinstance(data, dict):
            raise ValueError("Ayarlar bir JSON nesnesi olmalı.")
        options = {name: data[name] for name in cls.__dataclass_fields__ if name in data}
        for name in ("api_key", "live_model", "text_model"):
            if name in options and not isinstance(options[name], str):
                raise ValueError("Anahtar ve model alanları metin olmalı.")
        for name in ("start_with_windows", "wake_word_enabled"):
            if name in options and type(options[name]) is not bool:
                raise ValueError("Başlangıç ve uyandırma seçenekleri true veya false olmalı.")
        if "silence_ms" in options and (
            type(options["silence_ms"]) is not int or not 700 <= options["silence_ms"] <= 2000
        ):
            raise ValueError("silence_ms 700 ile 2000 arasında bir tam sayı olmalı.")
        options["api_key"] = (os.environ.get("GEMINI_API_KEY") or options.get("api_key", "")).strip()
        return cls(**options)

