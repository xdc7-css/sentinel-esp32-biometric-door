# ==============================================================================
# SENTINEL - ESP32 MULTIMODAL SMART DOOR SYSTEM
# Unified Launcher Entrypoint (Invoked via: RUN ESP32)
# ==============================================================================
param(
    [Parameter(Position = 0)]
    [string]$Target = "ESP32",
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$ExtraArgs
)

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
if (-not $ScriptDir) { $ScriptDir = (Get-Item .).FullName }
Set-Location $ScriptDir
$env:PYTHONPATH = $ScriptDir

if ($Target.ToUpper() -ne "ESP32") {
    Write-Host "[ERROR] Invalid launch target '$Target'. Use: RUN ESP32" -ForegroundColor Red
    exit 1
}

$NoBrowser = $false
$RestartServer = $false
if ($ExtraArgs) {
    foreach ($arg in $ExtraArgs) {
        if ($arg -eq "--no-browser" -or $arg -eq "-NoBrowser") { $NoBrowser = $true }
        if ($arg -eq "--restart" -or $arg -eq "-Restart") { $RestartServer = $true }
    }
}

Write-Host "==================================================================" -ForegroundColor DarkYellow
Write-Host " SENTINEL - ESP32 MULTIMODAL BIOMETRIC DOOR SYSTEM" -ForegroundColor Yellow
Write-Host " Command: RUN ESP32 | Host: http://localhost:8000/" -ForegroundColor Cyan
Write-Host "==================================================================" -ForegroundColor DarkYellow

# 1. Detect Working Python 3.12 / 3.11 Executable
$PythonExe = $null
$candidates = @("py -3.12", "py -3.11", "python", "py -3", "python3")
foreach ($cand in $candidates) {
    try {
        $cmd = $cand + ' -c "import sys; print(sys.executable)"'
        $exe = Invoke-Expression $cmd 2>$null
        if ($exe) {
            $trimmed = $exe.Trim()
            if (Test-Path $trimmed) {
                $PythonExe = $trimmed
                break
            }
        }
    } catch {}
}

if (-not $PythonExe) {
    Write-Host "[ERROR] No working Python installation found in PATH." -ForegroundColor Red
    exit 1
}

$pyVer = & $PythonExe -c "import sys; print(sys.version.split()[0])"
Write-Host "[OK] Python $pyVer ($PythonExe)" -ForegroundColor Green

# 2. Verify Core + Biometric Dependencies
$DepsOk = $false
try {
    $checkOut = & $PythonExe -c "import importlib.util; mods=['fastapi','uvicorn','websockets','sounddevice','vosk','cv2','mediapipe','onnxruntime','cryptography','serial']; print(1 if all(importlib.util.find_spec(m) is not None for m in mods) else 0)" 2>$null
    if ($checkOut -eq 1 -or $checkOut -eq "1") {
        $DepsOk = $true
    }
} catch {}

if (-not $DepsOk) {
    Write-Host "[*] Installing missing dependencies from requirements.txt..." -ForegroundColor Cyan
    $OfflineDir = Join-Path $ScriptDir "offline_packages"
    $reqFile = Join-Path $ScriptDir "requirements.txt"
    $hasOffline = (Test-Path $OfflineDir) -and ((Get-ChildItem $OfflineDir -Filter "*.whl" -ErrorAction SilentlyContinue | Measure-Object).Count -gt 0)

    if ($hasOffline) {
        & $PythonExe -m pip install --no-index --find-links=$OfflineDir -r $reqFile
    } else {
        & $PythonExe -m pip install -r $reqFile
    }
} else {
    Write-Host "[OK] Core & multimodal biometric packages verified." -ForegroundColor Green
}

# 3. Verify AI Models (Vosk ASR + Face YuNet/SFace/MediaPipe)
$VoskModel = Join-Path $ScriptDir "models\vosk\vosk-model-small-en-us-0.15"
if (-not (Test-Path $VoskModel)) {
    Write-Host "[*] Downloading Vosk English small model..." -ForegroundColor Cyan
    $ZipPath = Join-Path $ScriptDir "models\vosk\vosk-model.zip"
    $voskDir = Join-Path $ScriptDir "models\vosk"
    New-Item -ItemType Directory -Path $voskDir -Force | Out-Null
    Invoke-WebRequest -Uri "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip" -OutFile $ZipPath
    Expand-Archive -Path $ZipPath -DestinationPath $voskDir -Force
    Remove-Item $ZipPath -Force
}

$faceOk = (Test-Path (Join-Path $ScriptDir "models\face\face_detection_yunet_2023mar.onnx")) -and
          (Test-Path (Join-Path $ScriptDir "models\face\face_recognition_sface_2021dec.onnx")) -and
          (Test-Path (Join-Path $ScriptDir "models\face\face_landmarker.task"))
if ($faceOk) {
    Write-Host "[OK] Speech (Vosk) & Vision (YuNet/SFace/MediaPipe) models verified." -ForegroundColor Green
} else {
    Write-Host "[WARN] One or more face model files in models\face\ are missing." -ForegroundColor Yellow
}

# 4. Ensure built Frontend bundle exists
$distIndex = Join-Path $ScriptDir "frontend\dist\index.html"
if (-not (Test-Path $distIndex)) {
    Write-Host "[*] Building frontend production bundle..." -ForegroundColor Cyan
    Push-Location (Join-Path $ScriptDir "frontend")
    npm run build
    Pop-Location
}

# 5. Check Serial ESP32 Port Status
$espStatus = & $PythonExe -c "from src.hardware.serial_manager import SerialManager; p = SerialManager.find_arduino_port(); print(p if p else 'SIMULATED')" 2>$null
if ($espStatus -and $espStatus.Trim() -ne "SIMULATED") {
    Write-Host "[OK] ESP32 Controller detected on port: $($espStatus.Trim())" -ForegroundColor Green
} else {
    Write-Host "[INFO] ESP32 USB not detected -> Running with Mock/Simulated Fallback" -ForegroundColor Yellow
}

# 6. Check if Port 8000 is already active
$isPortOpen = $false
try {
    $tcp = New-Object System.Net.Sockets.TcpClient("127.0.0.1", 8000)
    $tcp.Close()
    $isPortOpen = $true
} catch {}

if ($isPortOpen -and -not $RestartServer) {
    Write-Host "==================================================================" -ForegroundColor Green
    Write-Host " SENTINEL ESP32 Server is ALREADY RUNNING on http://localhost:8000" -ForegroundColor Green
    Write-Host "==================================================================" -ForegroundColor Green
    if (-not $NoBrowser) {
        Start-Process "http://localhost:8000/"
    }
    exit 0
}

if ($isPortOpen -and $RestartServer) {
    Write-Host "[*] Stopping existing process on port 8000..." -ForegroundColor Yellow
    Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 1
}

# 7. Launch Web Platform & Hardware Service
Write-Host "==================================================================" -ForegroundColor Green
Write-Host " Starting SENTINEL ESP32 Server -> http://localhost:8000" -ForegroundColor Green
Write-Host "==================================================================" -ForegroundColor Green

$runScript = Join-Path $ScriptDir "run_web.py"
$pyArgs = @($runScript, "--host", "0.0.0.0", "--port", "8000")
if ($NoBrowser) {
    $pyArgs += "--no-browser"
}
& $PythonExe @pyArgs
