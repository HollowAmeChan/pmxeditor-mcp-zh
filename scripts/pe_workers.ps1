<# Creates dedicated PE x64 workers, each with its own plugin settings and port.
   Stop only these workers with the same -PoolPath and -Ports plus -Stop. #>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$PoolPath,
    [string]$PmxEditorPath = $env:PMXEDITOR_PATH,
    [int[]]$Ports = (38871..38875),
    [switch]$Stop
)
$ErrorActionPreference = 'Stop'
$rootDir = [IO.Path]::GetFullPath($PoolPath)
if (@($Ports | Sort-Object -Unique).Count -ne $Ports.Count -or @($Ports | Where-Object { $_ -lt 1 -or $_ -gt 65535 }).Count) {
    throw 'Supply distinct TCP ports from 1 to 65535.'
}
if (!$Stop) {
    if (!$PmxEditorPath) { throw 'Supply -PmxEditorPath or set PMXEDITOR_PATH.' }
    $sourceDir = (Resolve-Path -LiteralPath $PmxEditorPath).Path.TrimEnd('\')
    if ($rootDir -eq $sourceDir -or $rootDir.StartsWith($sourceDir + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Choose a worker pool outside the PE installation.'
    }
    $plugin = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../dist/PmxMcpPlugin.dll')).Path
    $required = @('PmxEditor_x64.exe','PmxEditor_x64.exe.config','Lib','_data/img','_data/toon','_data/txt')
    foreach ($part in $required) {
        if (!(Test-Path -LiteralPath (Join-Path $sourceDir $part))) { throw "Missing PE runtime component: $part" }
    }
}
$processes = @{}
foreach ($port in $Ports) {
    $dir = Join-Path $rootDir "pe-$port"
    $exe = Join-Path $dir 'PmxEditor_x64.exe'
    $marker = Join-Path $dir '.pmx-mcp-worker'
    $identityFile = Join-Path $dir '.launched-process.json'
    if (Test-Path -LiteralPath $dir) {
        if (!(Test-Path -LiteralPath $marker) -or (Get-Content -LiteralPath $marker -Raw).Trim() -ne "pmx-mcp-worker:$port") {
            throw "Unrecognized worker directory: $dir"
        }
    } elseif ($Stop) { continue }
    $existing = @(Get-Process -Name PmxEditor_x64 -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe })
    $owned = @()
    if ($existing.Length -and (Test-Path -LiteralPath $identityFile)) {
        $identity = Get-Content -LiteralPath $identityFile -Raw | ConvertFrom-Json
        $owned = @($existing | Where-Object {
            $_.Id -eq $identity.process_id -and $_.StartTime.ToUniversalTime().Ticks.ToString() -eq $identity.start_ticks
        })
    }
    if ($Stop) {
        foreach ($p in $owned) { Stop-Process -InputObject $p; $null = $p.WaitForExit(5000) }
        continue
    }
    if ($existing.Length -ne $owned.Length) { throw "Another process is using $exe" }
    if ($owned.Length) { $processes[$port] = $owned[0]; continue }
    $probe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $port)
    try { $probe.Start() } finally { $probe.Stop() }
    if (!(Test-Path -LiteralPath $dir)) {
        $null = New-Item -ItemType Directory -Path $dir -Force
        [IO.File]::WriteAllText($marker, "pmx-mcp-worker:$port")
    }
    $null = New-Item -ItemType Directory -Force -Path (Join-Path $dir '_data'), (Join-Path $dir '_plugin/User')
    foreach ($part in $required) {
        $from = Join-Path $sourceDir $part
        $to = Join-Path $dir $part
        if ([IO.Directory]::Exists($from)) {
            & robocopy $from $to /E /R:1 /W:1 /NJH /NJS /NDL /NFL /NP | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Could not copy $from (robocopy $LASTEXITCODE)." }
        } else {
            Copy-Item -LiteralPath $from -Destination $to -Force
        }
    }
    Copy-Item -LiteralPath $plugin -Destination (Join-Path $dir '_plugin/User/PmxMcpPlugin.dll') -Force
    $settings = @{host='127.0.0.1'; port=$port; path='/mcp'; allowWrite=$true; allowFileAccess=$true; logFile=(Join-Path $dir 'mcp.log')}
    [IO.File]::WriteAllText((Join-Path $dir '_plugin/User/PmxMcpPlugin.json'), ($settings | ConvertTo-Json))
    $processes[$port] = Start-Process -FilePath $exe -WorkingDirectory $dir -WindowStyle Hidden -PassThru
    $identity = @{process_id=$processes[$port].Id; start_ticks=$processes[$port].StartTime.ToUniversalTime().Ticks.ToString()}
    [IO.File]::WriteAllText($identityFile, ($identity | ConvertTo-Json))
}
if ($Stop) { return }
$deadline = [DateTime]::UtcNow.AddSeconds(45)
foreach ($port in $Ports) {
    $p = $processes[$port]
    do {
        if ($p.HasExited) { throw "Worker at port $port exited with code $($p.ExitCode)." }
        try {
            $request = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"preview_status","arguments":{}}}'
            $reply = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$port/mcp" -ContentType 'application/json' -Body $request -TimeoutSec 2
            $state = $reply.result.content[0].text | ConvertFrom-Json
            if ($state.process_id -eq $p.Id) { break }
        } catch { }
        if ([DateTime]::UtcNow -ge $deadline) { throw "Worker failed its MCP readiness check: $port" }
        Start-Sleep -Milliseconds 150
    } while ($true)
    [pscustomobject]@{Port=$port; ProcessId=$p.Id; Directory=(Join-Path $rootDir "pe-$port")}
}
