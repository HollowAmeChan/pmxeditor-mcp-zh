param(
    [Parameter(Mandatory=$true)][string]$Saba,
    [Parameter(Mandatory=$true)][string]$Bullet,
    [string]$Prebuilt = '',
    [string]$BuildDirectory = '',
    [switch]$LongHair,
    [switch]$SparseHair,
    [switch]$CardBalance
)
$ErrorActionPreference = 'Stop'
$target = if ($CardBalance) { 'long-hair-cards-preview' } elseif ($SparseHair) { 'long-hair-sparse-preview' } elseif ($LongHair) { 'long-hair-preview' } else { 'skirt-preview' }
if (-not $BuildDirectory) { $BuildDirectory = Join-Path $env:TEMP ("$target-native-build") }
$command = Get-Command cmake -ErrorAction SilentlyContinue
if ($command) { $cmake = $command.Source }
else {
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    $cmake = & $vswhere -latest -products '*' -find 'Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe' | Select-Object -First 1
    if (-not $cmake) { throw '请安装 CMake 与 Visual Studio C++ x64 工具。' }
}
$argsConfigure = @('-S',$PSScriptRoot,'-B',$BuildDirectory,'-A','x64',"-DSABA=$Saba","-DBULLET=$Bullet","-DPREBUILT=$Prebuilt","-DLONG_HAIR=$([int]($LongHair -or $SparseHair -or $CardBalance))","-DSPARSE_HAIR=$([int]($SparseHair -or $CardBalance))","-DCARD_BALANCE=$([int]$CardBalance.IsPresent)")
& $cmake @argsConfigure
if ($LASTEXITCODE) { exit $LASTEXITCODE }
& $cmake --build $BuildDirectory --config Release --parallel 4
if ($LASTEXITCODE) { exit $LASTEXITCODE }
$package = Join-Path $PSScriptRoot '..\..\..\..\dist'
New-Item -ItemType Directory -Force $package | Out-Null
Copy-Item -LiteralPath (Join-Path $BuildDirectory "Release\$target.exe") -Destination (Join-Path $package "$target.exe") -Force
