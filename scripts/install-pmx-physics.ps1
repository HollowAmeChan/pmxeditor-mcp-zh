<#
.SYNOPSIS
    Install the pmx-physics command and its Codex skill for the current Windows user.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$entry = Join-Path $PSScriptRoot 'pmx_physics.py'
$binDir = Join-Path $env:USERPROFILE '.local/bin'
$codexDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE '.codex' }
$skillSource = Join-Path $repo 'skills/pmx-physics'
$skillTarget = Join-Path $codexDir 'skills/pmx-physics'
$commandTarget = Join-Path $binDir 'pmx-physics.cmd'

if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) {
    throw "CLI entry point is missing: $entry"
}
if (-not (Get-Command python -CommandType Application -ErrorAction SilentlyContinue)) {
    throw 'Python was not found on PATH.'
}

function Write-IfDifferent([string]$Destination, [byte[]]$Bytes) {
    if ([IO.File]::Exists($Destination)) {
        $existing = [IO.File]::ReadAllBytes($Destination)
        if ([Convert]::ToBase64String($existing) -ceq [Convert]::ToBase64String($Bytes)) { return }
    }
    $parent = [IO.Path]::GetDirectoryName($Destination)
    [void][IO.Directory]::CreateDirectory($parent)
    $temporary = Join-Path $parent ('.pmx-install-' + [Guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [IO.File]::WriteAllBytes($temporary, $Bytes)
        if ([IO.File]::Exists($Destination)) {
            [IO.File]::Replace($temporary, $Destination, [NullString]::Value)
        } else {
            [IO.File]::Move($temporary, $Destination)
        }
    } finally {
        if ([IO.File]::Exists($temporary)) { [IO.File]::Delete($temporary) }
    }
}

# Keep the wrapper readable on normal paths and independent of cmd.exe's code page on Unicode paths.
if ($entry -cmatch '[^\x20-\x7E]') {
    $encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($entry))
    $invoke = 'python -B -X utf8 -c "import base64,runpy,sys; p=base64.b64decode(''' + $encoded + ''').decode(''utf8'');sys.argv[0]=p;runpy.run_path(p,run_name=''__main__'')" %*'
} else {
    $invoke = 'python -B -X utf8 "' + $entry.Replace('%', '%%') + '" %*'
}
$wrapper = "@echo off`r`nsetlocal DisableDelayedExpansion`r`n$invoke`r`nexit /b %errorlevel%`r`n"
Write-IfDifferent $commandTarget ([Text.Encoding]::ASCII.GetBytes($wrapper))
foreach ($relative in @('SKILL.md', 'agents/openai.yaml')) {
    $bytes = [IO.File]::ReadAllBytes((Join-Path $skillSource $relative))
    Write-IfDifferent (Join-Path $skillTarget $relative) $bytes
}

function Contains-Bin([string]$Paths) {
    foreach ($item in ($Paths -split ';')) {
        $expanded = [Environment]::ExpandEnvironmentVariables($item.Trim().Trim('"')).Replace('/', '\').TrimEnd('\')
        if ($expanded -ieq $binDir.Replace('/', '\').TrimEnd('\')) { return $true }
    }
    return $false
}

# Read the original expandable value, so existing %VARIABLE% entries retain their type and spelling.
$environmentKey = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
try {
    $rawPath = [string]$environmentKey.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    if (-not (Contains-Bin $rawPath)) {
        $kind = if ($environmentKey.GetValueNames() -contains 'Path') {
            $environmentKey.GetValueKind('Path')
        } else { [Microsoft.Win32.RegistryValueKind]::ExpandString }
        $prefix = if ($rawPath -and -not $rawPath.EndsWith(';')) { $rawPath + ';' } else { $rawPath }
        $environmentKey.SetValue('Path', ($prefix + $binDir), $kind)
        # Notify Explorer and other environment-aware launchers that new terminals should see the command.
        if (-not ('PmxUserEnv.Notify' -as [type])) {
            Add-Type -Namespace PmxUserEnv -Name Notify -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
public static extern System.IntPtr SendMessageTimeout(System.IntPtr hwnd, uint msg, System.UIntPtr wParam,
    string lParam, uint flags, uint timeout, out System.UIntPtr result);
'@
        }
        $notification = [UIntPtr]::Zero
        [void][PmxUserEnv.Notify]::SendMessageTimeout([IntPtr]0xffff, 0x001A, [UIntPtr]::Zero, 'Environment', 2, 1000, [ref]$notification)
    }
} finally { $environmentKey.Dispose() }
if (-not (Contains-Bin $env:Path)) { $env:Path = $env:Path.TrimEnd(';') + ';' + $binDir }

[pscustomobject]@{ Command = $commandTarget; Skill = (Join-Path $skillTarget 'SKILL.md') }
