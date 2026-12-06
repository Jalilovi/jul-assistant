import queue
import threading
import tkinter as tk
from tkinter import messagebox
import webbrowser

from .assistant import Assistant
from .settings import Settings
from .voice import LiveConversation, WakeDetector, wake_available
from .windows import acquire_instance, get_preference, set_preference, set_windows_startup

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
        self.wake_detector = None
        self.mode = "idle"
        self.pending_voice = False
        self.pending_text = None
        self.closing = False
        self.links = 0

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
        if not hidden or not self.tray:
            self.show_panel()
        if warning:
            self.add_message("Jül", warning)
        self.apply_startup()
        self.root.after(50, self.poll)
        self.root.after(200, self.start_wake)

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
        root.bind("<Escape>", lambda _: self.hide_panel())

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

        self.status = tk.StringVar(value="Hazır")
        self.meter = tk.StringVar()
        state = tk.Frame(root, bg=SURFACE, padx=13, pady=8)
        state.pack(fill="x", padx=20, pady=(0, 10))
        tk.Label(state, text="●", fg=COPPER, bg=SURFACE).pack(side="left")
        tk.Label(state, textvariable=self.status, fg=TEXT, bg=SURFACE,
                 font=(FONT, 10)).pack(side="left", padx=7)
        tk.Label(state, textvariable=self.meter, fg=COPPER, bg=SURFACE,
                 font=(FONT, 10, "bold")).pack(side="right")

        self.feed = tk.Text(root, bg=BG, fg=TEXT, wrap="word", bd=0, highlightthickness=0,
                            width=1, height=1,
                            font=(FONT, 11), padx=6, pady=4, spacing2=4, cursor="arrow")
        self.feed.tag_configure("speaker", foreground=COPPER, font=(FONT, 10, "bold"))
        self.feed.tag_configure("card", background=SURFACE, foreground=TEXT,
                                font=(FONT, 12, "bold"), lmargin1=10, lmargin2=10,
                                spacing1=7, spacing3=8)
        self.feed.configure(state="disabled")
        footer = tk.Frame(root, bg=BG)
        footer.pack(side="bottom", fill="x", padx=20, pady=(0, 12))
        self.privacy = self.button(footer, "", self.toggle_privacy)
        self.privacy.pack(side="left")
        self.refresh_privacy()

        composer = tk.Frame(root, bg=BG)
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
        self.add_message("Jül", "Bir soru yazabilir veya mikrofonu açıp konuşabilirsin.")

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

    def show_panel(self):
        self.root.deiconify()
        self.root.lift()
        self.entry.focus_set()

    def hide_panel(self):
        if self.tray:
            self.root.withdraw()
        else:
            self.shutdown()

    def refresh_privacy(self):
        label = "Uyandırma: açık" if self.wake_enabled else "Uyandırma: kapalı"
        self.privacy.configure(text=label)

    def add_message(self, label, message):
        self.feed.configure(state="normal")
        self.feed.insert("end", f"{label}\n", "speaker")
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
        if not wake_available():
            self.status.set("Hazır · Uyandırma modelleri eksik")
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
                self.emit("notice", "Uyandırma mikrofonunu veya Vosk modellerini kontrol et.")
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

    def request_voice(self):
        self.show_panel()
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
        voice = LiveConversation(self.assistant, self.emit, self.voice_stop, self.text_inbox)
        self.launch_worker(voice.start, "voice_done")

    def send_text(self):
        message = self.entry.get().strip()
        if not message or len(message) > 4000 or self.mode == "text" or self.pending_text:
            return
        self.entry.delete(0, "end")
        self.add_message("Sen", message)
        if self.mode == "live":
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
            elif event == "playback":
                self.meter.set("▂ ▅ ▃ ▇ ▂" if data else "")
            elif event in ("assistant", "notice", "user"):
                self.add_message("Sen" if event == "user" else "Jül", data)
                if event == "notice" and self.root.state() == "withdrawn":
                    self.show_panel()
            elif event == "details":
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
                    self.request_voice()
                elif data is not None:
                    self.start_wake()
                else:
                    self.status.set("Uyandırma kullanılamıyor")
            elif event == "voice_done":
                self.mode = "idle"
                self.meter.set("")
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
        self.closing = True
        self.wake_stop.set()
        self.voice_stop.set()
        if self.tray:
            self.tray.stop()
        self.root.destroy()

    def run(self):
        if self.instance:
            self.root.mainloop()
        else:
            messagebox.showinfo("Jül", "Jül zaten açık. Windows tepsisinden açabilirsin.")
            self.root.destroy()

