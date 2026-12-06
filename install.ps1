# ClipForge installer for Windows. Safe to run again: finished steps are skipped.
#   powershell -ExecutionPolicy Bypass -File install.ps1
$Root = $PSScriptRoot
$Voice = 'en_US-ryan-high'
$Voices = Join-Path $HOME '.clipforge\voices'
$HasWinget = [bool](Get-Command winget -ErrorAction SilentlyContinue)

function Write-Ok($m) { Write-Host "[ok]   $m" -ForegroundColor Green }
function Write-Skip($m) { Write-Host "[skip] $m" -ForegroundColor DarkGray }
function Write-Warn($m) { Write-Host "[warn] $m" -ForegroundColor Yellow }
function Update-SessionPath {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Test-Python {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) { return $false }
    & py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)" *> $null
    return $LASTEXITCODE -eq 0
}
function Find-Ffmpeg {
    if (Get-Command ffmpeg -ErrorAction SilentlyContinue) { return $true }
    # winget installs Gyan.FFmpeg here; its PATH link is sometimes missing
    $exe = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\ffmpeg.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $exe) { return $false }
    $bin = $exe.DirectoryName
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (($user -split ';') -notcontains $bin) {
        [Environment]::SetEnvironmentVariable('Path', ($user.TrimEnd(';') + ';' + $bin), 'User')
        Write-Host "       added $bin to your user PATH (open a new terminal for it to apply)"
    }
    $env:Path += ";$bin"
    return $true
}
function Install-Winget($id, $what) {
    if (-not $HasWinget) { Write-Warn "winget not found: install $what by hand ($id)"; return }
    Write-Host "       winget install -e --id $id"
    winget install -e --id $id --accept-source-agreements --accept-package-agreements
    Update-SessionPath
}

# 1. Python
if (Test-Python) { Write-Skip 'Python 3.9+ already installed' }
else {
    Install-Winget 'Python.Python.3.12' 'Python 3.9+ from https://www.python.org/downloads/'
    if (Test-Python) { Write-Ok 'Python installed' } else { Write-Warn 'Python still missing: https://www.python.org/downloads/ (tick "Add to PATH")' }
}

# 2. ffmpeg
if (Find-Ffmpeg) { Write-Skip 'ffmpeg already installed' }
else {
    Install-Winget 'Gyan.FFmpeg' 'ffmpeg from https://www.gyan.dev/ffmpeg/builds/ (full build)'
    if (Find-Ffmpeg) { Write-Ok 'ffmpeg installed' } else { Write-Warn 'ffmpeg still missing: https://www.gyan.dev/ffmpeg/builds/ (full build, add bin to PATH)' }
}

$py = Test-Python
if ($py) {
    # 3. Optional Python packages
    & py -3 -c "import piper, edge_tts, faster_whisper, cv2, numpy, opentimelineio" *> $null
    if ($LASTEXITCODE -eq 0) { Write-Skip 'Python packages already installed' }
    else {
        & py -3 -m pip install --user -r (Join-Path $Root 'requirements.txt')
        if ($LASTEXITCODE -eq 0) { Write-Ok 'Python packages installed' } else { Write-Warn 'some Python packages failed: narration/transcripts may be unavailable (core still works)' }
    }

    # 4. Piper voice
    if (Test-Path (Join-Path $Voices "$Voice.onnx")) { Write-Skip "voice $Voice already downloaded" }
    else {
        $mod = (& py -3 -c "import importlib.util as u; print('piper_tts' if u.find_spec('piper_tts') else 'piper')").Trim()
        & py -3 -m "$mod.download_voices" --download-dir $Voices $Voice
        if ($LASTEXITCODE -eq 0) { Write-Ok "voice $Voice downloaded" } else { Write-Warn "voice download failed: narration falls back to online voices" }
    }

    # 5. Config (an existing config.json is kept: --write-config would overwrite its detected folders)
    $setup = Join-Path $Root 'scripts\setup_check.py'
    if (Test-Path (Join-Path $Root 'config.json')) { Write-Skip 'config.json exists'; & py -3 $setup }
    else { & py -3 $setup --write-config; Write-Ok 'config.json written' }
}

# 6. Plugin
Write-Host "`nIn Claude Code, run:`n  /plugin marketplace add $Root`n  /plugin install clipforge@clipforge-local`n"
if (-not $py -or -not (Find-Ffmpeg)) { Write-Warn 'Python or ffmpeg is missing: fix the warnings above and run this again.'; exit 1 }
exit 0
