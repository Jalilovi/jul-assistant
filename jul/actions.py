import ast
import json
import math
import operator
import os
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


@dataclass(frozen=True)
class ActionResult:
    text: str
    sources: tuple[tuple[str, str], ...] = ()
    card: tuple[str, str, str] | None = None

    def to_dict(self):
        return asdict(self)


class ActionError(ValueError):
    pass


def turkish_lower(text):
    return text.translate(str.maketrans("Iİ", "ıi")).lower()


OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub,
             ast.Mult: operator.mul, ast.Div: operator.truediv}


def calculate(expression):
    expression = expression.strip().replace("×", "*").replace("÷", "/").replace("−", "-")
    expression = re.sub(r"(?<=\d),(?=\d)", ".", expression)
    expression = re.sub(r"%\s*(\d+(?:\.\d+)?)", r"(\1/100)", expression)
    expression = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expression)
    if len(expression) > 160 or not re.fullmatch(r"[\d.\s()+*/-]+", expression):
        raise ActionError("Temel işlemler ve yüzde için örnek: 240 * %15.")

    def evaluate(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = node.value
        elif isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            value = OPERATORS[type(node.op)](evaluate(node.left), evaluate(node.right))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        else:
            raise ActionError("Bu hesaplama desteklenmiyor.")
        if not math.isfinite(value) or abs(value) > 10**15:
            raise ActionError("Sonuç hesap makinesinin aralığını aşıyor.")
        return value

    try:
        return evaluate(ast.parse(expression, mode="eval").body)
    except SyntaxError as exc:
        raise ActionError("İşlemi okuyamadım. Örnek: (120 + 80) * %15.") from exc
    except ZeroDivisionError as exc:
        raise ActionError("Sıfıra bölme yapılamaz.") from exc


def get_json(endpoint, params):
    with urlopen(f"{endpoint}?{urlencode(params)}", timeout=8) as response:
        return json.load(response)


def weather(city, day, fetch=get_json):
    if not isinstance(city, str) or not 1 <= len(city) <= 80 or day not in ("bugün", "yarın"):
        raise ActionError("Bir şehir adı ve bugün veya yarın belirt.")
    aliases = {"tiflis": "Tbilisi", "bakü": "Baku", "istanbul": "Istanbul"}
    geocode = aliases.get(turkish_lower(city), city)
    try:
        result = fetch("https://geocoding-api.open-meteo.com/v1/search",
                       {"name": geocode, "count": 1, "language": "tr"}).get("results") or []
        if not result:
            raise ActionError(f"{city} için bir şehir bulamadım.")
        place = result[0]
        forecast = fetch("https://api.open-meteo.com/v1/forecast", {
            "latitude": place["latitude"], "longitude": place["longitude"],
            "daily": "temperature_2m_min,temperature_2m_max,weather_code",
            "current": "temperature_2m,weather_code",
            "timezone": "auto", "forecast_days": 2,
        })
        label = city.title() if turkish_lower(city) in aliases else place["name"]
        daily = forecast["daily"]
        index = int(day == "yarın")
        low, high = daily["temperature_2m_min"][index], daily["temperature_2m_max"][index]
        code = daily["weather_code"][index]
        temperature = f"{low:g}–{high:g} °C"
        if index == 0:
            current = forecast["current"]
            code = current["weather_code"]
            temperature = f'{current["temperature_2m"]:g} °C'
        condition = ("açık" if code == 0 else "parçalı bulutlu" if code in (1, 2)
                     else "bulutlu" if code == 3 else "sisli" if code in (45, 48)
                     else "kar yağışlı" if code in (71, 73, 75, 77, 85, 86)
                     else "gök gürültülü" if code >= 95 else "yağışlı")
    except (OSError, KeyError, TypeError, IndexError, json.JSONDecodeError) as exc:
        raise ActionError("Hava durumuna şu anda ulaşamadım. Biraz sonra tekrar dene.") from exc
    area = place.get("country")
    location = f"{label}, {area}" if area else label
    message = f"{location} · {day.capitalize()} {condition}. "
    if index == 0:
        message += f"Şu an {temperature}. "
    message += f"En düşük {low:g}, en yüksek {high:g} °C."
    return ActionResult(message, (("Open-Meteo", "https://open-meteo.com/"),),
                        (location, f"{day.capitalize()} · {condition}", temperature))


BUILT_INS = {
    "not defteri": "notepad.exe", "hesap makinesi": "calc.exe",
    "dosya gezgini": "explorer.exe", "paint": "mspaint.exe", "boya": "mspaint.exe",
}

ALIASES = {
    "notepad": "not defteri", "notepad.exe": "not defteri",
    "not defterini": "not defteri", "windows notepad": "not defteri",
    "chrome": "google chrome", "krom": "google chrome", "kromu": "google chrome",
}
APP_ID = re.compile(r"[A-Za-z0-9_.-]+![A-Za-z0-9_.-]+")
SYSTEM_ROOT = Path(os.environ.get("SystemRoot", r"C:\Windows"))


def packaged_apps():
    shell = SYSTEM_ROOT / "System32/WindowsPowerShell/v1.0/powershell.exe"
    try:
        process = subprocess.run(
            [str(shell), "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); "
             "@(Get-StartApps | Select-Object Name,AppID) | ConvertTo-Json -Compress"],
            capture_output=True, encoding="utf-8-sig", errors="replace", timeout=12, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        rows = json.loads(process.stdout)
    except (AttributeError, OSError, ValueError, subprocess.SubprocessError):
        return {}
    if isinstance(rows, dict):
        rows = [rows]
    apps = {}
    for row in rows or []:
        name, app_id = row.get("Name"), row.get("AppID")
        if not name or not app_id or not APP_ID.fullmatch(app_id):
            continue
        key = turkish_lower(name)
        if app_id.lower().startswith("microsoft.windowsnotepad_"):
            key = "not defteri"
        apps[key] = f"shell:AppsFolder\\{app_id}"
    return apps


def installed_apps():
    if os.name != "nt":
        return {}
    apps = {name: SYSTEM_ROOT / "System32" / exe
            for name, exe in BUILT_INS.items()}
    for base in ("APPDATA", "PROGRAMDATA"):
        if not os.environ.get(base):
            continue
        programs = Path(os.environ[base]) / "Microsoft/Windows/Start Menu/Programs"
        for shortcut in sorted(programs.rglob("*.lnk")):
            if not shortcut.is_symlink():
                apps.setdefault(turkish_lower(shortcut.stem), shortcut)
    return {name: path for name, path in apps.items() if path.is_file()} | packaged_apps()


def launch_target(target):
    path = str(target)
    if path.startswith("shell:AppsFolder\\"):
        subprocess.Popen([str(SYSTEM_ROOT / "explorer.exe"), path])
    else:
        os.startfile(path)


def open_app(name, apps=None, launch=None):
    if not isinstance(name, str) or not 1 <= len(name) <= 100:
        raise ActionError("Açılacak uygulamanın adını söyle.")
    apps = installed_apps() if apps is None else apps
    name = re.sub(r"['’](?:y?[ıiuü]|n[ıiuü])$", "", turkish_lower(name.strip()))
    if not name:
        raise ActionError("Açılacak uygulamanın adını söyle.")
    name = ALIASES.get(name, name)
    matches = [name] if name in apps else [label for label in apps if name in label]
    if len(matches) != 1:
        hint = f" Hangisini açayım? {', '.join(matches[:5])}." if matches else ""
        raise ActionError(f"Tek bir yüklü uygulama eşleştiremedim.{hint}")
    try:
        launcher = launch or launch_target
        launcher(str(apps[matches[0]]))
    except (OSError, AttributeError) as exc:
        raise ActionError("Windows uygulamayı açamadı.") from exc
    return ActionResult(f"{matches[0].capitalize()} için açma isteği Windows’a gönderildi.")

