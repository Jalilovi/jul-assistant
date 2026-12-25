import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parent.parent
LOCAL_CONFIG = ROOT / "Gemini_API.json"
DEFAULT_TEXT_MODEL = "gemini-3.5-flash-lite"


class SettingsFileError(ValueError):
    """Existing settings cannot be read safely; preserve the original file."""


@dataclass(frozen=True)
class Settings:
    api_key: str = ""
    brave_search_api_key: str = ""
    live_model: str = "gemini-3.1-flash-live-preview"
    text_model: str = DEFAULT_TEXT_MODEL
    silence_ms: int = 1700
    start_with_windows: bool = True
    wake_word_enabled: bool = True
    fullscreen: bool = True
    animations: bool = True

    @classmethod
    def load(cls, path=LOCAL_CONFIG):
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {}
        if not isinstance(data, dict):
            raise ValueError("Ayarlar bir JSON nesnesi olmalı.")
        options = {name: data[name] for name in cls.__dataclass_fields__ if name in data}
        for name in ("api_key", "brave_search_api_key", "live_model", "text_model"):
            if name in options and not isinstance(options[name], str):
                raise ValueError("Anahtar ve model alanları metin olmalı.")
        for name in ("start_with_windows", "wake_word_enabled", "fullscreen", "animations"):
            if name in options and type(options[name]) is not bool:
                raise ValueError("Başlangıç ve uyandırma seçenekleri true veya false olmalı.")
        if "silence_ms" in options and (
            type(options["silence_ms"]) is not int or not 700 <= options["silence_ms"] <= 2000
        ):
            raise ValueError("silence_ms 700 ile 2000 arasında bir tam sayı olmalı.")
        options["api_key"] = (os.environ.get("GEMINI_API_KEY") or options.get("api_key", "")).strip()
        options["brave_search_api_key"] = (
            os.environ.get("BRAVE_SEARCH_API_KEY") or options.get("brave_search_api_key", "")
        ).strip()
        if options.get("text_model") == "gemini-2.5-flash":
            options["text_model"] = DEFAULT_TEXT_MODEL
        return cls(**options)

    @staticmethod
    def save(options, path=LOCAL_CONFIG):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            data = {}
        except ValueError as exc:
            raise SettingsFileError("Mevcut ayar dosyası geçerli JSON değil.") from exc
        if not isinstance(data, dict):
            raise SettingsFileError("Mevcut ayarlar bir JSON nesnesi olmalı.")
        data.update(options)
        temporary = None
        try:
            with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                    prefix=".jul-settings-", delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            Settings.load(temporary)
            temporary.replace(path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)
        return Settings.load(path)

