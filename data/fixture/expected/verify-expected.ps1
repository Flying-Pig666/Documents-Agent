# Compare current fixture parsing facts with committed expected snapshots.
# Exit codes: 0 all match / 1 mismatch / 2 missing fixture or snapshot.
[CmdletBinding()]
param(
    [string]$Root
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Root)) {
    $Root = Split-Path -Parent $PSScriptRoot
}
if ([string]::IsNullOrWhiteSpace($Root)) {
    Write-Host '[FAIL] Cannot determine fixture root; pass -Root explicitly.' -ForegroundColor Red
    exit 2
}
$Root = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path
. (Join-Path $PSScriptRoot '_extract.ps1')

$manifestPath = Join-Path $Root 'hash-manifest.csv'
if (-not (Test-Path -LiteralPath $manifestPath)) {
    Write-Host "[FAIL] Missing manifest: $manifestPath" -ForegroundColor Red
    exit 2
}

$rows = @(
    Import-Csv -LiteralPath $manifestPath -Encoding UTF8 |
        Where-Object { $_.classification -eq 'normal' } |
        Sort-Object file_name
)
if ($rows.Count -eq 0) {
    Write-Host '[FAIL] Manifest contains no normal fixtures.' -ForegroundColor Red
    exit 2
}

$pass = 0
$failList = New-Object System.Collections.Generic.List[string]

foreach ($row in $rows) {
    $file = Join-Path $Root $row.file_path
    $jsonName = [System.IO.Path]::GetFileNameWithoutExtension($row.file_name) +
        '.expected.json'
    $jsonPath = Join-Path $PSScriptRoot $jsonName

    if (-not (Test-Path -LiteralPath $file)) {
        Write-Host "[FAIL] Missing fixture: $($row.file_name)" -ForegroundColor Red
        $failList.Add("$($row.file_name) missing fixture")
        continue
    }
    if (-not (Test-Path -LiteralPath $jsonPath)) {
        Write-Host "[FAIL] Missing expected snapshot: $($row.file_name)" -ForegroundColor Red
        $failList.Add("$($row.file_name) missing expected snapshot")
        continue
    }

    $expected = Get-Content -LiteralPath $jsonPath -Encoding UTF8 -Raw |
        ConvertFrom-Json
    $actual = Get-FixtureFacts $file $row.fixture_type
    $issues = @()

    $actualSize = (Get-Item -LiteralPath $file).Length
    if ($expected.fixture -ne $row.file_name) {
        $issues += "fixture expected=$($expected.fixture) actual=$($row.file_name)"
    }
    if ($expected.format -ne $row.fixture_type) {
        $issues += "format expected=$($expected.format) actual=$($row.fixture_type)"
    }
    if ($expected.fileSize -ne $actualSize) {
        $issues += "fileSize expected=$($expected.fileSize) actual=$actualSize"
    }
    if ($expected.fileSha256 -ne (Get-Sha256 $file)) {
        $issues += 'fileSha256 mismatch'
    }

    $expectedKeys = @($expected.assertions.PSObject.Properties.Name)
    $actualKeys = @($actual.Keys)
    foreach ($key in $actualKeys) {
        $expectedValue = $expected.assertions.$key
        if ("$expectedValue" -ne "$($actual[$key])") {
            $issues += "$key expected=$expectedValue actual=$($actual[$key])"
        }
    }
    foreach ($key in $expectedKeys) {
        if ($key -notin $actualKeys) {
            $issues += "unexpected expected assertion: $key"
        }
    }

    if ($issues.Count -eq 0) {
        $pass++
        Write-Host "[PASS] $($row.file_name)" -ForegroundColor Green
    }
    else {
        Write-Host "[FAIL] $($row.file_name): $($issues -join '; ')" -ForegroundColor Red
        $failList.Add("$($row.file_name): $($issues -join '; ')")
    }
}

Write-Host ''
Write-Host ("Expected verification: total {0}, passed {1}, failed {2}" -f $rows.Count, $pass, $failList.Count)
if ($failList.Count -eq 0) {
    Write-Host '[OK] Fixture parsing matches committed expectations.' -ForegroundColor Green
    exit 0
}

Write-Host '[NG] Fixture parsing differs from committed expectations.' -ForegroundColor Red
$failList | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
exit 1
