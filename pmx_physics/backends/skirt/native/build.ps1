param(
    [Parameter(Mandatory=$true)][string]$Saba,
    [Parameter(Mandatory=$true)][string]$Bullet,
    [string]$Prebuilt = '',
    [string]$BuildDirectory = (Join-Path $env:TEMP 'skirt-preview-native-build')
)
$ErrorActionPreference = 'Stop'
$command = Get-Command cmake -ErrorAction SilentlyContinue
if ($command) { $cmake = $command.Source }
else {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $cmake = & $vswhere -latest -products '*' -find 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe' | Select-Object -First 1
    if (-not $cmake) { throw '请安装 CMake 与 Visual Studio C++ x64 工具。' }
}
$argsConfigure = @('-S',$PSScriptRoot,'-B',$BuildDirectory,'-A','x64',"-DSABA=$Saba","-DBULLET=$Bullet","-DPREBUILT=$Prebuilt")
& $cmake @argsConfigure
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $cmake --build $BuildDirectory --config Release --parallel 4
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$package = Join-Path $PSScriptRoot '..\..\..\..\dist'
New-Item -ItemType Directory -Force $package | Out-Null
Copy-Item -LiteralPath (Join-Path $BuildDirectory 'Release\skirt-preview.exe') -Destination (Join-Path $package 'skirt-preview.exe') -Force
