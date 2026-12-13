param(
    [string]$WixDir = "$env:LOCALAPPDATA\tauri\WixTools-3.14.1",
    [string]$Nsis = "$env:LOCALAPPDATA\tauri\NSIS-3.13\makensis.exe"
)
$ErrorActionPreference = "Stop"
Set-Location "$PSScriptRoot\.."
$version = (Select-String '^VERSION = "(\d+\.\d+\.\d+)"' screen_overlay.py).Matches[0].Groups[1].Value
if (!$version -or !(Test-Path dist\EaseView.exe)) { throw "Check VERSION and build EaseView.exe first" }
if ($env:GITHUB_REF_TYPE -eq "tag" -and $env:GITHUB_REF_NAME -ne "v$version") { throw "Version mismatch" }
$base = "dist\EaseView_$($version)_x64"
& "$WixDir\candle.exe" -nologo -arch x64 "-dVersion=$version" -out build\EaseView.wixobj installer\EaseView.wxs
if ($LASTEXITCODE) { throw "WiX compilation failed" }
& "$WixDir\light.exe" -nologo -out "$($base)_en-US.msi" -pdbout build\EaseView.wixpdb build\EaseView.wixobj
if ($LASTEXITCODE) { throw "WiX link failed" }
& $Nsis /V2 "/DVERSION=$version" installer\setup.nsi
if ($LASTEXITCODE) { throw "Setup build failed" }
Get-FileHash dist\EaseView.exe,"$($base)_en-US.msi","$base-setup.exe" |
    ForEach-Object { "$($_.Hash)  $(Split-Path $_.Path -Leaf)" } |
    Set-Content dist\SHA256SUMS.txt -Encoding ascii
