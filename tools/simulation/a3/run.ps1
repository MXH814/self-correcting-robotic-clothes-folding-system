param([Parameter(Mandatory)][string]$Root,[Parameter(Mandatory)][string]$Out,
      [ValidateSet('probe','abc','pilot','cpu','combined','rest','paired','paired-pad','ipc','web','web-check','web-joint','fold-smoke','fold-retry','fold-check','fold-joint','fold-stress')][string]$Batch='probe')
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $Root).Path
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
New-Item -ItemType Directory -Path $Out -ErrorAction Stop | Out-Null
$project = Join-Path $Root 'DexGarmentLab'
$oldCore = $env:A3_CORE_PYTHON
if ($Batch -in "ipc","web","web-check","web-joint" -or $Batch.StartsWith('fold-')) { $env:A3_CORE_PYTHON = (Get-Command python.exe -ErrorAction Stop).Source }
$old = $env:PYTHONPATH
$watch = [Diagnostics.Stopwatch]::StartNew()
$sha = git -C $PSScriptRoot rev-parse HEAD
$gpu = nvidia-smi --query-gpu=name,driver_version,memory.free --format=csv,noheader
try {
    $env:PYTHONPATH = "$Root\python-deps;$project;$old"
    Push-Location -LiteralPath $project
    try {
        $scriptName = if ($Batch -eq "cpu") { "physx_probe.py" } else { "workstation.py" }
        & "$Root\isaacsim-4.5.0\python.bat" -u "$PSScriptRoot\$scriptName" $Out $Batch *> "$Out\isaac.log"
        if ($LASTEXITCODE -ne 0 -or !(Test-Path "$Out\complete.json")) { throw 'Incomplete run. See isaac.log and per-trial files.' }
    } finally { Pop-Location }
} finally {
    $env:PYTHONPATH = $old
    $env:A3_CORE_PYTHON = $oldCore
    @{gpu=$gpu;commit=$sha;batch=$Batch;elapsed_s=$watch.Elapsed.TotalSeconds;utc=[DateTime]::UtcNow.ToString("o")} |
        ConvertTo-Json | Set-Content -Encoding utf8 "$Out\launch.json"
}
