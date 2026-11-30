# Install Big Data dependencies (PySpark, pyarrow, kafka-python) and a portable JDK 17.
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\setup-bigdata.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Write-Step($msg) { Write-Host ""; Write-Host "==> $msg" -ForegroundColor Cyan }

Write-Host "LabAssist AI - setup Big Data" -ForegroundColor Green

$venvPip = Join-Path $Root "backend\.venv\Scripts\pip.exe"
$venvPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPip)) {
    throw "backend\.venv introuvable. Creez le venv et installez requirements-dev.txt d'abord."
}

Write-Step "Installation des paquets Python Big Data"
& $venvPip install -r (Join-Path $Root "backend\requirements-bigdata.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install requirements-bigdata.txt a echoue" }

$tools = Join-Path $Root "tools"
$jdkDir = Join-Path $tools "jdk-17"
New-Item -ItemType Directory -Force -Path $tools | Out-Null

if (-not (Test-Path (Join-Path $jdkDir "bin\java.exe"))) {
    Write-Step "Telechargement JDK 17 portable (sans droits admin)"
    $zip = Join-Path $tools "jdk17.zip"
    $urls = @(
        "https://aka.ms/download-jdk/microsoft-jdk-17.0.13-windows-x64.zip",
        "https://api.adoptium.net/v3/binary/latest/17/ga/windows/x64/jdk/hotspot/normal/eclipse?project=jdk"
    )
    $ok = $false
    foreach ($url in $urls) {
        try {
            Write-Host "URL: $url"
            Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
            $ok = $true
            break
        } catch {
            Write-Host "Echec telechargement: $($_.Exception.Message)" -ForegroundColor Yellow
        }
    }
    if (-not $ok) { throw "Impossible de telecharger JDK 17. Installez un JDK 17 manuellement et definissez JAVA_HOME." }

    $extract = Join-Path $tools "jdk-extract"
    if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $extract | Out-Null
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    $inner = Get-ChildItem $extract -Directory | Select-Object -First 1
    if (-not $inner) { throw "Archive JDK invalide" }
    if (Test-Path $jdkDir) { Remove-Item $jdkDir -Recurse -Force }
    Move-Item $inner.FullName $jdkDir
    Remove-Item $zip -Force -ErrorAction SilentlyContinue
    Remove-Item $extract -Recurse -Force -ErrorAction SilentlyContinue
}

$env:JAVA_HOME = $jdkDir
$env:Path = "$(Join-Path $jdkDir 'bin');$env:Path"
Write-Step "Verification Java"
& (Join-Path $jdkDir "bin\java.exe") -version

Write-Step "Verification imports Python"
& $venvPython -c "import pyspark, pyarrow, kafka; print('pyspark', pyspark.__version__); print('pyarrow', pyarrow.__version__); print('kafka-python OK')"

Write-Host ""
Write-Host "Setup Big Data termine." -ForegroundColor Green
Write-Host "1) Demarrez Kafka : powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1"
Write-Host "2) Relancez le backend (JAVA_HOME sera detecte automatiquement via tools\jdk-17)."
Write-Host "3) Verifiez : GET http://127.0.0.1:8000/api/bigdata/status"
