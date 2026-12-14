# Stays running. For each window handle read from stdin, prints the selected files as one line of JSON.
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$shell = New-Object -ComObject Shell.Application
function Add-TitleReader { Add-Type -Namespace CC -Name Win -MemberDefinition '[DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, System.Text.StringBuilder s, int n);' }

while ($null -ne ($line = [Console]::In.ReadLine())) {
    $paths = @()
    try {
        $hwnd = [int64]$line
        if ($hwnd -eq 0) {
            # the desktop
            $ref = 0
            $view = $shell.Windows().FindWindowSW(0, $null, 8, [ref]$ref, 1)
        } else {
            $found = @($shell.Windows() | Where-Object { $_.HWND -eq $hwnd })
            $view = $found | Select-Object -First 1
            if ($found.Count -gt 1) {
                # several tabs share one window: pick the one named in the title bar
                if (-not ('CC.Win' -as [type])) { Add-TitleReader }
                $title = New-Object System.Text.StringBuilder 512
                $null = [CC.Win]::GetWindowText([IntPtr]$hwnd, $title, 512)
                $match = $found | Where-Object { $title.ToString().StartsWith($_.LocationName) } | Select-Object -First 1
                if ($match) { $view = $match }
            }
        }
        $paths = @($view.Document.SelectedItems() | ForEach-Object { $_.Path } |
            Where-Object { Test-Path -LiteralPath $_ -PathType Leaf })
    } catch { }
    [Console]::WriteLine((ConvertTo-Json -Compress -InputObject @($paths)))
}
