# PowerShell 7. Each run creates a new checkout and keeps failures for inspection.
param(
    [Parameter(Mandatory)][string]$Revision,
    [Parameter(Mandatory)][string]$Out,
    [Parameter(Mandatory)][string]$Root,
    [Parameter(Mandatory)][string]$Videos,
    [string]$WebPython = 'python',
    [switch]$SoftwarePlayback,
    [switch]$Whole
)
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$Root = (Resolve-Path -LiteralPath $Root).Path
$Videos = (Resolve-Path -LiteralPath $Videos).Path
$WebPython = (Get-Command $WebPython -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$target = git -C $source rev-parse --verify --end-of-options "$Revision^{commit}"
if ($LASTEXITCODE -ne 0 -or !$target) { throw 'Fetch the requested commit before checking it.' }
$Out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Out)
if (Test-Path -LiteralPath $Out) { throw 'Choose a new output directory.' }
New-Item -ItemType Directory -Path $Out -ErrorAction Stop | Out-Null
$repo = Join-Path $Out 'source'
$report = [ordered]@{revision=$target; started=[DateTime]::UtcNow.ToString('o'); passed=@(); status='incomplete'}
$oldBytecode = $env:PYTHONDONTWRITEBYTECODE
$oldPythonPath = $env:PYTHONPATH
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = $null

function Invoke-DeliveryCheck([string]$Name, [scriptblock]$Command) {
    Write-Host "Checking $Name"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Name failed" }
    $report.passed += $Name
}

try {
    Invoke-DeliveryCheck 'empty checkout' { git clone --quiet --no-hardlinks --no-checkout -- $source $repo }
    Push-Location -LiteralPath $repo
    try {
        Invoke-DeliveryCheck 'pinned commit' { git checkout --quiet --detach $target }
        if ((git rev-parse HEAD) -ne $target -or (git status --porcelain)) { throw 'Unexpected checkout' }
        foreach ($suite in 'a3_core','a3_adapter','a3_ui') {
            Invoke-DeliveryCheck $suite { python -S -m unittest discover -s "tests/$suite" -t . -q }
        }
        Invoke-DeliveryCheck 'recorded evidence' { python -S -m tools.simulation.a3.review_live }
        $ma = 'docs/assignment-3/evidence/ma'
        Invoke-DeliveryCheck 'HTTP' { python -S "$ma/check_contract.py" --out "$Out/contract.json" }
        Invoke-DeliveryCheck 'Edge' { & $WebPython "$ma/check_web.py" --out "$Out/browser.json" }
        Invoke-DeliveryCheck 'offline videos' {
            $options = @()
            if ($SoftwarePlayback) { $options += '--software' }
            node tests/a3_adapter/offline.cjs $Videos "$Out/offline.json" @options
            if ($LASTEXITCODE) { throw 'Offline playback failed.' }
            $playback = Get-Content -Raw -Encoding utf8 "$Out/offline.json" | ConvertFrom-Json
            if ($playback.rows.Count -ne 2 -or ($playback.rows | Where-Object { !$_.ended -or !$_.offline -or $_.dropped -ne 0 })) {
                throw 'Review the offline playback log before presentation.'
            }
            if ($SoftwarePlayback -and $playback.mode -ne 'software') { throw 'Unsupported software playback option.' }
        }
        Invoke-DeliveryCheck 'Isaac web-check' {
            ./tools/simulation/a3/run.ps1 -Root $Root -Out "$Out/web-check" -Batch web-check
        }
        Invoke-DeliveryCheck 'task and stop evidence' {
            python -S -m tools.simulation.a3.verify_live "$Out/web-check" --revision $target --out "$Out/index.json"
        }
        $index = Get-Content -Raw -Encoding utf8 "$Out/index.json" | ConvertFrom-Json
        if ($index.launch.commit -ne $target -or $index.launch.batch -ne 'web-check' -or $index.rows.Count -ne 8) {
            throw 'Wrong revision or batch'
        }
        if ($Whole) {
            Invoke-DeliveryCheck 'whole garment geometry' { python -m unittest tests.test_a3_fold_geometry -q }
            foreach ($batch in 'fold-check','fold-stress') {
                $folder = Join-Path $Out $batch
                Invoke-DeliveryCheck "Isaac $batch" {
                    ./tools/simulation/a3/run.ps1 -Root $Root -Out $folder -Batch $batch
                }
                Invoke-DeliveryCheck "verify $batch" {
                    python -m tools.simulation.a3.verify_fold $folder --revision $target --out "$folder/index.json"
                }
                $result = Get-Content -Raw -Encoding utf8 "$folder/index.json" | ConvertFrom-Json
                foreach ($row in $result.rows) {
                    $report["quality_$($row.case)"] = $row.quality
                }
            }
            # Run the negative controls even if the recorded fold was out of tolerance.
            foreach ($case in 'A','B','pause') {
                if ($report["quality_$case"] -ne 'PASS') { throw "Check measured quality for $case" }
            }
        }
        if (git status --porcelain) { throw 'Check changed files before proceeding.' }
        $report.status = 'automated checks passed'
    } finally { Pop-Location }
} finally {
    $env:PYTHONDONTWRITEBYTECODE = $oldBytecode
    $env:PYTHONPATH = $oldPythonPath
    $report.finished = [DateTime]::UtcNow.ToString('o')
    $report | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath "$Out/checks.json"
}
