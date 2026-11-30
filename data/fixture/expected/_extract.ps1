# 提取器：把 normal 夹具的客观特征抽出来，作为“预期结果”的事实来源
# 全部离线执行，不依赖任何第三方库

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Get-TextSha([string]$Text) {
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($Text)
    $hash  = [System.Security.Cryptography.SHA256]::Create().ComputeHash($bytes)
    return (([BitConverter]::ToString($hash)) -replace '-', '').ToLowerInvariant()
}

function Get-ZipEntryText([string]$Path, [string]$EntryName) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($Path)
    try {
        $entry = $zip.Entries | Where-Object { $_.FullName -eq $EntryName } | Select-Object -First 1
        if (-not $entry) { return $null }
        $reader = New-Object System.IO.StreamReader($entry.Open(), [System.Text.Encoding]::UTF8)
        try { return $reader.ReadToEnd() } finally { $reader.Close() }
    }
    finally { $zip.Dispose() }
}

function Get-TxtFacts([string]$Path) {
    $text = [System.IO.File]::ReadAllText($Path, [System.Text.Encoding]::UTF8)
    $normalized = $text.TrimEnd("`r", "`n")
    $lines = @($normalized -split "`r?`n")
    [ordered]@{
        lines      = $lines.Count
        textLength = $normalized.Length
        textSha256 = Get-TextSha $normalized
        preview    = $lines[0].Substring(0, [Math]::Min(40, $lines[0].Length))
    }
}

function Get-CsvFacts([string]$Path) {
    $rows = @(Import-Csv -LiteralPath $Path -Encoding UTF8)
    $header = @($rows[0].PSObject.Properties.Name)
    [ordered]@{
        dataRows     = $rows.Count
        columns      = $header.Count
        headerNames  = ($header -join '|')
        firstRowHash = Get-TextSha (($rows[0].PSObject.Properties.Value) -join '|')
    }
}

function Get-DocxFacts([string]$Path) {
    $xml = Get-ZipEntryText $Path 'word/document.xml'
    $runs = [regex]::Matches($xml, '<w:t[^>]*>([^<]*)</w:t>') | ForEach-Object { $_.Groups[1].Value }
    $text = -join $runs
    [ordered]@{
        paragraphs = ([regex]::Matches($xml, '<w:p[ />]')).Count
        textLength = $text.Length
        textSha256 = Get-TextSha $text
        preview    = $text.Substring(0, [Math]::Min(40, $text.Length))
    }
}

function Get-PptxFacts([string]$Path) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [System.IO.Compression.ZipFile]::OpenRead($Path)
    try {
        $slides = @($zip.Entries | Where-Object { $_.FullName -match '^ppt/slides/slide\d+\.xml$' } | Sort-Object FullName)
        $all = ''
        foreach ($s in $slides) {
            $reader = New-Object System.IO.StreamReader($s.Open(), [System.Text.Encoding]::UTF8)
            $xml = $reader.ReadToEnd(); $reader.Close()
            $all += (-join ([regex]::Matches($xml, '<a:t>([^<]*)</a:t>') | ForEach-Object { $_.Groups[1].Value }))
        }
    }
    finally { $zip.Dispose() }
    [ordered]@{
        slides     = $slides.Count
        textLength = $all.Length
        textSha256 = Get-TextSha $all
        preview    = $all.Substring(0, [Math]::Min(40, $all.Length))
    }
}

function Get-XlsxFacts([string]$Path) {
    $wb = Get-ZipEntryText $Path 'xl/workbook.xml'
    $sheetNames = @(
        [regex]::Matches($wb, '<sheet\b[^>]*>') | ForEach-Object {
            $name = [regex]::Match($_.Value, '\bname="([^"]+)"')
            if ($name.Success) { $name.Groups[1].Value }
        }
    )
    $sheet1 = Get-ZipEntryText $Path 'xl/worksheets/sheet1.xml'
    $dim = [regex]::Match($sheet1, '<dimension\s+ref="([^"]+)"')
    $sharedCount = 0
    $ss = Get-ZipEntryText $Path 'xl/sharedStrings.xml'
    if ($ss) { $sharedCount = ([regex]::Matches($ss, '<si>')).Count }
    [ordered]@{
        sheets          = $sheetNames.Count
        sheetNames      = ($sheetNames -join '|')
        dimension       = $(if ($dim.Success) { $dim.Groups[1].Value } else { '' })
        cellCount       = ([regex]::Matches($sheet1, '<c[ >]')).Count
        sharedStrings   = $sharedCount
    }
}

function Get-PdfFacts([string]$Path) {
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    $ascii = [System.Text.Encoding]::GetEncoding(28591).GetString($bytes)
    [ordered]@{
        pages          = ([regex]::Matches($ascii, '/Type\s*/Page[^s]')).Count
        hasTextOperators = ([regex]::IsMatch($ascii, '\bT[jJ]\b'))
        isEncrypted    = ([regex]::IsMatch($ascii, '/Encrypt\b'))
        hasImages      = ([regex]::IsMatch($ascii, '/Subtype\s*/Image'))
    }
}

function Get-PngFacts([string]$Path) {
    $bytes = [System.IO.File]::ReadAllBytes($Path)
    $signature = [byte[]](0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A)
    for ($index = 0; $index -lt $signature.Length; $index++) {
        if ($bytes[$index] -ne $signature[$index]) {
            throw "Invalid PNG signature: $Path"
        }
    }

    $width = (
        ([uint32]$bytes[16] -shl 24) -bor
        ([uint32]$bytes[17] -shl 16) -bor
        ([uint32]$bytes[18] -shl 8) -bor
        [uint32]$bytes[19]
    )
    $height = (
        ([uint32]$bytes[20] -shl 24) -bor
        ([uint32]$bytes[21] -shl 16) -bor
        ([uint32]$bytes[22] -shl 8) -bor
        [uint32]$bytes[23]
    )
    $bitDepth = [int]$bytes[24]
    $colorType = [int]$bytes[25]
    $pixelFormat = switch ($colorType) {
        0 { 'Format8bppIndexed' }
        2 { if ($bitDepth -eq 8) { 'Format24bppRgb' } else { "Format${bitDepth}bppRgb" } }
        3 { 'Format8bppIndexed' }
        4 { 'Format32bppArgb' }
        6 { 'Format32bppArgb' }
        default { throw "Unsupported PNG color type: $colorType" }
    }

    [ordered]@{ width = $width; height = $height; pixelFormat = $pixelFormat }
}

function Get-FixtureFacts([string]$Path, [string]$Type) {
    switch ($Type) {
        'txt'  { return Get-TxtFacts  $Path }
        'md'   { return Get-TxtFacts  $Path }
        'csv'  { return Get-CsvFacts  $Path }
        'docx' { return Get-DocxFacts $Path }
        'xlsx' { return Get-XlsxFacts $Path }
        'pptx' { return Get-PptxFacts $Path }
        'pdf'  { return Get-PdfFacts  $Path }
        'png'  { return Get-PngFacts  $Path }
        default { throw "未知类型：$Type" }
    }
}
