<#
.SYNOPSIS
    data/fixture 固定哈希校验脚本（离线执行，不联网）

.DESCRIPTION
    读取同目录下的 hash-manifest.csv，逐条比对 SHA-256 与文件大小。
    - 全部一致：返回 0，可用于联调 / 回归
    - 任一不符：返回 1，并打印失败明细
    - 清单缺失或无法解析：返回 2

.EXAMPLE
    powershell -NoProfile -File .\data\fixture\verify.ps1

.EXAMPLE
    powershell -NoProfile -File .\data\fixture\verify.ps1 -Root .\data\fixture
#>
[CmdletBinding()]
param(
    [string]$Root
)

$ErrorActionPreference = 'Stop'
if ([string]::IsNullOrWhiteSpace($Root)) {
    $Root = $PSScriptRoot
}
if ([string]::IsNullOrWhiteSpace($Root)) {
    Write-Host '[FAIL] 无法确定夹具根目录，请使用 -Root 显式指定。' -ForegroundColor Red
    exit 2
}
try {
    $Root = (Resolve-Path -LiteralPath $Root -ErrorAction Stop).Path
}
catch {
    Write-Host "[FAIL] 夹具根目录不存在：$Root" -ForegroundColor Red
    exit 2
}

$ManifestPath = Join-Path $Root 'hash-manifest.csv'

Write-Host "校验根目录：$Root"
Write-Host "清单文件：  $ManifestPath"
Write-Host ''

if (-not (Test-Path -LiteralPath $ManifestPath)) {
    Write-Host "[FAIL] 找不到 hash-manifest.csv，请确认目录结构完整。" -ForegroundColor Red
    exit 2
}

try {
    $rows = @(Import-Csv -LiteralPath $ManifestPath -Encoding UTF8)
}
catch {
    Write-Host "[FAIL] 清单解析失败：$($_.Exception.Message)" -ForegroundColor Red
    exit 2
}

if ($rows.Count -eq 0) {
    Write-Host '[FAIL] 清单为空。' -ForegroundColor Red
    exit 2
}

$requiredColumns = @(
    'file_path',
    'file_name',
    'sha256_hash',
    'file_size',
    'format',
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
    Write-Host (
        "[FAIL] 清单缺少列：{0}" -f ($missingColumns -join ', ')
    ) -ForegroundColor Red
    exit 2
}

$passCount = 0
$failList  = New-Object System.Collections.Generic.List[string]
$rootPrefix = $Root.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar

foreach ($row in $rows) {
    $rel    = $row.file_path
    $target = [System.IO.Path]::GetFullPath((Join-Path $Root $rel))

    if (-not $target.StartsWith(
        $rootPrefix,
        [System.StringComparison]::OrdinalIgnoreCase
    )) {
        Write-Host ("[FAIL] {0}  ->  路径越出夹具根目录" -f $rel) -ForegroundColor Red
        $failList.Add("$rel  路径越界")
        continue
    }

    if (-not (Test-Path -LiteralPath $target)) {
        Write-Host ("[FAIL] {0}  ->  文件缺失" -f $rel) -ForegroundColor Red
        $failList.Add("$rel  文件缺失")
        continue
    }

    $item       = Get-Item -LiteralPath $target
    $actualHash = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
    $expectHash = $row.sha256_hash.ToLowerInvariant()
    $actualSize = [int64]$item.Length
    $expectSize = [int64]$row.file_size

    if ($expectHash -notmatch '^[0-9a-f]{64}$') {
        Write-Host ("[FAIL] {0}  ->  清单哈希格式无效" -f $rel) -ForegroundColor Red
        $failList.Add("$rel  清单哈希格式无效")
        continue
    }

    if ($actualHash -eq $expectHash -and $actualSize -eq $expectSize) {
        $passCount++
        Write-Host ("[PASS] {0}  hash={1}...  {2} B" -f $rel, $actualHash.Substring(0, 16), $actualSize) -ForegroundColor Green
    }
    else {
        $reasons = @()
        if ($actualHash -ne $expectHash) { $reasons += "哈希不符（实际 $actualHash，期望 $expectHash）" }
        if ($actualSize -ne $expectSize) { $reasons += "大小不符（实际 $actualSize B，期望 $expectSize B）" }
        $msg = "$rel  " + ($reasons -join '；')
        Write-Host ("[FAIL] {0}" -f $msg) -ForegroundColor Red
        $failList.Add($msg)
    }
}

Write-Host ''
Write-Host ("校验结果：共 {0} 条，通过 {1} 条，失败 {2} 条" -f $rows.Count, $passCount, $failList.Count)

if ($failList.Count -eq 0) {
    Write-Host '[OK] 夹具与清单完全一致，可用于联调 / 回归测试。' -ForegroundColor Green
    exit 0
}

Write-Host '[NG] 存在不一致，夹具已被改动或损坏，禁止用于回归测试。' -ForegroundColor Red
Write-Host '失败明细：'
$failList | ForEach-Object { Write-Host "  - $_" -ForegroundColor Red }
exit 1
