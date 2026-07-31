<# 
OCR a scanned PDF into Markdown or plain text using Windows built-in OCR.

Usage:
  powershell -ExecutionPolicy Bypass -File .\ocr_pdf_to_markdown.ps1
  powershell -ExecutionPolicy Bypass -File .\ocr_pdf_to_markdown.ps1 .\book.pdf .\book.ocr.md
  powershell -ExecutionPolicy Bypass -File .\ocr_pdf_to_markdown.ps1 .\book.pdf .\book.ocr.txt -Format txt

The script renders each PDF page in memory through Windows.Data.Pdf and sends the
bitmap to Windows.Media.Ocr. No Tesseract, Poppler, Python packages, or network
access are required.
#>

[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$PdfPath,

    [Parameter(Position = 1)]
    [string]$OutputPath,

    [ValidateSet("md", "txt")]
    [string]$Format = "md",

    [string]$LanguageTag = "es-ES",

    [ValidateRange(1, 6)]
    [int]$Scale = 3,

    [ValidateRange(1, 100000)]
    [int]$StartPage = 1,

    [ValidateRange(0, 100000)]
    [int]$EndPage = 0,

    [ValidateRange(60, 240)]
    [int]$Columns = 132
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Pdf.PdfPageRenderOptions, Windows.Data.Pdf, ContentType = WindowsRuntime] | Out-Null
[Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType = WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime] | Out-Null

$Script:AsTaskOperation = ([System.WindowsRuntimeSystemExtensions].GetMethods() |
        Where-Object { $_.ToString() -eq "System.Threading.Tasks.Task``1[TResult] AsTask[TResult](Windows.Foundation.IAsyncOperation``1[TResult])" })[0]
$Script:AsTaskAction = ([System.WindowsRuntimeSystemExtensions].GetMethods() |
        Where-Object { $_.ToString() -eq "System.Threading.Tasks.Task AsTask(Windows.Foundation.IAsyncAction)" })[0]

function Wait-WinRtOperation {
    param(
        [Parameter(Mandatory = $true)]
        $Operation,

        [Parameter(Mandatory = $true)]
        [type]$ResultType
    )

    $method = $Script:AsTaskOperation.MakeGenericMethod($ResultType)
    $task = $method.Invoke($null, @($Operation))
    $task.Wait()
    return $task.Result
}

function Wait-WinRtAction {
    param(
        [Parameter(Mandatory = $true)]
        $Action
    )

    $task = $Script:AsTaskAction.Invoke($null, @($Action))
    $task.Wait()
}

function Resolve-PdfPath {
    param(
        [string]$InputPath
    )

    if (-not [string]::IsNullOrWhiteSpace($InputPath)) {
        return (Resolve-Path -LiteralPath $InputPath).Path
    }

    $pdfs = @(Get-ChildItem -LiteralPath (Get-Location) -Filter "*.pdf" -File)
    if ($pdfs.Count -ne 1) {
        throw "Expected one PDF in the current directory, found $($pdfs.Count). Pass PdfPath explicitly."
    }

    return $pdfs[0].FullName
}

function New-DefaultOutputPath {
    param(
        [string]$ResolvedPdfPath,
        [string]$RequestedOutputPath,
        [string]$RequestedFormat
    )

    if (-not [string]::IsNullOrWhiteSpace($RequestedOutputPath)) {
        return $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($RequestedOutputPath)
    }

    $extension = ".$RequestedFormat"
    $directory = [System.IO.Path]::GetDirectoryName($ResolvedPdfPath)
    $name = [System.IO.Path]::GetFileNameWithoutExtension($ResolvedPdfPath)
    return [System.IO.Path]::Combine($directory, "$name.ocr$extension")
}

function New-OcrEngine {
    param(
        [string]$RequestedLanguageTag
    )

    $language = [Windows.Globalization.Language]::new($RequestedLanguageTag)
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
    if ($null -eq $engine) {
        $available = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages |
            ForEach-Object { $_.LanguageTag }
        throw "OCR language '$RequestedLanguageTag' is not available. Available: $($available -join ', ')"
    }

    return $engine
}

function Convert-OcrLineToText {
    param(
        [Parameter(Mandatory = $true)]
        $Line,

        [Parameter(Mandatory = $true)]
        [double]$PageWidth,

        [Parameter(Mandatory = $true)]
        [int]$MaxColumns
    )

    $words = @($Line.Words)
    if ($words.Count -eq 0) {
        return $Line.Text
    }

    $builder = [System.Text.StringBuilder]::new()
    $cursor = 0

    foreach ($word in $words) {
        $left = [int][Math]::Round(($word.BoundingRect.X / $PageWidth) * $MaxColumns)
        $gap = $left - $cursor
        if ($gap -gt 0) {
            [void]$builder.Append((" " * $gap))
        }
        elseif ($builder.Length -gt 0) {
            [void]$builder.Append(" ")
        }

        [void]$builder.Append($word.Text)
        $cursor = $builder.Length
    }

    return $builder.ToString().TrimEnd()
}

function Invoke-PageOcr {
    param(
        [Parameter(Mandatory = $true)]
        $PdfPage,

        [Parameter(Mandatory = $true)]
        $Engine,

        [Parameter(Mandatory = $true)]
        [int]$RenderScale,

        [Parameter(Mandatory = $true)]
        [int]$MaxColumns
    )

    $stream = [Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
    try {
        $options = [Windows.Data.Pdf.PdfPageRenderOptions]::new()
        $options.DestinationWidth = [uint32]($PdfPage.Size.Width * $RenderScale)

        Wait-WinRtAction ($PdfPage.RenderToStreamAsync($stream, $options))
        [void]$stream.Seek(0)

        $decoder = Wait-WinRtOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Wait-WinRtOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $grayBitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::Convert($bitmap, [Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8)
        $result = Wait-WinRtOperation ($Engine.RecognizeAsync($grayBitmap)) ([Windows.Media.Ocr.OcrResult])

        $lines = foreach ($line in $result.Lines) {
            Convert-OcrLineToText -Line $line -PageWidth $grayBitmap.PixelWidth -MaxColumns $MaxColumns
        }

        return ($lines -join [Environment]::NewLine).TrimEnd()
    }
    finally {
        $stream.Dispose()
    }
}

$resolvedPdfPath = Resolve-PdfPath -InputPath $PdfPath
$resolvedOutputPath = New-DefaultOutputPath -ResolvedPdfPath $resolvedPdfPath -RequestedOutputPath $OutputPath -RequestedFormat $Format
$engine = New-OcrEngine -RequestedLanguageTag $LanguageTag

$file = Wait-WinRtOperation ([Windows.Storage.StorageFile]::GetFileFromPathAsync($resolvedPdfPath)) ([Windows.Storage.StorageFile])
$pdf = Wait-WinRtOperation ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
$pageCount = [int]$pdf.PageCount
$lastPage = if ($EndPage -eq 0) { $pageCount } else { [Math]::Min($EndPage, $pageCount) }

if ($StartPage -gt $lastPage) {
    throw "StartPage ($StartPage) is greater than EndPage ($lastPage)."
}

$content = [System.Text.StringBuilder]::new()
if ($Format -eq "md") {
    $title = [System.IO.Path]::GetFileNameWithoutExtension($resolvedPdfPath)
    [void]$content.AppendLine("# $title")
    [void]$content.AppendLine()
    [void]$content.AppendLine("> OCR generado desde el PDF escaneado. Los bloques conservan espaciado aproximado por pagina.")
    [void]$content.AppendLine()
}

for ($pageNumber = $StartPage; $pageNumber -le $lastPage; $pageNumber++) {
    Write-Progress -Activity "OCR PDF" -Status "Pagina $pageNumber de $lastPage" -PercentComplete (($pageNumber / $lastPage) * 100)
    Write-Host "OCR pagina $pageNumber / $lastPage"

    $page = $pdf.GetPage([uint32]($pageNumber - 1))
    try {
        $pageText = Invoke-PageOcr -PdfPage $page -Engine $engine -RenderScale $Scale -MaxColumns $Columns
    }
    finally {
        $page.Dispose()
    }

    if ($Format -eq "md") {
        [void]$content.AppendLine("## Pagina $pageNumber")
        [void]$content.AppendLine()
        [void]$content.AppendLine('```text')
        [void]$content.AppendLine($pageText)
        [void]$content.AppendLine('```')
        [void]$content.AppendLine()
    }
    else {
        [void]$content.AppendLine("===== Pagina $pageNumber =====")
        [void]$content.AppendLine($pageText)
        [void]$content.AppendLine()
    }
}

Write-Progress -Activity "OCR PDF" -Completed
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
[System.IO.File]::WriteAllText($resolvedOutputPath, $content.ToString(), $utf8NoBom)
Write-Host "Escrito: $resolvedOutputPath"
