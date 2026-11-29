# Build deterministic expected snapshots for every normal fixture.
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

function ConvertTo-CsvField([object]$Value) {
    $text = [string]$Value
    if ($text.Contains(',') -or $text.Contains('"') -or $text.Contains("`n") -or $text.Contains("`r")) {
        return '"' + ($text -replace '"', '""') + '"'
    }
    return $text
}

$manifestRows = New-Object System.Collections.Generic.List[string]
foreach ($row in $rows) {
    $path = Join-Path $Root $row.file_path
    if (-not (Test-Path -LiteralPath $path)) {
        Write-Host "[FAIL] Missing fixture: $($row.file_name)" -ForegroundColor Red
        exit 2
    }

    $locatorProperty = $locatorMap.PSObject.Properties[$row.file_name]
    if (-not $locatorProperty) {
        Write-Host "[FAIL] Missing locator baseline: $($row.file_name)" -ForegroundColor Red
        exit 2
    }
    $locators = @($locatorProperty.Value)

    if ($row.classification -eq 'normal') {
        $facts = Get-FixtureFacts $path $row.fixture_type
    }
    else {
        $facts = [ordered]@{
            riskCode = $row.expected_outcome
        }
    }
    $payload = [ordered]@{
        fixture              = $row.file_name
        format               = $row.fixture_type
        classification       = $row.classification
        expectedOutcome      = $row.expected_outcome
        fileSize             = (Get-Item -LiteralPath $path).Length
        fileSha256           = Get-Sha256 $path
        locatorSchemaVersion = $locatorDocument.schemaVersion
        assertions           = $facts
        locators             = $locators
    }

    $jsonName = [System.IO.Path]::GetFileNameWithoutExtension($row.file_name) + '.expected.json'
    $json = ($payload | ConvertTo-Json -Depth 6) -replace "`r`n", "`n"
    [System.IO.File]::WriteAllText(
        (Join-Path $PSScriptRoot $jsonName),
        $json + "`n",
        (New-Object System.Text.UTF8Encoding($false))
    )

    $flat = ($facts.GetEnumerator() | ForEach-Object {
        "$($_.Key)=$($_.Value)"
    }) -join '; '
    $manifestFields = @(
        $row.file_name,
        $jsonName,
        $row.fixture_type,
        $row.classification,
        $row.expected_outcome,
        (Get-Item -LiteralPath $path).Length,
        (Get-Sha256 $path),
        $locators.Count,
        $flat
    ) | ForEach-Object { ConvertTo-CsvField $_ }
    $manifestRows.Add($manifestFields -join ',')
    Write-Host "[OK] $($row.file_name) -> $jsonName" -ForegroundColor Green
}

$manifestLines = @(
    'fixture_file,expected_json,fixture_type,classification,expected_outcome,file_size,file_sha256,locator_count,assertions'
) + $manifestRows
[System.IO.File]::WriteAllText(
    (Join-Path $PSScriptRoot 'expected-manifest.csv'),
    ($manifestLines -join "`n") + "`n",
    (New-Object System.Text.UTF8Encoding($false))
)

Write-Host ''
Write-Host ("Built {0} expected snapshots." -f $manifestRows.Count) -ForegroundColor Green
exit 0
