$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Source = Join-Path $ProjectRoot "dist\POSTLY"
$ProgramsRoot = Join-Path $env:LOCALAPPDATA "Programs"
$InstallPath = Join-Path $ProgramsRoot "POSTLY"
$Exe = Join-Path $InstallPath "POSTLY.exe"

if (-not (Test-Path -LiteralPath (Join-Path $Source "POSTLY.exe") -PathType Leaf)) {
    throw "POSTLY.exe was not found. Build it first with .\tools\build_windows.ps1."
}
New-Item -ItemType Directory -Path $ProgramsRoot -Force | Out-Null
New-Item -ItemType Directory -Path $InstallPath -Force | Out-Null
Copy-Item -Path (Join-Path $Source "*") -Destination $InstallPath -Recurse -Force
if (-not (Test-Path -LiteralPath $Exe -PathType Leaf)) { throw "POSTLY.exe did not install correctly." }

$Shell = New-Object -ComObject WScript.Shell
$DesktopShortcut = $Shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "POSTLY.lnk"))
$DesktopShortcut.TargetPath = $Exe
$DesktopShortcut.WorkingDirectory = $InstallPath
$DesktopShortcut.IconLocation = "$Exe,0"
$DesktopShortcut.Save()

$StartMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "POSTLY"
New-Item -ItemType Directory -Path $StartMenu -Force | Out-Null
$StartShortcut = $Shell.CreateShortcut((Join-Path $StartMenu "POSTLY.lnk"))
$StartShortcut.TargetPath = $Exe
$StartShortcut.WorkingDirectory = $InstallPath
$StartShortcut.IconLocation = "$Exe,0"
$StartShortcut.Save()

Write-Host "POSTLY installed for this Windows user. Open it from the desktop or Start menu."
Write-Host "To uninstall, run: .\tools\uninstall.ps1"
