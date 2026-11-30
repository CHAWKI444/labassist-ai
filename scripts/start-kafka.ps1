# Download Apache Kafka (KRaft, no ZooKeeper) and start a local broker on 127.0.0.1:9092.
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1
# Stop:  powershell -ExecutionPolicy Bypass -File .\scripts\start-kafka.ps1 -Stop

param(
    [switch]$Stop,
    [switch]$Status
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Tools = Join-Path $Root "tools"
$KafkaHome = Join-Path $Tools "kafka"
$KafkaVersion = "3.7.1"
$KafkaScala = "2.13"
$ArchiveName = "kafka_${KafkaScala}-${KafkaVersion}.tgz"
$DownloadUrl = "https://archive.apache.org/dist/kafka/${KafkaVersion}/${ArchiveName}"
$LogDir = Join-Path $KafkaHome "logs-labassist"
$PidFile = Join-Path $Tools "kafka.pid"
$Bash = "C:\Program Files\Git\bin\bash.exe"

function Test-Port([int]$Port) {
    try {
        $c = New-Object System.Net.Sockets.TcpClient
        $a = $c.BeginConnect("127.0.0.1", $Port, $null, $null)
        $ok = $a.AsyncWaitHandle.WaitOne(400, $false) -and $c.Connected
        $c.Close()
        return [bool]$ok
    } catch { return $false }
}

function Resolve-JavaHome {
    $portable = Join-Path $Tools "jdk-17"
    if (Test-Path (Join-Path $portable "bin\java.exe")) { return $portable }
    if ($env:JAVA_HOME -and (Test-Path (Join-Path $env:JAVA_HOME "bin\java.exe"))) { return $env:JAVA_HOME }
    $sys = "C:\Program Files\Java\jdk-25"
    if (Test-Path (Join-Path $sys "bin\java.exe")) { return $sys }
    throw "Aucun JDK trouve. Lancez d'abord .\scripts\setup-bigdata.ps1"
}

if ($Status) {
    if (Test-Port 9092) { Write-Host "Kafka UP on 127.0.0.1:9092" -ForegroundColor Green }
    else { Write-Host "Kafka DOWN" -ForegroundColor Yellow }
    exit 0
}

if ($Stop) {
    if (Test-Path $PidFile) {
        $procId = Get-Content $PidFile | Select-Object -First 1
        if ($procId) {
            Stop-Process -Id ([int]$procId) -Force -ErrorAction SilentlyContinue
        }
        Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }
    Get-CimInstance Win32_Process -Filter "Name='java.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'kafka\.Kafka|kafka\.docker|kraft' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Host "Kafka arrete." -ForegroundColor Yellow
    exit 0
}

if (-not (Test-Path $Bash)) {
    throw "Git Bash introuvable ($Bash). Installez Git for Windows, requis pour demarrer Kafka sans Docker."
}

New-Item -ItemType Directory -Force -Path $Tools | Out-Null
$JavaHome = Resolve-JavaHome
$env:JAVA_HOME = $JavaHome
$env:Path = "$(Join-Path $JavaHome 'bin');$env:Path"
Write-Host "JAVA_HOME=$JavaHome"

if (-not (Test-Path (Join-Path $KafkaHome "bin\kafka-server-start.sh"))) {
    Write-Host "==> Telechargement Apache Kafka $KafkaVersion" -ForegroundColor Cyan
    $tgz = Join-Path $Tools $ArchiveName
    if (-not (Test-Path $tgz)) {
        Invoke-WebRequest -Uri $DownloadUrl -OutFile $tgz -UseBasicParsing
    }
    # Prefer tar (Windows 10+) then fall back to Git Bash.
    $extractParent = Join-Path $Tools "kafka-extract"
    if (Test-Path $extractParent) { Remove-Item $extractParent -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $extractParent | Out-Null
    if (Get-Command tar -ErrorAction SilentlyContinue) {
        & tar -xzf $tgz -C $extractParent
    } else {
        & $Bash -lc "tar -xzf `"$($tgz -replace '\\','/')`" -C `"$($extractParent -replace '\\','/')`""
    }
    $inner = Get-ChildItem $extractParent -Directory | Select-Object -First 1
    if (-not $inner) { throw "Archive Kafka invalide" }
    if (Test-Path $KafkaHome) { Remove-Item $KafkaHome -Recurse -Force }
    Move-Item $inner.FullName $KafkaHome
    Remove-Item $extractParent -Recurse -Force -ErrorAction SilentlyContinue
}

# Prepare a LabAssist-specific KRaft config (plain listeners, no docker hostname).
$ConfigDir = Join-Path $KafkaHome "config\kraft"
$ServerProps = Join-Path $ConfigDir "labassist-server.properties"
if (-not (Test-Path $ConfigDir)) { throw "Dossier config kraft manquant dans Kafka" }

$metaDir = (Join-Path $LogDir "kraft-combined-logs") -replace '\\', '/'
@"
process.roles=broker,controller
node.id=1
controller.quorum.voters=1@127.0.0.1:9093
listeners=PLAINTEXT://127.0.0.1:9092,CONTROLLER://127.0.0.1:9093
inter.broker.listener.name=PLAINTEXT
advertised.listeners=PLAINTEXT://127.0.0.1:9092
controller.listener.names=CONTROLLER
listener.security.protocol.map=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT,SSL:SSL,SASL_PLAINTEXT:SASL_PLAINTEXT,SASL_SSL:SASL_SSL
log.dirs=$metaDir
num.network.threads=2
num.io.threads=4
socket.send.buffer.bytes=102400
socket.receive.buffer.bytes=102400
socket.request.max.bytes=104857600
num.partitions=1
num.recovery.threads.per.data.dir=1
offsets.topic.replication.factor=1
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
log.retention.hours=24
log.segment.bytes=1073741824
log.retention.check.interval.ms=300000
group.initial.rebalance.delay.ms=0
"@ | Set-Content -Path $ServerProps -Encoding ascii

if (-not (Test-Path $metaDir)) {
    Write-Host "==> Format du stockage KRaft" -ForegroundColor Cyan
    $uuid = & $Bash -lc "export JAVA_HOME=`"$($JavaHome -replace '\\','/')`"; export PATH=`"`$JAVA_HOME/bin:`$PATH`"; cd `"$($KafkaHome -replace '\\','/')`"; ./bin/kafka-storage.sh random-uuid"
    $uuid = "$uuid".Trim()
    if (-not $uuid) { throw "Impossible de generer un cluster id Kafka" }
    & $Bash -lc "export JAVA_HOME=`"$($JavaHome -replace '\\','/')`"; export PATH=`"`$JAVA_HOME/bin:`$PATH`"; cd `"$($KafkaHome -replace '\\','/')`"; ./bin/kafka-storage.sh format -t $uuid -c config/kraft/labassist-server.properties"
}

if (Test-Port 9092) {
    Write-Host "Kafka est deja en ecoute sur 127.0.0.1:9092" -ForegroundColor Green
    exit 0
}

Write-Host "==> Demarrage du broker Kafka (fenetre separee)" -ForegroundColor Cyan
# Keep Kafka modest on 16 GB machines so Spark can still start.
$startCmd = @"
`$env:JAVA_HOME = '$JavaHome'
`$env:Path = "`$env:JAVA_HOME\bin;" + `$env:Path
`$env:KAFKA_HEAP_OPTS = '-Xmx512M -Xms256M'
& '$Bash' -lc "export JAVA_HOME='$($JavaHome -replace '\\','/')'; export PATH=`$JAVA_HOME/bin:`$PATH; export KAFKA_HEAP_OPTS='-Xmx512M -Xms256M'; cd '$($KafkaHome -replace '\\','/')'; ./bin/kafka-server-start.sh config/kraft/labassist-server.properties"
"@
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($startCmd))
$proc = Start-Process -FilePath "powershell.exe" -ArgumentList "-NoExit", "-EncodedCommand", $encoded -PassThru -WindowStyle Normal
$proc.Id | Set-Content $PidFile

Write-Host "Attente du port 9092..."
for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep -Seconds 2
    if (Test-Port 9092) {
        Write-Host "Kafka UP sur 127.0.0.1:9092" -ForegroundColor Green
        # Create topic if missing
        & $Bash -lc "export JAVA_HOME=`"$($JavaHome -replace '\\','/')`"; export PATH=`"`$JAVA_HOME/bin:`$PATH`"; cd `"$($KafkaHome -replace '\\','/')`"; ./bin/kafka-topics.sh --bootstrap-server 127.0.0.1:9092 --create --if-not-exists --topic labassist.lab.events --partitions 1 --replication-factor 1"
        Write-Host "Topic labassist.lab.events pret."
        Write-Host "Producer demo: cd backend; .\.venv\Scripts\Activate.ps1; python -m app.services.bigdata.demo_producer --rate 20 --seconds 60"
        exit 0
    }
}

throw "Kafka n'a pas ouvert le port 9092 a temps. Verifiez la fenetre Kafka pour les erreurs (souvent un JDK incompatible)."
