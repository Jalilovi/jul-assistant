# Jül

Jül, Windows için Türkçe, sesli bir kişisel asistan. Windows tepsisinde bekler. **“Uyan Jül”** veya **“Wake Up Jul”** dediğinde grafit ve bakır renkli sohbet panelini açar ve Gemini Live’a bağlanır.

## Windows kurulumu

1. Windows 10/11 x64 ve Python 3.12 x64 kullan. Python kurulurken **Add Python to PATH** seçeneğini işaretle.
2. GitHub’da **Code → Download ZIP** ile dosyaları indir ve kalıcı bir klasöre çıkar. PowerShell’i bu klasörde aç ve çalıştır:

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Kurulum.ps1
   ```

   Kurulum sanal ortamı oluşturur, Python paketlerini yükler, iki [Vosk modelini](https://alphacephei.com/vosk/models) indirir ve boş `Gemini_API.json` dosyasını oluşturur. Modelleri atlayıp mikrofon düğmesini elle kullanmak için komuta `-SkipWakeModels` ekle.

3. [Google AI Studio](https://aistudio.google.com/apikey) üzerinden API anahtarı al. **Yerel** `Gemini_API.json` dosyasındaki `"api_key": ""` alanına anahtarını yaz. Örnek dosyaya anahtar ekleme. İstersen `GEMINI_API_KEY` ortam değişkenini kullanabilirsin.
4. **Baslat.cmd** dosyasını aç. Windows mikrofon izinlerinde masaüstü uygulamalarının erişimine izin ver. Jül’ün tepsi simgesinden **Windows ile başlat** ve **Uyandırma mikrofonu** seçeneklerini değiştirebilirsin. Tercihler mevcut Windows kullanıcısı için saklanır.

## Demo

- **“Uyan Jül” → “Tiflis’te bugün hava nasıl?” → “Peki yarın?”** Panelde “Dinliyor” görünce konuş. Cevabı sesli dinle ve hava kartını kontrol et. Aynı iki hava sorusunu yazıyla da deneyebilirsin.
- **`240 * %15`** yaz. Sonuç `36`. Hesap makinesi ve yazıyla hava durumu Gemini anahtarı olmadan kullanılabilir. Hava için internet gerekir.
- **“Webde Python 3.12’nin yeniliklerini araştır.”** Sonuçla birlikte tıklanabilir kaynaklar görünür. **“Not Defteri’ni aç.”** komutu, eşleşen Windows uygulamasını açar.

## Ses ve veri

- **Uyandırma modelleri eksik** görünürse `Kurulum.ps1` komutunu `-SkipWakeModels` eklemeden çalıştırıp Jül’ü tepsiden tamamen kapat ve yeniden aç. Modeller eksikken de mikrofon düğmesiyle sesli sohbet başlatabilirsin. Elle sesli sohbet ve genel yazılı sohbet için Gemini anahtarı gerekir.

- Boştayken iki uyandırma sözü Vosk ile bilgisayarda aranır. Jül uyandıktan sonra canlı mikrofon sesi Gemini’ye gider. Mikrofonu tamamen kapatmak için **Uyandırma: kapalı** durumuna geç ve varsa canlı oturumu sonlandır. Ham ses diske yazılmaz.
- Jül konuşma bitişini otomatik algılar. Varsayılan sessizlik süresi 1500 ms. Erken yanıt verirse `Gemini_API.json` içindeki `silence_ms` ayarını yükselt. Uyanınca panelin “Dinliyor” durumuna gelmesini bekle. Kulaklık, Jül’ün kendi sesinin mikrofona geri girmesini azaltır.
- Paneldeki kare düğme canlı oturumu kapatır. İki dakika sesli sohbet etkinliği görülmezse Jül yeniden tepside uyandırma sözünü bekler. Çıkış için tepsi menüsünü kullan.
- Gemini sohbeti, [Gemini Live](https://ai.google.dev/gemini-api/docs/live) ve [Google Search ile kaynaklandırma](https://ai.google.dev/gemini-api/docs/google-search) anahtar ve model erişimi gerektirir. Kota ve ücretler [Google’ın planına](https://ai.google.dev/gemini-api/docs/pricing) bağlıdır. Hava durumu [Open-Meteo](https://open-meteo.com/) verisini kullanır.
- Gemini uygulama adını yorumlar. Jül yalnızca kendi listesinde bulduğu Windows uygulaması veya Başlat menüsü kısayolunu çalıştırır. Terminal komutları ve serbest dosya yolları araç olarak sunulmaz.

## Geliştirme

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Windows paneli ve J monogramı, tepsi ve başlangıç akışı, ses sağlayıcısı, hesaplama, hava ve araştırma araçları Jül için sıfırdan yazıldı. JARVIS arşivinden dosya veya kod alınmadı.

V1 doğrulamasında 10 otomatik test geçti. Windows’ta panel ve yazılı hesaplama denendi, ses aygıtlarının giriş ve çıkış biçimleri kontrol edildi. Araç çağrıları, hava takibi ve Gemini ses mesajları simüle edildi. Gerçek Gemini bağlantısı, uyandırma sözcükleri, tepsi ve Windows ile otomatik başlangıç tam kurulumla henüz denenmedi.

