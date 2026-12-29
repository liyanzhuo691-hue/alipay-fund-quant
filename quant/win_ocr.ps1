param(
    [Parameter(Mandatory=$true)]
    [string]$ImagePath
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

$resolved = (Resolve-Path -LiteralPath $ImagePath).Path
$bytes = [System.IO.File]::ReadAllBytes($resolved)
$memStream = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
$writer = New-Object Windows.Storage.Streams.DataWriter($memStream)
$writer.WriteBytes($bytes)
$storeOp = $writer.StoreAsync()
$null = Await $storeOp ([uint32])
$writer.DetachStream() | Out-Null
$memStream.Seek(0)

$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($memStream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])

$lang = New-Object Windows.Globalization.Language('zh-Hans-CN')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

$lines = @()
foreach ($line in $result.Lines) {
    if ($line.Words.Count -eq 0) { continue }
    $minX = 999999; $minY = 999999; $maxX = 0; $maxY = 0
    foreach ($wd in $line.Words) {
        $br = $wd.BoundingRect
        if ($br.X -lt $minX) { $minX = $br.X }
        if ($br.Y -lt $minY) { $minY = $br.Y }
        if (($br.X + $br.Width) -gt $maxX) { $maxX = $br.X + $br.Width }
        if (($br.Y + $br.Height) -gt $maxY) { $maxY = $br.Y + $br.Height }
    }
    $lines += [pscustomobject]@{
        text = $line.Text
        x = [int][Math]::Round($minX)
        y = [int][Math]::Round($minY)
        w = [int][Math]::Round($maxX - $minX)
        h = [int][Math]::Round($maxY - $minY)
    }
}

$payload = [pscustomobject]@{
    img_w = [int]$bitmap.PixelWidth
    img_h = [int]$bitmap.PixelHeight
    lines = $lines
}

$payload | ConvertTo-Json -Depth 4 -Compress
$writer.Dispose()
$memStream.Dispose()
