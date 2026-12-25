import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .actions import ActionError, ActionResult, get_json, turkish_lower

DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "JulAssistant"
ZONES = {
    "gürcistan": ("Gürcistan", "Asia/Tbilisi"), "tiflis": ("Tiflis", "Asia/Tbilisi"),
    "azerbaycan": ("Azerbaycan", "Asia/Baku"), "bakü": ("Bakü", "Asia/Baku"),
    "türkiye": ("Türkiye", "Europe/Istanbul"), "istanbul": ("İstanbul", "Europe/Istanbul"),
}


def current_time(place="", *, now=None, lookup=get_json):
    place = place.strip()
    now = now or datetime.now().astimezone()
    if not place:
        return ActionResult(f"Bilgisayarının yerel saati {now:%H:%M}.")
    label, zone = ZONES.get(turkish_lower(place), (place, None))
    if not zone:
        try:
            matches = lookup("https://geocoding-api.open-meteo.com/v1/search",
                             {"name": place, "count": 1, "language": "tr"}).get("results", [])
            if matches:
                label, zone = matches[0]["name"], matches[0]["timezone"]
        except (OSError, KeyError, ValueError, TypeError):
            pass
    if not zone:
        raise ActionError(f"{place} için saat dilimi bulamadım. Bir şehir adı dene.")
    try:
        local = now.astimezone(ZoneInfo(zone))
    except ZoneInfoNotFoundError as exc:
        raise ActionError("Saat dilimi verisi eksik. Kurulum.ps1’i yeniden çalıştır.") from exc
    return ActionResult(f"{label} yerel saati {local:%H:%M}.")


NUMBERS = {word: str(index) for index, word in enumerate(
    ("sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz", "on")
)}


def schedule_request(text):
    text = turkish_lower(text).strip().rstrip("!?.,")
    if re.fullmatch(r"(?:alarmları|hatırlatıcıları|anımsatıcıları)(?:mı)? (?:listele|göster)", text):
        return "list_alerts", {}
    if match := re.fullmatch(r"(?:alarmı|hatırlatıcıyı|anımsatıcıyı|bildirimi) #?(\d+) (?:sil|iptal et)", text):
        return "cancel_alert", {"alert_id": match[1]}
    # Only explicit affirmative requests may make a local change. A mention of
    # an alarm or reminder in a question or a negative sentence is not consent.
    alarm_command = r"alarm(?:ı)?\s+(?:kur|ayarla)(?:abilir misin|yabilir misin|ar mısın|r mısın)?"
    reminder_command = r"(?:hatırlat|anımsat)(?:abilir misin|ır mısın)?"
    is_alarm = bool(re.search(r"\b" + alarm_command + r"$", text))
    is_reminder = bool(re.search(r"\b" + reminder_command + r"$", text))
    if not (is_alarm or is_reminder):
        return None
    relative = re.search(r"\b(\d+|" + "|".join(NUMBERS) + r")\s+(dakika|saat)\s+sonra\b", text)
    absolute = re.search(r"\b(?:(bugün|yarın)\s+)?(?:saat\s+)?([01]?\d|2[0-3])[:.]([0-5]\d)\b", text)
    kind = "alarm" if is_alarm else "reminder"
    if not (relative or absolute):
        return None
    match = relative or absolute
    original = text[match.end():].strip(" ,")
    label = re.sub(r"(?:^|\s+)(?:bana\s+)?" + reminder_command + r"$", "", original)
    args = {"kind": kind, "label": label if kind == "reminder" else ""}
    if relative:
        number, unit = relative.groups()
        args["minutes"] = str(int(NUMBERS.get(number, number)) * (60 if unit == "saat" else 1))
    else:
        day, hour, minute = absolute.groups()
        args.update(day=day or "", clock=f"{int(hour):02}:{minute}")
    return "schedule_alert", args


class Alerts:
    def __init__(self, path=DATA / "alerts.sqlite3", now=None):
        self.path = path
        self.now = now or datetime.now

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=3)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                due REAL NOT NULL,
                kind TEXT NOT NULL,
                label TEXT NOT NULL
            )
        """)
        return connection

    def add(self, args):
        kind = args.get("kind")
        if kind not in ("alarm", "reminder"):
            raise ActionError("Alarm veya hatırlatıcı belirt.")
        label = str(args.get("label") or "").strip()
        if kind == "reminder" and not label:
            raise ActionError("Neyi hatırlatmamı istediğini de söyle.")
        label = label[:200] or "Alarm"
        now = self.now()
        if args.get("minutes"):
            value = str(args["minutes"])
            if not re.fullmatch(r"\d{1,5}", value) or not 1 <= int(value) <= 43200:
                raise ActionError("1 dakika ile 30 gün arasında bir süre belirt.")
            due = now.timestamp() + 60 * int(value)
        else:
            match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", str(args.get("clock", "")))
            if not match or args.get("day", "") not in ("", "bugün", "yarın"):
                raise ActionError("Örnek: Yarın saat 08:00 için alarm kur.")
            day = args.get("day")
            target = now.replace(hour=int(match[1]), minute=int(match[2]), second=0, microsecond=0)
            if day == "yarın" or (not day and target <= now):
                target += timedelta(days=1)
            if target <= now:
                raise ActionError("Bu saat bugün geçti. Yarın veya ileri bir saat belirt.")
            due = target.timestamp()
        with closing(self.connect()) as db, db:
            new_id = db.execute("INSERT INTO alerts(due,kind,label) VALUES(?,?,?)",
                                (due, kind, label)).lastrowid
        local = datetime.fromtimestamp(due, now.tzinfo)
        what = f"Hatırlatıcı: {label}" if kind == "reminder" else "Alarm"
        return ActionResult(f"{what}. {local:%d.%m.%Y %H:%M} için kaydedildi. Numarası {new_id}.")

    def list(self):
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,due,label FROM alerts ORDER BY due LIMIT 20").fetchall()
        if not rows:
            return ActionResult("Bekleyen alarm veya hatırlatıcı yok.")
        return ActionResult("\n".join(
            f"#{key} · {datetime.fromtimestamp(due):%d.%m %H:%M} · {label}"
            for key, due, label in rows
        ))

    def cancel(self, alert_id):
        if not re.fullmatch(r"\d{1,9}", str(alert_id)):
            raise ActionError("İptal etmek için kaydın numarasını söyle.")
        with closing(self.connect()) as db, db:
            deleted = db.execute("DELETE FROM alerts WHERE id=?", (int(alert_id),)).rowcount
        return ActionResult("Kayıt iptal edildi." if deleted else "Bu numarayla bekleyen bir kayıt yok.")

    def pop_due(self):
        if not self.path.exists():
            return []
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT id,kind,label FROM alerts WHERE due<=? ORDER BY due",
                              (self.now().timestamp(),)).fetchall()
            db.executemany("DELETE FROM alerts WHERE id=?", ((row[0],) for row in rows))
        return rows
