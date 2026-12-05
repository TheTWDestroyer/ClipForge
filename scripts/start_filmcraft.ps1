# Start FilmCraft with its control port so ClipForge's MCP bridge (.mcp.json) can drive it.
# First run creates FILMCRAFT_CONTROL_TOKEN in your user environment: restart Claude Code once afterwards
# so the MCP server sees it. Port 9886 per FilmCraft docs (9876 is the Blender MCP add-on's default).
param([int]$Port = 9886)

$candidates = @(
  "$env:LOCALAPPDATA\Programs\ArtCraft\FilmCraft\filmcraft.exe",
  "$env:ProgramFiles\ArtCraft\FilmCraft\filmcraft.exe",
  "${env:ProgramFiles(x86)}\ArtCraft\FilmCraft\filmcraft.exe"
)
$exe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $exe) {
  Write-Host "FilmCraft not found. Install the MSI from https://github.com/storytold/filmcraft/releases"
  exit 1
}

$token = [Environment]::GetEnvironmentVariable("FILMCRAFT_CONTROL_TOKEN", "User")
if (-not $token) {
  $bytes = New-Object byte[] 32
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $token = -join ($bytes | ForEach-Object { $_.ToString("x2") })
  [Environment]::SetEnvironmentVariable("FILMCRAFT_CONTROL_TOKEN", $token, "User")
  Write-Host "Created FILMCRAFT_CONTROL_TOKEN (user env). Restart Claude Code once so the MCP bridge picks it up."
}
$env:FILMCRAFT_CONTROL_TOKEN = $token
Start-Process -FilePath $exe -ArgumentList "--control", "$Port"
Write-Host "FilmCraft started with control port $Port"
