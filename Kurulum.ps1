param([switch]$SkipWakeModels)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$julPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $julPython)) {
    python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Python sanal ortamı oluşturulamadı.' }
}
& $julPython -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Python paketleri kurulamadı.' }

if (-not (Test-Path -LiteralPath 'Gemini_API.json')) {
    Copy-Item -LiteralPath 'Gemini_API.example.json' -Destination 'Gemini_API.json'
}

if (-not $SkipWakeModels) {
    & $julPython -m jul.wake_models
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'Uyandirma modelleri indirilemedi. Jul > Ayarlar > Modelleri indir ile tekrar dene.'
    }
}

Write-Host 'Gemini_API.json dosyasına anahtarını ekle, ardından Baslat.cmd dosyasını aç.'

