import os
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

from .settings import MODELS, ROOT

CACHE = Path(os.environ["LOCALAPPDATA"]) / "JulAssistant" / "models" if os.environ.get("LOCALAPPDATA") else ROOT / "models"
MODEL_SOURCE = "https://alphacephei.com/vosk/models"
MAX_DOWNLOAD = 120 * 1024 * 1024


def valid_model(path):
    for acoustic, graph in ((path / "am", path / "graph"), (path, path)):
        if all(file.is_file() for file in (acoustic / "final.mdl", graph / "Gr.fst", graph / "HCLr.fst")):
            return True
    return False


def model_paths(cache=CACHE, bundled=ROOT / "models"):
    found = {}
    for name, _ in MODELS:
        for location in (cache, bundled):
            if valid_model(location / name):
                found[name] = location / name
                break
    return found


def unpack_model(archive, directory, name):
    with ZipFile(archive) as zipped:
        if sum(item.file_size for item in zipped.infolist()) > 240 * 1024 * 1024:
            raise ValueError("Model arşivi beklenenden büyük.")
        for item in zipped.infolist():
            path = PurePosixPath(item.filename)
            if (not path.parts or path.parts[0] != name or ".." in path.parts
                    or "\\" in item.filename or ":" in item.filename):
                raise ValueError("Model arşivinde beklenmeyen bir yol var.")
        zipped.extractall(directory)
    if not valid_model(directory / name):
        raise ValueError("Model arşivi eksik.")


def install_models(report=print, cache=CACHE, bundled=ROOT / "models"):
    cache.mkdir(parents=True, exist_ok=True)
    installed = model_paths(cache, bundled)
    for name, _ in MODELS:
        if name in installed:
            continue
        report(f"Uyandırma modeli indiriliyor: {name}")
        with TemporaryDirectory(dir=cache, prefix="jul-model-") as scratch:
            directory = Path(scratch)
            archive = directory / "model.zip"
            with urlopen(f"{MODEL_SOURCE}/{name}.zip", timeout=20) as response, archive.open("wb") as file:
                remaining = MAX_DOWNLOAD
                while data := response.read(128 * 1024):
                    remaining -= len(data)
                    if remaining < 0:
                        raise ValueError("Model indirmesi beklenenden büyük.")
                    file.write(data)
            unpack_model(archive, directory, name)
            target = cache / name
            if valid_model(target):
                continue
            if target.exists():
                target.replace(directory / "old-model")
            (directory / name).replace(target)
    report("Uyandırma modelleri hazır.")


if __name__ == "__main__":
    install_models()
