# Jül

Jül, Windows için Türkçe, sesli bir kişisel asistan. Windows tepsisinde bekler. **“Uyan Jül”** veya **“Wake Up Jul”** dediğinde animasyonlu grafit ve bakır paneli tam ekran açar ve Gemini Live’a bağlanır. Tam ekranı **F11** veya **Esc** ile kapatabilirsin.

## Windows kurulumu

1. Windows 10/11 x64 ve Python 3.12 x64 kullan. Python kurulurken **Add Python to PATH** seçeneğini işaretle.
2. GitHub’da **Code → Download ZIP** ile dosyaları indir ve kalıcı bir klasöre çıkar. PowerShell’i bu klasörde aç ve çalıştır:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Kurulum.ps1
   ```

   Kurulum sanal ortamı oluşturur, Python paketlerini yükler, iki [Vosk modelini](https://alphacephei.com/vosk/models) indirir ve boş `Gemini_API.json` dosyasını oluşturur. Modelleri atlayıp mikrofon düğmesini elle kullanmak için komuta `-SkipWakeModels` ekle.

3. [Google AI Studio](https://aistudio.google.com/apikey) üzerinden API anahtarı al. **Yerel** `Gemini_API.json` dosyasındaki `"api_key": ""` alanına anahtarını yaz. Örnek dosyaya anahtar ekleme. İstersen `GEMINI_API_KEY` ortam değişkenini kullanabilirsin.
4. **Baslat.cmd** dosyasını aç. Windows mikrofon izinlerinde masaüstü uygulamalarının erişimine izin ver. **Ayarlar** bölümünden animasyonu, tam ekranı, Windows başlangıcını, uyandırmayı, modelleri ve konuşma sonu beklemesini düzenleyebilirsin. Bir güncellemede mevcut `Gemini_API.json` dosyanı koru.

## Demo

- **“Uyan Jül” → “Tiflis’te bugün hava nasıl?” → “Peki yarın?”** Panelde “Dinliyor” görünce konuş. Cevabı sesli dinle ve hava kartını kontrol et. Aynı iki hava sorusunu yazıyla da deneyebilirsin.
- **`240 * %15`** yaz. Sonuç `36`. Hesap makinesi ve yazıyla hava durumu Gemini anahtarı olmadan kullanılabilir. Hava için internet gerekir.
- **“Webde Python 3.12’nin yeniliklerini araştır.”** Sonuçla birlikte tıklanabilir kaynaklar görünür. **“Not Defteri’ni aç.”** komutu, eşleşen Windows uygulamasını açar.

## Ses ve veri

- Jül, uyandırma açıkken ve anahtar hazırken eksik Vosk modellerini ilk açılışta indirmeyi dener. İndirme kesilirse **Ayarlar → Modelleri indir** ile yeniden dene. İki model toplam yaklaşık 75 MB boyutunda ve Windows’ta `%LOCALAPPDATA%\JulAssistant\models` dizininde saklanır. Modeller yüklenirken mikrofon düğmesiyle sohbet başlatabilirsin.

- Boştayken iki uyandırma sözü Vosk ile bilgisayarda aranır. Jül uyandıktan sonra canlı mikrofon sesi Gemini’ye gider. Mikrofonu tamamen kapatmak için **Uyandırma: kapalı** durumuna geç ve varsa canlı oturumu sonlandır. Ham ses diske yazılmaz.
- Jül konuşma bitişini otomatik algılar. Yeni kurulumlarda varsayılan sessizlik süresi 1700 ms. Erken yanıt verirse **Ayarlar**’dan yükselt. Jül, Gemini’nin **Charon** sesini kullanır. Yanıt sesli okunurken ve hoparlör yankısı sönene kadar mikrofon akışı gönderilmez. Devam etmek için **Dinliyor** durumunu bekle.
- Paneldeki kare düğme canlı oturumu kapatır. İki dakika sesli sohbet etkinliği görülmezse Jül yeniden tepside uyandırma sözünü bekler. Çıkış için tepsi menüsünü kullan.
- Gemini sohbeti, [Gemini Live](https://ai.google.dev/gemini-api/docs/live) ve [Google Search ile kaynaklandırma](https://ai.google.dev/gemini-api/docs/google-search) anahtar ve model erişimi gerektirir. Google Search kullanımı ücretli proje gerektirebilir. Kota ve ücretler [Google’ın planına](https://ai.google.dev/gemini-api/docs/pricing) bağlıdır. Hava durumu [Open-Meteo](https://open-meteo.com/) verisini kullanır. Eski `gemini-2.5-flash` ayarı otomatik olarak `gemini-3.5-flash-lite` modeline geçirilir.
- Gemini uygulama adını yorumlar. Jül yalnızca kendi listesinde bulduğu Windows uygulaması veya Başlat menüsü kısayolunu çalıştırır. Terminal komutları ve serbest dosya yolları araç olarak sunulmaz.

## Geliştirme

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Windows paneli ve J monogramı, tepsi ve başlangıç akışı, ses sağlayıcısı, hesaplama, hava ve araştırma araçları Jül için sıfırdan yazıldı. JARVIS arşivinden dosya veya kod alınmadı.

Güncelleme doğrulamasında 17 otomatik test geçti. Windows’ta panel, tam ekran, ayarlar ve uyanış animasyonu denendi. Yankı engelleme, Gemini oturumu yenileme ve araç yanıtları simülasyonla sınandı. Yeni sürümün gerçek mikrofonla uyandırma performansı ve kullanıcı anahtarıyla canlı Gemini oturumu henüz uçtan uca doğrulanmadı.

