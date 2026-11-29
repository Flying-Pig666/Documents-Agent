# 生成 export-snapshot/：每个夹具一份“预期结果”基准 + 汇总清单
[CmdletBinding()]
param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_extract.ps1')

$fx  = Join-Path $Root 'samples'
$out = $PSScriptRoot
$order = @('txt','csv','docx','xlsx','pptx','pdf','png')

Write-Host "生成预期结果基准：$out"
$manifestRows = New-Object System.Collections.Generic.List[string]

foreach ($t in $order) {
    $file = Get-ChildItem -LiteralPath $fx -Filter "$t-minimal-v01.*" | Select-Object -First 1
    if (-not $file) { Write-Host "[SKIP] 找不到 $t 夹具" -ForegroundColor Yellow; continue }

    $facts = Get-FixtureFacts $file.FullName $t
    $payload = [ordered]@{
        fixture     = $file.Name
        format      = $t
        fileSize    = $file.Length
        fileSha256  = Get-Sha256 $file.FullName
        generatedAt = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
        assertions  = $facts
    }

    $jsonName = "$t-minimal-v01.expected.json"
    $jsonPath = Join-Path $out $jsonName
    [System.IO.File]::WriteAllText($jsonPath, ($payload | ConvertTo-Json -Depth 6) + "`r`n", (New-Object System.Text.UTF8Encoding($false)))
    Write-Host ("[OK] {0}  ->  {1}" -f $file.Name, $jsonName) -ForegroundColor Green

    $flat = ($facts.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) -join '; '
    $manifestRows.Add("$($file.Name),$jsonName,$($file.Length),$((Get-Sha256 $file.FullName)),$flat")
}

$manifest = "fixture_file,expected_json,file_size,file_sha256,assertions`r`n" + (($manifestRows -join "`r`n")) + "`r`n"
[System.IO.File]::WriteAllText((Join-Path $out 'expected-manifest.csv'), $manifest, (New-Object System.Text.UTF8Encoding($false)))
Write-Host ''
Write-Host ("完成：{0} 条基准已写入 {1}" -f $manifestRows.Count, $out)
