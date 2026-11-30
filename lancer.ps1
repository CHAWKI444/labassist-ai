# Lance LabAssist AI : verifie les prerequis, installe ce qui manque,
# applique les migrations, puis ouvre le backend (port 8000) et le frontend (port 5173).
# Usage : double-clic sur lancer.bat, ou :  powershell -ExecutionPolicy Bypass -File .\lancer.ps1
# Premiere installation des comptes de demo :  .\lancer.ps1 -PremiereFois

param(
    [switch]$PremiereFois
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Warn([string]$Message) {
    Write-Host "AVERTISSEMENT: $Message" -ForegroundColor Yellow
}

function Fail([string]$Message) {
    Write-Host ""
    Write-Host "ERREUR: $Message" -ForegroundColor Red
    exit 1
}

function Test-PortOpen([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        $ok = $async.AsyncWaitHandle.WaitOne(400, $false) -and $client.Connected
        return [bool]$ok
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Resolve-Python {
    $probe = "import sys; print(sys.executable) if sys.version_info >= (3, 11) else sys.exit(1)"
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $exe = & py -3.11 -c $probe 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
        $exe = & py -3 -c $probe 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return "$($exe | Select-Object -Last 1)".Trim() }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $exe = & python -c $probe 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) { return "$($exe | Select-Object -Last 1)".Trim() }
    }
    return $null
}

Write-Host "LabAssist AI - lancement" -ForegroundColor Green
Write-Host "Dossier : $Root"

Write-Step "Verification des outils"
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Fail "Node.js est introuvable. Installez Node.js 20 ou plus, puis rouvrez le terminal."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
    Fail "npm est introuvable. Reinstallez Node.js 20 ou plus."
}
$nodeVersion = (& node --version).Trim()
Write-Host "Node.js $nodeVersion"

$systemPython = Resolve-Python
if (-not $systemPython) {
    Fail "Python 3.11 ou plus est introuvable. Installez-le, puis verifiez avec : py -3.11 --version"
}
Write-Host "Python : $systemPython"

$envFile = Join-Path $Root ".env"
if (-not (Test-Path $envFile)) {
    Fail "Le fichier .env est absent. Copiez .env.example vers .env, puis renseignez SECRET_KEY, DATABASE_URL, ADMIN_EMAIL, ADMIN_PASSWORD et DEMO_USER_PASSWORD. Voir docs\RAPPORT_PLATEFORME.md."
}

Write-Step "Ollama et PostgreSQL"
if (Test-PortOpen 11434) {
    Write-Host "Ollama repond sur le port 11434."
} else {
    Write-Warn "Ollama ne repond pas sur http://127.0.0.1:11434. Le site demarrera, mais le chat et l'indexation des documents echoueront tant que vous n'aurez pas lance Ollama (ollama serve) et telecharge mistral et bge-m3."
}
if (Test-PortOpen 5432) {
    Write-Host "Un service ecoute sur le port PostgreSQL 5432."
} else {
    Write-Warn "Rien n'ecoute sur le port 5432. Demarrez PostgreSQL avant d'utiliser l'application. La commande alembic qui suit echouera si la base est arretee."
}

$backend = Join-Path $Root "backend"
$frontend = Join-Path $Root "frontend"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"
$requirements = Join-Path $backend "requirements-dev.txt"

Write-Step "Environnement Python du backend"
if (-not (Test-Path $venvPython)) {
    Write-Host "Creation de backend\.venv ..."
    & $systemPython -m venv (Join-Path $backend ".venv")
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $venvPython)) {
        Fail "Impossible de creer l'environnement virtuel."
    }
    & $venvPython -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { Fail "La mise a jour de pip a echoue." }
    & $venvPython -m pip install -r $requirements
    if ($LASTEXITCODE -ne 0) { Fail "L'installation des dependances Python a echoue (backend\requirements-dev.txt)." }
} else {
    Write-Host "Environnement virtuel deja present."
    & $venvPython -c "import uvicorn, fastapi, alembic" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Dependances incompletes : installation de requirements-dev.txt ..."
        & $venvPython -m pip install -r $requirements
        if ($LASTEXITCODE -ne 0) { Fail "L'installation des dependances Python a echoue." }
    }
}

Write-Step "Dependances du frontend"
if (-not (Test-Path (Join-Path $frontend "node_modules\vite"))) {
    Write-Host "npm install (peut prendre quelques minutes) ..."
    Push-Location $frontend
    try {
        & npm install
        if ($LASTEXITCODE -ne 0) { Fail "npm install a echoue." }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "node_modules deja present."
}

Write-Step "Migrations de la base (alembic upgrade head)"
Push-Location $backend
try {
    & $venvPython -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) {
        Fail "alembic upgrade head a echoue. Verifiez que PostgreSQL tourne et que DATABASE_URL dans .env est correcte."
    }
} finally {
    Pop-Location
}

if ($PremiereFois) {
    Write-Step "Creation des comptes et donnees de demonstration"
    Push-Location $backend
    try {
        & $venvPython -m app.scripts.seed --demo
        if ($LASTEXITCODE -ne 0) {
            Fail "Le script seed --demo a echoue. Verifiez ADMIN_EMAIL, ADMIN_PASSWORD et DEMO_USER_PASSWORD dans .env."
        }
        if (Test-PortOpen 11434) {
            Write-Host "Indexation des documents exemples (necessite le modele bge-m3) ..."
            & $venvPython -m app.scripts.seed --sample-docs
            if ($LASTEXITCODE -ne 0) {
                Write-Warn "L'indexation des documents exemples a echoue. Lancez plus tard : ollama pull bge-m3, puis python -m app.scripts.seed --sample-docs"
            }
        } else {
            Write-Warn "Documents exemples non indexes : Ollama n'est pas demarre. Relancez plus tard python -m app.scripts.seed --sample-docs depuis backend\."
        }
    } finally {
        Pop-Location
    }
}

# Portable JDK 17 for Spark (installed by scripts/setup-bigdata.ps1)
$portableJdk = Join-Path $Root "tools\jdk-17"
if (Test-Path (Join-Path $portableJdk "bin\java.exe")) {
    $env:JAVA_HOME = $portableJdk
    $env:Path = "$portableJdk\bin;$env:Path"
    Write-Host "JAVA_HOME -> $portableJdk (Spark)"
}

# Hadoop winutils + low native-thread pressure (16 GB Windows)
$hadoopHome = Join-Path $Root "tools\hadoop"
if (Test-Path (Join-Path $hadoopHome "bin\winutils.exe")) {
    $env:HADOOP_HOME = $hadoopHome
    $env:Path = "$(Join-Path $hadoopHome 'bin');$env:Path"
    Write-Host "HADOOP_HOME -> $hadoopHome"
}
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
$env:NUMEXPR_NUM_THREADS = "1"

Write-Step "Demarrage des serveurs"
if (Test-PortOpen 8000) {
    Write-Warn "Le port 8000 est deja utilise. Le backend n'est pas relance."
} else {
    Start-Process -FilePath "cmd.exe" -WorkingDirectory $backend -ArgumentList @(
        "/k",
        "title LabAssist - Backend && .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
    )
    Write-Host "Backend : http://127.0.0.1:8000   (docs : http://127.0.0.1:8000/docs)"
}

if (Test-PortOpen 5173) {
    Write-Warn "Le port 5173 est deja utilise. Le frontend n'est pas relance."
} else {
    Start-Process -FilePath "cmd.exe" -WorkingDirectory $frontend -ArgumentList @(
        "/k",
        "title LabAssist - Frontend && npm run dev"
    )
    Write-Host "Frontend : http://localhost:5173"
}

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"

Write-Host ""
Write-Host "LabAssist AI est en cours de demarrage." -ForegroundColor Green
Write-Host "Laissez les deux fenetres ouvertes (Backend et Frontend)."
Write-Host "Pour arreter : fermez ces fenetres, ou appuyez sur Ctrl+C dans chacune."
Write-Host "Sante de l'API : http://127.0.0.1:8000/api/health"
if (-not $PremiereFois) {
    Write-Host "Premiere fois (comptes de demo) : .\lancer.ps1 -PremiereFois"
}
exit 0
