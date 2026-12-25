# OptiPC - names of the installed Store apps (the only ones that the background setting affects). Read-only, ASCII-only file.
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$names = @(Get-StartApps | Where-Object { [string]$_.AppID -like '*!*' } | ForEach-Object { ([string]$_.Name).Trim() } | Where-Object { $_ } | Sort-Object -Unique)
$bytesOut = (New-Object System.Text.UTF8Encoding($false)).GetBytes((@{ ok = $true; names = @($names) } | ConvertTo-Json -Compress))
$stream = [Console]::OpenStandardOutput()
$stream.Write($bytesOut, 0, $bytesOut.Length)
$stream.Flush()
