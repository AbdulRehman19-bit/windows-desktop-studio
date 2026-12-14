# Sets the lock screen picture to the current desktop wallpaper. The first run saves the old picture
# as lockscreen-before.jpg, so it can be chosen again in Settings > Personalisation > Lock screen.
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$methods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 }
$ofResult = ($methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$noResult = ($methods | Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' })[0]
$null = [Windows.System.UserProfile.LockScreen, Windows.System.UserProfile, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]

$backup = Join-Path $PSScriptRoot 'lockscreen-before.jpg'
if (-not (Test-Path $backup)) {
    $old = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead([Windows.System.UserProfile.LockScreen]::GetImageStream())
    $file = [System.IO.File]::Create($backup)
    $old.CopyTo($file)
    $file.Close()
}

$wallpaper = (Get-ItemProperty 'HKCU:\Control Panel\Desktop').WallPaper
$task = $ofResult.MakeGenericMethod([Windows.Storage.StorageFile]).Invoke($null, @([Windows.Storage.StorageFile]::GetFileFromPathAsync($wallpaper)))
$task.Wait()
$noResult.Invoke($null, @([Windows.System.UserProfile.LockScreen]::SetImageFileAsync($task.Result))).Wait()

$now = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForRead([Windows.System.UserProfile.LockScreen]::GetImageStream())
"wallpaper bytes: $((Get-Item -LiteralPath $wallpaper).Length), lock screen bytes: $($now.Length)"
