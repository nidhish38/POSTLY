$ErrorActionPreference = "Stop"
$ProgramsRoot = [System.IO.Path]::GetFullPath((Join-Path $env:LOCALAPPDATA "Programs"))
$InstallPath = [System.IO.Path]::GetFullPath((Join-Path $ProgramsRoot "POSTLY"))
$ExpectedPath = Join-Path $ProgramsRoot "POSTLY"
if ($InstallPath -ne [System.IO.Path]::GetFullPath($ExpectedPath) -or $InstallPath -eq $ProgramsRoot) {
    throw "Refusing to remove an unexpected installation path: $InstallPath"
}

$DesktopShortcut = Join-Path ([Environment]::GetFolderPath("Desktop")) "POSTLY.lnk"
$StartMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "POSTLY"
Remove-Item -LiteralPath $DesktopShortcut -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $StartMenu -Recurse -Force -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath $InstallPath) {
    Remove-Item -LiteralPath $InstallPath -Recurse -Force
}
Write-Host "POSTLY application files and shortcuts removed. Local database and credentials were kept."
