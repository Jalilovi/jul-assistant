from math import sin, tau
import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import messagebox
import webbrowser

from .assistant import CONTROL_MESSAGES, Assistant, control_command
from .settings import Settings, SettingsFileError
from .voice import LiveConversation
from .wake_models import WakeDetector, install_models, wake_available
from .windows import acquire_instance, get_preference, listen_hotkey, set_preference, set_windows_startup

BG = "#18191D"
SURFACE = "#242327"
BORDER = "#503C35"
COPPER = "#D99971"
TEXT = "#F1E6DB"
DIM = "#B8AAA1"
FONT = "Segoe UI"


def icon_image():
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (128, 128))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((5, 5, 122, 122), radius=27, fill=BG, outline=COPPER, width=5)
    draw.polygon(((75, 28), (94, 22), (94, 79), (88, 94), (75, 102),
                  (52, 102), (32, 94), (53, 75), (56, 85), (69, 85), (75, 77)),
                 fill=COPPER)
    return image


class TrayApp:
    def __init__(self, hidden=False):
        self.root = tk.Tk()
        self.root.withdraw()
        self.instance = acquire_instance()
        self.tray = None
        if not self.instance:
            return
        self.events = queue.Queue()
        self.text_inbox = queue.Queue(maxsize=4)
        self.voice_stop = threading.Event()
        self.wake_stop = threading.Event()
        self.hotkey_stop = threading.Event()
        self.live_voice = None
        self.wake_detector = None
        self.mode = "idle"
        self.pending_voice = False
        self.pending_text = None
        self.closing = False
        self.links = 0
        self.installing_models = False
        self.model_download_attempted = False
        self.model_status = tk.StringVar(value="")
        self.hotkey_status = tk.StringVar(value="Uyandırma kısayolu: Ctrl+Alt+J")
        self.settings_window = None
        self.open_animation_id = None
        self.wake_animation_id = None
        self.phase = 0

        warning = ""
        try:
            settings = Settings.load()
        except (ValueError, OSError):
            settings = Settings()
            warning = ("Gemini_API.json ayarlarını okuyamadım. "
                       "Dosyayı örnek ayarla karşılaştırıp Jül’ü yeniden aç.")
        self.assistant = Assistant(settings)
        self.wake_enabled = get_preference("WakeWord", settings.wake_word_enabled)
        self.startup_enabled = get_preference("Startup", settings.start_with_windows)
        self.build_panel()
        self.make_tray()
        threading.Thread(target=listen_hotkey, args=(self.hotkey_stop, lambda: self.emit("hotkey"),
                                                    lambda ready: self.emit("hotkey_ready", ready)),
                         daemon=True).start()
        if not hidden or not self.tray:
            self.show_panel()
        if warning:
            self.add_message("Jül", warning)
        self.apply_startup()
        self.root.after(50, self.poll)
        self.root.after(200, self.start_wake)
        self.root.after(1000, self.check_alerts)

    def build_panel(self):
        root = self.root
        root.title("Jül")
        root.configure(bg=BG)
        root.minsize(365, 440)
        width, height = 445, 585
        x = max(0, root.winfo_screenwidth() - width - 24)
        y = max(0, root.winfo_screenheight() - height - 86)
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.protocol("WM_DELETE_WINDOW", self.hide_panel)
        root.bind("<Escape>", lambda _: self.leave_fullscreen())
        root.bind("<F11>", lambda _: self.toggle_fullscreen())
        root.bind("<Control-comma>", lambda _: self.open_settings())

        header = tk.Frame(root, bg=BG)
        header.pack(fill="x", padx=20, pady=(14, 8))
        try:
            from PIL import Image, ImageTk

            icon = icon_image()
            self.app_icon = ImageTk.PhotoImage(icon)
            self.monogram = ImageTk.PhotoImage(icon.resize((36, 36), Image.Resampling.LANCZOS))
            root.iconphoto(True, self.app_icon)
            tk.Label(header, image=self.monogram, bg=BG).pack(side="left", padx=(0, 10))
        except ImportError:
            pass
        tk.Label(header, text="Jül", font=("Georgia", 25), bg=BG, fg=TEXT).pack(side="left")
        self.button(header, "Tepsiye al", self.hide_panel).pack(side="right")
        self.button(header, "Tam ekran", self.toggle_fullscreen).pack(side="right", padx=6)
        self.button(header, "Ayarlar", self.open_settings).pack(side="right")

        self.body = tk.Frame(root, bg=BG)
        self.body.pack(fill="both", expand=True)
        root.bind("<Configure>", self.resize_body)
        self.status = tk.StringVar(value="Hazır")
        self.is_speaking = False
        state = tk.Frame(self.body, bg=SURFACE, padx=13, pady=8,
                         highlightbackground=BORDER, highlightthickness=1)
        state.pack(fill="x", padx=20, pady=(0, 10))
        tk.Label(state, text="●", fg=COPPER, bg=SURFACE).pack(side="left")
        tk.Label(state, textvariable=self.status, fg=TEXT, bg=SURFACE,
                 font=(FONT, 10)).pack(side="left", padx=7)
        self.wave = tk.Canvas(state, width=66, height=24, bg=SURFACE, highlightthickness=0)
        self.wave.pack(side="right")
        self.animate_wave()

        self.feed = tk.Text(self.body, bg=BG, fg=TEXT, wrap="word", bd=0, highlightthickness=0,
                            width=1, height=1,
                            font=(FONT, 12), padx=12, pady=8, spacing2=4, cursor="arrow")
        self.feed.tag_configure("speaker", foreground=COPPER, font=(FONT, 10, "bold"), spacing1=7)
        self.feed.tag_configure("user", foreground="#E7C9B6", font=(FONT, 10, "bold"), spacing1=7)
        self.feed.tag_configure("card", background=SURFACE, foreground=TEXT,
                                font=(FONT, 12, "bold"), lmargin1=10, lmargin2=10,
                                spacing1=7, spacing3=8)
        self.feed.configure(state="disabled")
        footer = tk.Frame(self.body, bg=BG)
        footer.pack(side="bottom", fill="x", padx=20, pady=(0, 12))
        self.privacy = self.button(footer, "", self.toggle_privacy)
        self.privacy.pack(side="left")
        self.refresh_privacy()

        composer = tk.Frame(self.body, bg=BG)
        composer.pack(side="bottom", fill="x", padx=20, pady=(10, 7))
        self.entry = tk.Entry(composer, bg=SURFACE, fg=TEXT, insertbackground=TEXT, relief="flat",
                              width=1,
                              highlightthickness=1, highlightbackground=BORDER,
                              highlightcolor=COPPER, font=(FONT, 11))
        self.entry.pack(side="left", fill="both", expand=True, ipady=10)
        self.entry.bind("<Return>", lambda _: self.send_text())
        self.button(composer, "Gönder", self.send_text).pack(side="left", padx=(6, 0))
        self.mic = self.button(composer, "🎙", self.toggle_voice, fill=COPPER,
                               foreground=BG, size=20)
        self.mic.pack(side="left", padx=(8, 0))

        self.feed.pack(fill="both", expand=True, padx=20)
        self.wake_canvas = tk.Canvas(root, width=172, height=172, bg=BG, highlightthickness=1,
                                     highlightbackground=BORDER)
        self.add_message("Jül", "Bir soru yazabilir veya mikrofonu açıp konuşabilirsin.")

    def resize_body(self, event):
        if event.widget is self.root:
            self.body.pack_configure(padx=max(0, (event.width - 1000) // 2))

    def animate_wave(self):
        self.wave.delete("all")
        label = self.status.get()
        active = self.is_speaking or label == "Dinliyor" or "bağlanıyor" in label
        if active and self.assistant.settings.animations and self.root.state() != "withdrawn":
            self.phase += 0.32
        for index in range(7):
            height = 2
            if active:
                height += 2 + abs(sin(self.phase + index * 0.85)) * (7 if self.is_speaking else 4)
            x = 9 + 8 * index
            self.wave.create_line(x, 12 - height, x, 12 + height, width=2,
                                  fill=COPPER if active else BORDER, capstyle="round")
        self.root.after(50 if active else 180, self.animate_wave)

    def animate_open(self, step=0):
        self.open_animation_id = None
        self.root.attributes("-alpha", min(1.0, 0.68 + step * 0.065))
        if step < 5:
            self.open_animation_id = self.root.after(24, self.animate_open, step + 1)

    def animate_wake(self, step=0):
        self.wake_animation_id = None
        self.wake_canvas.delete("all")
        if step >= 20 or self.root.state() == "withdrawn":
            self.wake_canvas.place_forget()
            return
        self.wake_canvas.place(relx=0.5, rely=0.45, anchor="center")
        for offset, color in ((0, COPPER), (12, BORDER), (24, "#2C2728")):
            radius = 28 + (step * 2 + offset) % 53
            self.wake_canvas.create_oval(86 - radius, 86 - radius, 86 + radius, 86 + radius,
                                         outline=color, width=2)
        self.wake_canvas.create_text(86, 86, text="Jül", fill=TEXT, font=("Georgia", 28))
        self.wake_animation_id = self.root.after(28, self.animate_wake, step + 1)

    def button(self, parent, label, callback, fill=SURFACE, foreground=TEXT, size=10):
        return tk.Button(parent, text=label, command=callback, bg=fill, fg=foreground,
                         activebackground=BORDER, activeforeground=TEXT,
                         relief="flat", cursor="hand2", padx=10, pady=3,
                         font=(FONT, size), bd=0)

    def make_tray(self):
        if self.root.tk.call("tk", "windowingsystem") != "win32":
            return
        try:
            import pystray

            self.tray = pystray.Icon("jul", icon_image(), "Jül", pystray.Menu(
                pystray.MenuItem("Jül’ü göster", lambda *_: self.emit("show"), default=True),
                pystray.MenuItem("Sesli sohbeti başlat", lambda *_: self.emit("hotkey")),
                pystray.MenuItem("Uyandırma mikrofonu", lambda *_: self.emit("privacy"),
                                  checked=lambda _: self.wake_enabled),
                pystray.MenuItem("Windows ile başlat", lambda *_: self.emit("startup"),
                                  checked=lambda _: self.startup_enabled),
                pystray.MenuItem("Çıkış", lambda *_: self.emit("quit")),
            ))
            self.tray.run_detached()
        except (ImportError, OSError):
            self.tray = None
            self.add_message("Jül", "Windows tepsisi için requirements.txt paketlerini kur.")

    def apply_startup(self):
        if not self.tray:
            return
        try:
            set_windows_startup(self.startup_enabled)
        except OSError:
            self.add_message("Jül", "Windows başlangıç ayarı değiştirilemedi.")

    def show_panel(self, waking=False):
        opening = self.root.state() == "withdrawn"
        self.root.deiconify()
        if opening:
            self.root.attributes("-fullscreen", self.assistant.settings.fullscreen)
            if self.assistant.settings.animations:
                self.animate_open()
        if waking and self.assistant.settings.animations:
            if self.wake_animation_id:
                self.root.after_cancel(self.wake_animation_id)
            self.animate_wake()
        self.root.lift()
        self.entry.focus_set()

    def leave_fullscreen(self):
        if self.root.attributes("-fullscreen"):
            self.root.attributes("-fullscreen", False)
        else:
            self.hide_panel()

    def toggle_fullscreen(self):
        self.root.attributes("-fullscreen", not self.root.attributes("-fullscreen"))

    def check_alerts(self):
        if self.closing:
            return
        try:
            for _, kind, label in self.assistant.alerts.pop_due():
                title = "Alarm" if kind == "alarm" else "Hatırlatıcı"
                self.add_message("Jül", f"{title} · {label}" if label != title else title)
                if self.tray:
                    try:
                        self.tray.notify(label, f"Jül · {title}")
                    except (NotImplementedError, OSError):
                        self.show_panel()
                else:
                    self.show_panel()
                try:
                    import winsound

                    if self.live_voice:
                        self.live_voice.playback.suppress_for(2)
                    winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
                except (ImportError, RuntimeError):
                    self.root.bell()
        except (OSError, sqlite3.Error):
            pass
        finally:
            self.root.after(1000, self.check_alerts)

    def hide_panel(self):
        if self.open_animation_id:
            self.root.after_cancel(self.open_animation_id)
            self.open_animation_id = None
        self.root.attributes("-alpha", 1.0)
        if self.wake_animation_id:
            self.root.after_cancel(self.wake_animation_id)
            self.wake_animation_id = None
        self.wake_canvas.place_forget()
        if self.tray:
            self.root.withdraw()
        else:
            self.shutdown()

    def refresh_privacy(self):
        label = "Uyandırma: açık" if self.wake_enabled else "Uyandırma: kapalı"
        self.privacy.configure(text=label)

    def open_settings(self):
        if self.settings_window and self.settings_window.winfo_exists():
            self.settings_window.lift()
            return
        settings = self.assistant.settings
        window = self.settings_window = tk.Toplevel(self.root)
        window.title("Jül · Ayarlar")
        window.configure(bg=BG)
        window.transient(self.root)
        window.resizable(False, False)
        panel = tk.Frame(window, bg=BG, padx=22, pady=18)
        panel.pack(fill="both", expand=True)
        fields = {}
        for row, (label, name, initial) in enumerate((
            ("Yeni Gemini API anahtarı", "api_key", ""),
            ("Yeni Brave arama anahtarı", "brave_search_api_key", ""),
            ("Yazılı sohbet modeli", "text_model", settings.text_model),
            ("Sesli sohbet modeli", "live_model", settings.live_model),
            ("Konuşma sonu beklemesi (ms)", "silence_ms", str(settings.silence_ms)),
        )):
            tk.Label(panel, text=label, bg=BG, fg=TEXT, anchor="w").grid(
                row=row, column=0, sticky="w", pady=6, padx=(0, 12)
            )
            value = fields[name] = tk.StringVar(value=initial)
            tk.Entry(panel, textvariable=value, bg=SURFACE, fg=TEXT, insertbackground=TEXT,
                     relief="flat", width=34, show="*" if name.endswith("api_key") else "").grid(
                row=row, column=1, sticky="ew", ipady=5
            )
        toggles = {}
        for row, (label, name, initial) in enumerate((
            ("Tam ekran aç", "fullscreen", settings.fullscreen),
            ("Geçiş ve uyanış animasyonları", "animations", settings.animations),
            ("Windows ile başlat", "start_with_windows", self.startup_enabled),
            ("Uyandırma sözcüklerini dinle", "wake_word_enabled", self.wake_enabled),
        ), start=5):
            value = toggles[name] = tk.BooleanVar(value=initial)
            tk.Checkbutton(panel, text=label, variable=value, bg=BG, fg=TEXT,
                           activebackground=BG, activeforeground=COPPER, selectcolor=SURFACE).grid(
                row=row, column=0, columnspan=2, sticky="w", pady=3
            )
        tk.Label(panel, text="Ses: Charon · Türkçe", bg=BG, fg=DIM).grid(
            row=9, column=0, sticky="w", pady=7
        )
        tk.Label(panel, textvariable=self.hotkey_status, bg=BG, fg=DIM).grid(
            row=9, column=1, sticky="e", pady=7
        )
        if not self.installing_models:
            self.model_status.set("Whisper modeli hazır" if wake_available() else "Whisper modeli eksik")
        tk.Label(panel, textvariable=self.model_status, bg=BG, fg=DIM,
                 wraplength=390, justify="left").grid(row=10, column=0, columnspan=2, sticky="w", pady=6)
        self.button(panel, "Modelleri indir", self.download_models).grid(row=11, column=0, sticky="w")
        error = tk.StringVar()
        tk.Label(panel, textvariable=error, bg=BG, fg=COPPER,
                 wraplength=400, justify="left").grid(row=12, column=0, columnspan=2, sticky="w")

        def save():
            options = {name: value.get() for name, value in toggles.items()}
            options.update({name: value.get().strip() for name, value in fields.items()})
            for name in ("api_key", "brave_search_api_key"):
                if not options[name]:
                    del options[name]
            try:
                options["silence_ms"] = int(options["silence_ms"])
                if not options["text_model"] or not options["live_model"]:
                    raise ValueError()
                self.assistant.settings = Settings.save(options)
            except SettingsFileError:
                error.set("Gemini_API.json bozuk. Dosyanın üzerine yazılmadı. Yedeğini alıp örnek JSON ile karşılaştır.")
                return
            except (ValueError, OSError):
                error.set("Model adlarını ve 700–2000 ms aralığını kontrol et. Ayarlar kaydedilemedi.")
                return
            self.startup_enabled = options["start_with_windows"]
            self.wake_enabled = options["wake_word_enabled"]
            self.save_preference("Startup", self.startup_enabled)
            self.save_preference("WakeWord", self.wake_enabled)
            self.refresh_privacy()
            self.apply_startup()
            self.voice_stop.set()
            self.wake_stop.set()
            self.pending_voice = False
            self.root.attributes("-fullscreen", options["fullscreen"])
            window.destroy()
            self.start_wake()

        self.button(panel, "Kaydet", save, fill=COPPER, foreground=BG).grid(row=11, column=1, sticky="e")
        window.bind("<Escape>", lambda _: window.destroy())

    def download_models(self):
        if self.installing_models:
            return
        self.installing_models = self.model_download_attempted = True
        self.model_status.set("Uyandırma modelleri hazırlanıyor")

        def download():
            try:
                install_models(lambda message: self.emit("model_progress", message))
            except ImportError:
                return "Whisper paketi eksik. Güncel Kurulum.ps1’i çalıştır."
            except Exception:
                return "Model indirilemedi. Bağlantını kontrol edip Ayarlar’dan yeniden dene."
            return None

        self.launch_worker(download, "models_done")

    def add_message(self, label, message):
        self.feed.configure(state="normal")
        self.feed.insert("end", f"{label}\n", "user" if label == "Sen" else "speaker")
        self.feed.insert("end", f"{message}\n\n")
        self.feed.configure(state="disabled")
        self.feed.see("end")

    def details(self, result):
        self.feed.configure(state="normal")
        if result.card:
            title, subtitle, value = result.card
            self.feed.insert("end", f"{title}   {value}\n{subtitle}\n", "card")
        for label, url in result.sources:
            self.links += 1
            tag = f"link_{self.links}"
            self.feed.insert("end", label + "\n", tag)
            self.feed.tag_configure(tag, foreground=COPPER, underline=True)
            self.feed.tag_bind(tag, "<Button-1>", lambda _, target=url: webbrowser.open(target))
        if result.card or result.sources:
            self.feed.insert("end", "\n")
        self.feed.configure(state="disabled")
        self.feed.see("end")

    def emit(self, event, data=None):
        self.events.put((event, data))

    def launch_worker(self, work, done):
        def run():
            try:
                self.emit(done, work())
            except Exception:
                self.emit(done, None)
                self.emit("notice", "İşlem tamamlanamadı. Ayarları kontrol edip yeniden dene.")

        threading.Thread(target=run, daemon=True).start()

    def start_wake(self):
        if self.mode != "idle" or self.closing:
            return
        if not self.wake_enabled:
            self.status.set("Uyandırma kapalı")
            return
        if not self.assistant.settings.api_key:
            self.status.set("Hazır · Gemini anahtarı eksik")
            return
        if not wake_available() and not self.model_download_attempted:
            self.download_models()
        if not wake_available():
            self.status.set("Uyandırma modelleri indiriliyor" if self.installing_models
                            else "Uyandırma modelleri eksik · Ayarlar")
            return
        self.mode = "wake"
        self.status.set("Uyuyor · Uyan Jül")
        self.wake_stop.clear()

        def wait():
            try:
                if self.wake_detector is None:
                    self.wake_detector = WakeDetector()
                return self.wake_detector.wait(self.wake_stop)
            except Exception:
                self.emit("notice", "Whisper başlatılamadı. Windows mikrofonunu kontrol et veya Ctrl+Alt+J ile aç.")
                return None

        self.launch_worker(wait, "wake_done")

    def toggle_privacy(self):
        self.wake_enabled = not self.wake_enabled
        self.save_preference("WakeWord", self.wake_enabled)
        self.refresh_privacy()
        if not self.wake_enabled:
            self.pending_voice = False
            self.wake_stop.set()
            self.voice_stop.set()
        self.start_wake()

    def toggle_voice(self):
        if self.mode == "live":
            self.voice_stop.set()
            self.status.set("Uykuya geçiyor")
        else:
            self.request_voice()

    def request_voice(self, waking=False):
        self.show_panel(waking)
        if not self.assistant.settings.api_key:
            self.add_message("Jül", "Sesli sohbet için Gemini_API.json dosyasına API anahtarını ekle.")
            return
        if self.mode == "wake":
            self.pending_voice = True
            self.wake_stop.set()
            return
        if self.mode != "idle":
            return
        self.mode = "live"
        self.voice_stop.clear()
        self.text_inbox = queue.Queue(maxsize=4)
        self.mic.configure(text="■")
        voice = self.live_voice = LiveConversation(self.assistant, self.emit, self.voice_stop, self.text_inbox)
        self.launch_worker(voice.start, "voice_done")

    def send_text(self):
        message = self.entry.get().strip()
        if not message or len(message) > 4000 or self.mode == "text" or self.pending_text:
            return
        self.entry.delete(0, "end")
        self.add_message("Sen", message)
        if command := control_command(message):
            self.apply_control(command)
            return
        if self.mode == "live":
            if request := self.assistant.local_request(message):
                if request[0] in ("identity", "current_time", "schedule_alert", "list_alerts", "cancel_alert", "web_search"):
                    self.launch_worker(lambda: self.assistant.dispatch(*request), "local_result")
                    return
            try:
                self.text_inbox.put_nowait(message)
            except queue.Full:
                self.add_message("Jül", "Önceki mesajların gönderilmesini bekle.")
            return
        if self.mode == "wake":
            self.pending_voice = False
            self.pending_text = message
            self.wake_stop.set()
            return
        self.start_text(message)

    def apply_control(self, command):
        self.add_message("Jül", CONTROL_MESSAGES[command])
        if command == "quit":
            self.shutdown()
            return
        self.pending_voice = False
        self.voice_stop.set()
        if command == "mute":
            self.wake_enabled = False
            self.save_preference("WakeWord", False)
            self.refresh_privacy()
            self.wake_stop.set()
        self.start_wake()

    def start_text(self, message):
        self.mode = "text"
        self.status.set("Yanıtlıyor")
        self.launch_worker(lambda: self.assistant.chat(message), "text_done")

    def save_preference(self, name, value):
        try:
            set_preference(name, value)
        except OSError:
            self.add_message("Jül", "Tercih kaydedilemedi. Bu oturumda geçerli olacak.")

    def poll(self):
        while not self.closing:
            try:
                event, data = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "status":
                self.status.set(data)
            elif event == "assistant_control":
                self.apply_control(data)
            elif event == "hotkey":
                if self.mode == "live":
                    self.show_panel()
                else:
                    self.request_voice(waking=True)
            elif event == "hotkey_ready" and not data:
                self.hotkey_status.set("Kısayol kullanılamıyor · Tepsiden başlat")
            elif event == "playback":
                self.is_speaking = bool(data)
            elif event == "model_progress":
                self.model_status.set(data)
            elif event == "models_done":
                self.installing_models = False
                self.model_status.set(data or "Uyandırma modelleri hazır")
                if not data:
                    self.wake_stop.set()
                    self.wake_detector = None
                self.start_wake()
            elif event in ("assistant", "notice", "user"):
                self.add_message("Sen" if event == "user" else "Jül", data)
                if event == "notice" and self.root.state() == "withdrawn":
                    self.show_panel()
            elif event == "details":
                self.details(data)
            elif event == "local_result" and data:
                self.add_message("Jül", data.text)
                self.details(data)
            elif event == "show":
                self.show_panel()
            elif event == "privacy":
                self.toggle_privacy()
            elif event == "startup":
                self.startup_enabled = not self.startup_enabled
                self.save_preference("Startup", self.startup_enabled)
                self.apply_startup()
            elif event == "quit":
                self.shutdown()
            elif event == "wake_done" and self.mode == "wake":
                self.mode = "idle"
                pending = self.pending_voice
                self.pending_voice = False
                if self.pending_text:
                    message = self.pending_text
                    self.pending_text = None
                    self.start_text(message)
                elif pending or (data and self.wake_enabled):
                    self.request_voice(waking=bool(data))
                elif data is not None:
                    self.start_wake()
                else:
                    self.status.set("Uyandırma kullanılamıyor")
            elif event == "voice_done":
                self.mode = "idle"
                self.live_voice = None
                self.is_speaking = False
                self.mic.configure(text="🎙")
                self.start_wake()
            elif event == "text_done":
                if data:
                    self.add_message("Jül", data.text)
                    self.details(data)
                self.mode = "idle"
                self.start_wake()
        if not self.closing:
            self.root.after(50, self.poll)

    def shutdown(self):
        if self.closing:
            return
        self.closing = True
        self.wake_stop.set()
        self.voice_stop.set()
        self.hotkey_stop.set()
        if self.open_animation_id:
            self.root.after_cancel(self.open_animation_id)
        if self.wake_animation_id:
            self.root.after_cancel(self.wake_animation_id)
        if self.root.state() != "withdrawn" and self.assistant.settings.animations:
            self.fade_close()
        else:
            self.finish_shutdown()

    def fade_close(self, step=0):
        self.root.attributes("-alpha", max(0.0, 1 - step / 14))
        if step < 14:
            self.root.after(34, self.fade_close, step + 1)
        else:
            self.finish_shutdown()

    def finish_shutdown(self):
        if self.tray:
            self.tray.stop()
        self.root.destroy()

    def run(self):
        if self.instance:
            self.root.mainloop()
        else:
            messagebox.showinfo("Jül", "Jül zaten açık. Windows tepsisinden açabilirsin.")
            self.root.destroy()

