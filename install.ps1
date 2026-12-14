# Creates the Start menu, Desktop and Startup shortcuts, then starts the clock.
# To remove: quit it from the tray, delete the three "Desktop Studio" shortcuts and this folder.
$python = (Get-Command pythonw.exe).Source
$script = Join-Path $PSScriptRoot 'clock.pyw'
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in 'Programs', 'Desktop', 'Startup') {
    Remove-Item (Join-Path ([Environment]::GetFolderPath($folder)) 'Clock Widget.lnk') -ErrorAction SilentlyContinue
    $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath($folder)) 'Desktop Studio.lnk'))
    $link.TargetPath = $python
    $link.Arguments = "`"$script`""
    if ($folder -eq 'Startup') { $link.Arguments += ' --startup' }
    $link.WorkingDirectory = $PSScriptRoot
    $link.IconLocation = Join-Path $PSScriptRoot 'icon.ico'
    $link.Save()
}
Start-Process $python -ArgumentList "`"$script`"" -WorkingDirectory $PSScriptRoot
