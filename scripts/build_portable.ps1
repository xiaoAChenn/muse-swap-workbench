param(
    [string]$PythonVersion = "3.12.8",
    [switch]$IncludeFFmpeg,
    [string]$FFmpegBinDir = ""
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$buildRoot = Join-Path $root "build\portable"
$stageDir = Join-Path $buildRoot "muse-swap-workbench"
$releaseDir = Join-Path $root "release"
$zipOut = Join-Path $releaseDir "muse-swap-workbench-win64-portable.zip"
$cacheDir = Join-Path $buildRoot "_cache"

New-Item -ItemType Directory -Force -Path $cacheDir, $releaseDir | Out-Null
if (Test-Path $stageDir) { Remove-Item -Recurse -Force $stageDir }
New-Item -ItemType Directory -Force -Path $stageDir, "$stageDir\runtime\python" | Out-Null

# 1. Build frontend dist if needed
Write-Host "[1/5] Building frontend dist..." -ForegroundColor Cyan
Push-Location (Join-Path $root "frontend")
if (-not (Test-Path "node_modules")) {
    pnpm install --frozen-lockfile
}
pnpm build
Pop-Location

# 2. Download & unpack Python Embeddable
$pyZipName = "python-$PythonVersion-embed-amd64.zip"
$pyZipPath = Join-Path $cacheDir $pyZipName
if (-not (Test-Path $pyZipPath)) {
    Write-Host "[2/5] Downloading $pyZipName..." -ForegroundColor Cyan
    $pyUrl = "https://www.python.org/ftp/python/$PythonVersion/$pyZipName"
    Invoke-WebRequest -Uri $pyUrl -OutFile $pyZipPath -UseBasicParsing
} else {
    Write-Host "[2/5] Using cached $pyZipName" -ForegroundColor Cyan
}
Expand-Archive -Path $pyZipPath -DestinationPath "$stageDir\runtime\python" -Force

# Enable site-packages in python312._pth
$pthFile = Get-ChildItem "$stageDir\runtime\python" -Filter "python*._pth" | Select-Object -First 1
if ($pthFile) {
    $lines = Get-Content $pthFile.FullName | ForEach-Object {
        if ($_ -match '^#\s*import site') { 'import site' } else { $_ }
    }
    Set-Content -Path $pthFile.FullName -Value $lines -Encoding ASCII
}

# 3. Bootstrap pip & install requirements into embedded runtime
$getPip = Join-Path $cacheDir "get-pip.py"
if (-not (Test-Path $getPip)) {
    Write-Host "[3/5] Downloading get-pip.py..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri "https://bootstrap.pypa.io/get-pip.py" -OutFile $getPip -UseBasicParsing
}
$embPy = Join-Path $stageDir "runtime\python\python.exe"
Write-Host "[3/5] Installing Python dependencies into portable runtime..." -ForegroundColor Cyan
& $embPy $getPip --no-warn-script-location
& $embPy -m pip install --no-warn-script-location --no-cache-dir -r (Join-Path $root "backend\requirements.txt")

# 4. Copy application files (strictly excluding data/, .git/, node_modules/)
Write-Host "[4/5] Assembling portable package..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path "$stageDir\backend", "$stageDir\frontend\dist" | Out-Null
robocopy (Join-Path $root "backend\app") "$stageDir\backend\app" /E /XD __pycache__ /XF *.pyc | Out-Null
Copy-Item (Join-Path $root "backend\run_server.py") "$stageDir\backend\run_server.py" -Force
Copy-Item (Join-Path $root "backend\requirements.txt") "$stageDir\backend\requirements.txt" -Force
robocopy (Join-Path $root "frontend\dist") "$stageDir\frontend\dist" /E | Out-Null
Copy-Item (Join-Path $root "start.bat") "$stageDir\start.bat" -Force
Copy-Item (Join-Path $root "README.md") "$stageDir\README.md" -Force
Copy-Item (Join-Path $root "README.en.md") "$stageDir\README.en.md" -Force
Copy-Item (Join-Path $root "LICENSE") "$stageDir\LICENSE" -Force
Copy-Item (Join-Path $root ".env.example") "$stageDir\.env.example" -Force

if ($IncludeFFmpeg) {
    $ffDir = $FFmpegBinDir
    if (-not $ffDir) {
        $ffCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
        if ($ffCmd) { $ffDir = Split-Path -Parent $ffCmd.Source }
    }
    if (-not $ffDir -or -not (Test-Path (Join-Path $ffDir "ffmpeg.exe"))) {
        throw "FFmpeg not found. Pass -FFmpegBinDir <path> containing ffmpeg.exe and ffprobe.exe."
    }
    New-Item -ItemType Directory -Force -Path "$stageDir\runtime\ffmpeg" | Out-Null
    Copy-Item (Join-Path $ffDir "ffmpeg.exe") "$stageDir\runtime\ffmpeg\ffmpeg.exe" -Force
    if (Test-Path (Join-Path $ffDir "ffprobe.exe")) {
        Copy-Item (Join-Path $ffDir "ffprobe.exe") "$stageDir\runtime\ffmpeg\ffprobe.exe" -Force
    }
    Write-Host "   Bundled ffmpeg from $ffDir" -ForegroundColor DarkCyan
}

# 5. Zip portable folder
Write-Host "[5/5] Creating $zipOut..." -ForegroundColor Cyan
if (Test-Path $zipOut) { Remove-Item -Force $zipOut }
Compress-Archive -Path $stageDir -DestinationPath $zipOut -CompressionLevel Optimal
$sizeMb = [Math]::Round((Get-Item $zipOut).Length / 1MB, 2)
Write-Host "Portable package ready: $zipOut ($sizeMb MB)" -ForegroundColor Green
