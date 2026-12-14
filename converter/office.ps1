# Conversions that need Windows or Word. Paths arrive in environment variables.
$ErrorActionPreference = 'Stop'
$src = $env:CC_SRC
$dst = $env:CC_DST
$mode = $env:CC_MODE

if ($mode -eq 'render') {
    # PDF pages to PNG files, using the renderer built into Windows. $dst is a folder.
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime]
    $null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
    $methods = [System.WindowsRuntimeSystemExtensions].GetMethods() |
        Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
    $asOp = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
    $asAction = $methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' } | Select-Object -First 1
    function Wait-Result($op, $type) { $t = $asOp.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }

    $file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($src)) ([Windows.Storage.StorageFile])
    $pdf = Wait-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
    for ($i = 0; $i -lt $pdf.PageCount; $i++) {
        $page = $pdf.GetPage($i)
        $mem = New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
        $opt = New-Object Windows.Data.Pdf.PdfPageRenderOptions
        $opt.DestinationWidth = [uint32]($page.Size.Width * 2)
        $asAction.Invoke($null, @($page.RenderToStreamAsync($mem, $opt))).Wait()
        $out = [IO.File]::Create((Join-Path $dst ('{0:D4}.png' -f ($i + 1))))
        [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead($mem.GetInputStreamAt(0)).CopyTo($out)
        $out.Close()
        $page.Dispose()
    }
    exit 0
}

$word = New-Object -ComObject Word.Application
try {
    # Word asks to confirm before opening a PDF, so it must be visible for that question
    $word.Visible = $src -like '*.pdf'
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3   # never run macros from a converted file
    $doc = $word.Documents.Open($src, $false, $true, $false)
    if ($mode -eq 'pdf') {
        $doc.ExportAsFixedFormat($dst, 17)
    } elseif ($mode -eq 'docx') {
        $doc.SaveAs([ref]$dst, [ref]16)
    } else {
        $text = $doc.Content.Text -replace "`r", "`r`n"
        [IO.File]::WriteAllText($dst, $text, [Text.Encoding]::UTF8)
    }
    $doc.Close([ref]$false)
} finally {
    $word.Quit([ref]$false)
}
