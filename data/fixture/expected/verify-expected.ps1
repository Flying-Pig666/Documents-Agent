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

$locatorPath = Join-Path $PSScriptRoot 'locators.json'
if (-not (Test-Path -LiteralPath $locatorPath)) {
    Write-Host "[FAIL] Missing locator baseline: $locatorPath" -ForegroundColor Red
    exit 2
}
$locatorDocument = Get-Content -LiteralPath $locatorPath -Encoding UTF8 -Raw |
    ConvertFrom-Json
$locatorMap = $locatorDocument.fixtures

$rows = @(Import-Csv -LiteralPath $manifestPath -Encoding UTF8 | Sort-Object file_name)
if ($rows.Count -eq 0) {
    Write-Host '[FAIL] Manifest contains no fixtures.' -ForegroundColor Red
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
    if ($expected.classification -ne $row.classification) {
        $issues += "classification expected=$($expected.classification) actual=$($row.classification)"
    }
    if ($expected.expectedOutcome -ne $row.expected_outcome) {
        $issues += "expectedOutcome expected=$($expected.expectedOutcome) actual=$($row.expected_outcome)"
    }
    if ($expected.locatorSchemaVersion -ne $locatorDocument.schemaVersion) {
        $issues += "locatorSchemaVersion expected=$($expected.locatorSchemaVersion) actual=$($locatorDocument.schemaVersion)"
    }

    $baselineLocators = $locatorMap.PSObject.Properties[$row.file_name]
    if (-not $baselineLocators) {
        $issues += 'missing locator baseline'
    }
    else {
        $expectedLocators = ($expected.locators | ConvertTo-Json -Depth 10 -Compress)
        $baselineLocatorsJson = ($baselineLocators.Value | ConvertTo-Json -Depth 10 -Compress)
        if ($expectedLocators -ne $baselineLocatorsJson) {
            $issues += 'locators mismatch'
        }
    }

    if ($row.classification -eq 'normal') {
        $actual = Get-FixtureFacts $file $row.fixture_type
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
    }
    elseif ($expected.assertions.riskCode -ne $row.expected_outcome) {
        $issues += "riskCode expected=$($expected.assertions.riskCode) actual=$($row.expected_outcome)"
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
