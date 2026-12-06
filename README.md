# Jül

Jül, Windows için Türkçe, sesli bir kişisel asistan. Windows tepsisinde bekler. **“Uyan Jül”** veya **“Wake Up Jul”** dediğinde animasyonlu grafit ve bakır paneli tam ekran açar ve Gemini Live’a bağlanır. Tam ekranı **F11** veya **Esc** ile kapatabilirsin.

## Windows kurulumu

1. Windows 10/11 x64 ve Python 3.12 x64 kullan. Python kurulurken **Add Python to PATH** seçeneğini işaretle.
2. GitHub’da **Code → Download ZIP** ile dosyaları indir ve kalıcı bir klasöre çıkar. PowerShell’i bu klasörde aç ve çalıştır:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Kurulum.ps1
   ```

   Kurulum sanal ortamı oluşturur, Python paketlerini yükler, [Whisper Base modelini](https://huggingface.co/Systran/faster-whisper-base) indirir ve gerekiyorsa boş `Gemini_API.json` dosyası oluşturur. Eski sürümden geçerken yeni `Kurulum.ps1` dosyasını bir kez çalıştır. İndirmeyi atlamak için `-SkipWakeModels` seçeneğini kullanabilirsin.

3. [Google AI Studio](https://aistudio.google.com/apikey) üzerinden API anahtarı al. **Yerel** `Gemini_API.json` dosyasındaki `"api_key": ""` alanına anahtarını yaz. Örnek dosyaya anahtar ekleme. İstersen `GEMINI_API_KEY` ortam değişkenini kullanabilirsin.
4. **Baslat.cmd** dosyasını aç. Windows mikrofon izinlerinde masaüstü uygulamalarının erişimine izin ver. **Ayarlar** bölümünden animasyonu, tam ekranı, Windows başlangıcını, uyandırmayı, modelleri ve konuşma sonu beklemesini düzenleyebilirsin. Bir güncellemede mevcut `Gemini_API.json` dosyanı koru.

## Demo

- **“Seni kim yaptı?”** Jül’ün yaratıcısını **Sezo (Jalilovi)** olarak tanıtır. Google Gemini sesli ve yazılı sohbet motorudur.
- **“Saat kaç?”** Windows’un yerel saatini verir. **“Gürcistan’da saat kaç?”** Tiflis saat diliminden hesaplanır.
- **“Beş dakika sonra biyoloji çalışmayı hatırlat”**, **“Yarın saat 07:00 için alarm kur”**, **“Alarmları listele”** ve **“Alarmı 2 iptal et”** komutları kayıtları yerel olarak yönetir. Jül tepside açıkken ses ve Windows bildirimi verir. Kapalıyken süresi gelen kayıtları sonraki açılışta bildirir.

- **“Uyan Jül” → “Tiflis’te bugün hava nasıl?” → “Peki yarın?”** Panelde “Dinliyor” görünce konuş. Cevabı sesli dinle ve hava kartını kontrol et. Aynı iki hava sorusunu yazıyla da deneyebilirsin.
- **`240 * %15`** yaz. Sonuç `36`. Hesap makinesi ve yazıyla hava durumu Gemini anahtarı olmadan kullanılabilir. Hava için internet gerekir.
- **“Webde Python 3.12’nin yeniliklerini araştır.”** Sonuçla birlikte tıklanabilir kaynaklar görünür. **“Not Defteri’ni aç.”** komutu, eşleşen Windows uygulamasını açar.

- **“Mikrofonumu kapatabilir misin?”** Jül’ün sesli oturumunu ve uyandırma dinlemesini kapatır. **“Uykuya geç”** oturumu bitirir. **“Kendini kapatabilir misin?”** Jül uygulamasından çıkar. Bu üç komutu yazıyla da kullanabilirsin.

## Ses ve veri

- Uyandırma sözleri arasında **Uyan Jül**, **Wake Up Jul**, **Uyan**, **Kalk**, **Kalk Jül** ve **Arise** bulunur. **“Kapan”** komutu, animasyonlar açıksa paneli soluklaştırarak uygulamadan çıkar.
- İnternet araştırması önce Gemini’nin kaynaklandırmasını kullanır. Erişim yoksa isteğe bağlı Brave anahtarıyla web sonuçlarını, o da yoksa Vikipedi kaynaklarıyla tarayıcı arama bağlantısını gösterir. Brave anahtarını **Ayarlar**’dan veya `BRAVE_SEARCH_API_KEY` ile ekleyebilirsin.

- Jül, uyandırma açık ve anahtar hazırken eksik Whisper modelini indirmeyi dener. Kesilirse **Ayarlar → Modelleri indir** ile yeniden dene. Yaklaşık 148 MB boyutundaki model `%LOCALAPPDATA%\JulAssistant\whisper-base` dizininde saklanır. Model beklerken, Jül açıksa **Ctrl+Alt+J** veya mikrofon düğmesiyle sesli oturum açabilirsin.

- Boştayken ses yalnızca bilgisayarda işlenir. “Uyan Jül” ve “Wake Up Jul” komutlarını Whisper tanır. Jül uyandıktan sonra canlı mikrofon sesi Gemini’ye gider. Ham ses diske yazılmaz.
- Jül konuşma bitişini otomatik algılar. Yeni kurulumlarda varsayılan sessizlik süresi 1700 ms. Erken yanıt verirse **Ayarlar**’dan yükselt. Jül, Gemini’nin **Charon** sesini kullanır. Yanıt sesli okunurken ve hoparlör yankısı sönene kadar mikrofon akışı gönderilmez. Devam etmek için **Dinliyor** durumunu bekle.
- Paneldeki kare düğme canlı oturumu kapatır. İki dakika sesli sohbet etkinliği görülmezse Jül yeniden tepside uyandırma sözünü bekler. Çıkış için tepsi menüsünü kullan.
- Gemini sohbeti, [Gemini Live](https://ai.google.dev/gemini-api/docs/live) ve [Google Search ile kaynaklandırma](https://ai.google.dev/gemini-api/docs/google-search) anahtar ve model erişimi gerektirir. Google Search kullanımı ücretli proje gerektirebilir. Kota ve ücretler [Google’ın planına](https://ai.google.dev/gemini-api/docs/pricing) bağlıdır. Hava durumu [Open-Meteo](https://open-meteo.com/) verisini kullanır. Eski `gemini-2.5-flash` ayarı otomatik olarak `gemini-3.5-flash-lite` modeline geçirilir.
- Gemini uygulama adını yorumlar. Jül sistem uygulamalarına, Başlat menüsü kısayollarına ve Windows’un bildirdiği paketli uygulamalara erişir. Windows 11 Not Defteri için hem “Not Defteri” hem “Notepad” kullanılabilir.

## Geliştirme

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Windows paneli ve J monogramı, tepsi ve başlangıç akışı, ses sağlayıcısı, hesaplama, hava ve araştırma araçları Jül için sıfırdan yazıldı. JARVIS arşivinden dosya veya kod alınmadı.

Windows’ta panel, tam ekran, ayarlar ve uyanış animasyonu denendi. Windows’un Not Defteri uygulama kimliği doğrulandı. Komutlar, uyandırma sözcükleri, yankı engelleme, Gemini oturumu yenileme ve araç çağrıları otomatik testlerle sınandı. Whisper’ın gerçek mikrofonla uyandırma performansı ve kullanıcı anahtarıyla canlı Gemini oturumu henüz uçtan uca doğrulanmadı.

