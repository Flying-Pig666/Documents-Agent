# Verify fixture bytes against hash-manifest.csv.
# Exit codes: 0 all match / 1 mismatch / 2 invalid manifest or root.
[CmdletBinding()]
param(
    [string]$Root
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Root)) {
    $Root = $PSScriptRoot
}
if ([string]::IsNullOrWhiteSpace($Root)) {
    Write-Host '[FAIL] Cannot determine fixture root; pass -Root explicitly.' -ForegroundColor Red
    exit 2
}
try {
    $Root = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path
}
catch {
    Write-Host "[FAIL] Fixture root does not exist: $Root" -ForegroundColor Red
    exit 2
}

$manifestPath = Join-Path $Root 'hash-manifest.csv'
if (-not (Test-Path -LiteralPath $manifestPath)) {
    Write-Host "[FAIL] Missing manifest: $manifestPath" -ForegroundColor Red
    exit 2
}

try {
    $rows = @(Import-Csv -LiteralPath $manifestPath -Encoding UTF8)
}
catch {
    Write-Host "[FAIL] Cannot parse manifest: $($_.Exception.Message)" -ForegroundColor Red
    exit 2
}
if ($rows.Count -eq 0) {
    Write-Host '[FAIL] Manifest is empty.' -ForegroundColor Red
    exit 2
}

$requiredColumns = @(
    'file_path',
    'file_name',
    'sha256_hash',
    'file_size',
    'format',
    'fixture_type',
    'classification',
    'expected_outcome',
    'source',
    'scale',
    'version',
    'target'
)
$missingColumns = @(
    $requiredColumns |
        Where-Object { -not $rows[0].PSObject.Properties[$_] }
)
if ($missingColumns.Count -gt 0) {
    Write-Host ("[FAIL] Manifest missing columns: {0}" -f ($missingColumns -join ', ')) -ForegroundColor Red
    exit 2
}

$allowedTypes = @('txt', 'csv', 'docx', 'xlsx', 'pptx', 'pdf', 'png', 'md')
foreach ($row in $rows) {
    if ($row.fixture_type -notin $allowedTypes) {
        Write-Host "[FAIL] Invalid fixture_type: $($row.fixture_type)" -ForegroundColor Red
        exit 2
    }
    if ($row.classification -notin @('normal', 'risk')) {
        Write-Host "[FAIL] Invalid classification: $($row.classification)" -ForegroundColor Red
        exit 2
    }
    if ($row.classification -eq 'normal' -and $row.expected_outcome -ne 'PARSED') {
        Write-Host "[FAIL] Normal fixture must expect PARSED: $($row.file_name)" -ForegroundColor Red
        exit 2
    }
    if ($row.classification -eq 'risk' -and $row.expected_outcome -eq 'PARSED') {
        Write-Host "[FAIL] Risk fixture must declare a rejection code: $($row.file_name)" -ForegroundColor Red
        exit 2
    }
}

$passCount = 0
$failList = New-Object System.Collections.Generic.List[string]
$rootPrefix = $Root.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar

foreach ($row in $rows) {
    $relative = $row.file_path
    $target = [System.IO.Path]::GetFullPath((Join-Path $Root $relative))

    if (-not $target.StartsWith(
        $rootPrefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        Write-Host ("[FAIL] {0} -> outside fixture root" -f $relative) -ForegroundColor Red
        $failList.Add("$relative outside fixture root")
        continue
    }

    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
        Write-Host ("[FAIL] {0} -> file missing" -f $relative) -ForegroundColor Red
        $failList.Add("$relative file missing")
        continue
    }

    $item = Get-Item -LiteralPath $target
    $actualHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
    $expectedHash = $row.sha256_hash.ToLowerInvariant()
    $actualSize = [int64]$item.Length
    $expectedSize = [int64]$row.file_size

    if ($expectedHash -notmatch '^[0-9a-f]{64}$') {
        Write-Host ("[FAIL] {0} -> invalid manifest hash" -f $relative) -ForegroundColor Red
        $failList.Add("$relative invalid manifest hash")
        continue
    }

    if ($actualHash -eq $expectedHash -and $actualSize -eq $expectedSize) {
        $passCount++
        Write-Host ("[PASS] {0} hash={1}... {2} B" -f $relative, $actualHash.Substring(0, 16), $actualSize) -ForegroundColor Green
    }
    else {
        $reasons = @()
        if ($actualHash -ne $expectedHash) {
            $reasons += "hash expected=$expectedHash actual=$actualHash"
        }
        if ($actualSize -ne $expectedSize) {
            $reasons += "size expected=$expectedSize actual=$actualSize"
        }
        $message = "$relative " + ($reasons -join '; ')
        Write-Host ("[FAIL] {0}" -f $message) -ForegroundColor Red
        $failList.Add($message)
    }
}

Write-Host ''
Write-Host ("Fixture verification: total {0}, passed {1}, failed {2}" -f $rows.Count, $passCount, $failList.Count)
if ($failList.Count -eq 0) {
    Write-Host '[OK] Fixture bytes match hash-manifest.csv.' -ForegroundColor Green
    exit 0
}

Write-Host '[NG] Fixture bytes differ from hash-manifest.csv.' -ForegroundColor Red
$failList | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
exit 1
