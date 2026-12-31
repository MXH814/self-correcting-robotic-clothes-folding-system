param([Parameter(Mandatory)][string]$Root,[Parameter(Mandatory)][string]$Out,
      [ValidateSet('probe','abc','pilot','cpu','combined','rest','paired','paired-pad','ipc','web','web-check','web-joint','fold-smoke','fold-retry','fold-check','fold-joint','fold-a-joint','fold-b-joint','fold-c-joint','fold-stress')][string]$Batch='probe',
      [ValidateSet('original','static','line')][string]$Station='original',
      [switch]$CameraGap)
$ErrorActionPreference = 'Stop'
$Batch = $Batch.ToLowerInvariant()
if (!$PSBoundParameters.ContainsKey('Station') -and $Batch -like 'fold-*-joint') { $Station = 'line' }
if ($Station -ne 'original' -and !$Batch.StartsWith('fold-')) { throw 'Station requires a whole-garment batch.' }
if ($CameraGap -and $Batch -ne 'fold-smoke') { throw 'CameraGap is for an isolated, automatic fold-smoke only.' }
$Station = $Station.ToLowerInvariant()
$Root = (Resolve-Path -LiteralPath $Root).Path
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
New-Item -ItemType Directory -Path $Out -ErrorAction Stop | Out-Null
$project = Join-Path $Root 'DexGarmentLab'
$oldCore = $env:A3_CORE_PYTHON
$oldGap = $env:A3_CAMERA_GAP
if ($Batch -in "ipc","web","web-check","web-joint" -or $Batch.StartsWith('fold-')) { $env:A3_CORE_PYTHON = (Get-Command python.exe -ErrorAction Stop).Source }
$old = $env:PYTHONPATH
$watch = [Diagnostics.Stopwatch]::StartNew()
$sha = git -C $PSScriptRoot rev-parse HEAD
$gpu = nvidia-smi --query-gpu=name,driver_version,memory.free --format=csv,noheader
try {
    $env:A3_CAMERA_GAP = [string][int]$CameraGap.IsPresent
    $env:PYTHONPATH = "$Root\python-deps;$project;$old"
    Push-Location -LiteralPath $project
    try {
        $scriptName = if ($Batch -eq "cpu") { "physx_probe.py" } else { "workstation.py" }
        & "$Root\isaacsim-4.5.0\python.bat" -u "$PSScriptRoot\$scriptName" $Out $Batch $Station *> "$Out\isaac.log"
        if ($LASTEXITCODE -ne 0 -or !(Test-Path "$Out\complete.json")) { throw 'Incomplete run. See isaac.log and per-trial files.' }
    } finally { Pop-Location }
} finally {
    $env:PYTHONPATH = $old
    $env:A3_CORE_PYTHON = $oldCore
    $env:A3_CAMERA_GAP = $oldGap
    @{gpu=$gpu;commit=$sha;batch=$Batch;station=$Station;camera_gap=$CameraGap.IsPresent;elapsed_s=$watch.Elapsed.TotalSeconds;utc=[DateTime]::UtcNow.ToString("o")} |
        ConvertTo-Json | Set-Content -Encoding utf8 "$Out\launch.json"
}
