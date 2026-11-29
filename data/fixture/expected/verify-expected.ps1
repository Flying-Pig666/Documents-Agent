# 校验：拿当前夹具重新抽特征，和 export-snapshot 里的基准逐条比对
# 返回码：0 全部一致 / 1 有不一致 / 2 基准缺失
[CmdletBinding()]
param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '_extract.ps1')

$fx = Join-Path $Root 'samples'
$order = @('txt','csv','docx','xlsx','pptx','pdf','png')
$pass = 0; $failList = New-Object System.Collections.Generic.List[string]

foreach ($t in $order) {
    $file = Get-ChildItem -LiteralPath $fx -Filter "$t-minimal-v01.*" | Select-Object -First 1
    $jsonPath = Join-Path $PSScriptRoot "$t-minimal-v01.expected.json"
    if (-not (Test-Path -LiteralPath $jsonPath)) { Write-Host "[FAIL] $t 缺少基准文件" -ForegroundColor Red; $failList.Add("$t 缺少基准文件"); continue }
    if (-not $file) { Write-Host "[FAIL] $t 缺少夹具" -ForegroundColor Red; $failList.Add("$t 缺少夹具"); continue }

    $expected = Get-Content -LiteralPath $jsonPath -Encoding UTF8 -Raw | ConvertFrom-Json
    $actual   = Get-FixtureFacts $file.FullName $t

    $issues = @()
    if ($expected.fileSize -ne $file.Length) { $issues += "大小 $($file.Length)≠$($expected.fileSize)" }
    if ($expected.fileSha256 -ne (Get-Sha256 $file.FullName)) { $issues += "文件哈希不符" }

    foreach ($k in $actual.Keys) {
        $ev = $expected.assertions.$k
        if ("$ev" -ne "$($actual[$k])") { $issues += "$k 期望=$ev 实际=$($actual[$k])" }
    }

    if ($issues.Count -eq 0) {
        $pass++
        Write-Host ("[PASS] {0}" -f $file.Name) -ForegroundColor Green
    }
    else {
        Write-Host ("[FAIL] {0} : {1}" -f $file.Name, ($issues -join '；')) -ForegroundColor Red
        $failList.Add("$($file.Name) " + ($issues -join '；'))
    }
}

Write-Host ''
Write-Host ("预期结果校验：共 {0} 条，通过 {1} 条，失败 {2} 条" -f $order.Count, $pass, $failList.Count)
if ($failList.Count -eq 0) { Write-Host '[OK] 夹具实际解析结果与基准一致。' -ForegroundColor Green; exit 0 }
Write-Host '[NG] 与基准不一致，禁止用于回归。' -ForegroundColor Red
$failList | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
exit 1
