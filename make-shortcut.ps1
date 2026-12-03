# Builds the TARS HUD and puts a "TARS" shortcut on your desktop.
# Run with:  powershell -ExecutionPolicy Bypass -File C:\tars\make-shortcut.ps1
$ErrorActionPreference = "Stop"

$root       = Split-Path -Parent $MyInvocation.MyCommand.Path
$desktopDir = Join-Path $root "desktop"
$electron   = Join-Path $desktopDir "node_modules\electron\dist\electron.exe"
$icon       = Join-Path $desktopDir "tars.ico"

if (-not (Test-Path $electron)) { throw "Electron not found at $electron. Install the desktop app first." }

Write-Host "[TARS] Building the HUD..." -ForegroundColor Cyan
Push-Location $desktopDir
try { & (Join-Path $desktopDir "node_modules\.bin\vite.cmd") build; if ($LASTEXITCODE -ne 0) { throw "HUD build failed" } }
finally { Pop-Location }

Write-Host "[TARS] Creating desktop shortcut..." -ForegroundColor Cyan
$desk  = [Environment]::GetFolderPath("Desktop")      # works with OneDrive-redirected desktops
$shell = New-Object -ComObject WScript.Shell
$lnk   = $shell.CreateShortcut((Join-Path $desk "TARS.lnk"))
$lnk.TargetPath       = $electron
$lnk.Arguments        = "`"$desktopDir`""
$lnk.WorkingDirectory = $desktopDir
$lnk.IconLocation     = "$icon,0"
$lnk.Description      = "TARS desktop companion"
$lnk.Save()

Write-Host "[TARS] Done. Double-click TARS on your desktop." -ForegroundColor Green
