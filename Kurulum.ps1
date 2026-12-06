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
    New-Item -ItemType Directory -Force -Path 'models' | Out-Null
    $julModels = @('vosk-model-small-tr-0.3', 'vosk-model-small-en-us-0.15')
    foreach ($julModel in $julModels) {
        if (Test-Path -LiteralPath "models\$julModel\am\final.mdl") { continue }
        $julArchive = Join-Path ([System.IO.Path]::GetTempPath()) ("jul-" + [guid]::NewGuid() + ".zip")
        try {
            Write-Host "Vosk modeli indiriliyor: $julModel"
            Invoke-WebRequest -Uri "https://alphacephei.com/vosk/models/$julModel.zip" -OutFile $julArchive
            Expand-Archive -LiteralPath $julArchive -DestinationPath 'models' -Force
        } finally {
            if (Test-Path -LiteralPath $julArchive) { Remove-Item -LiteralPath $julArchive }
        }
    }
}

Write-Host 'Gemini_API.json dosyasına anahtarını ekle, ardından Baslat.cmd dosyasını aç.'

