# OptiPC - tells whether Windows is installing an update right now. Read-only, ASCII-only file.
$ErrorActionPreference = 'SilentlyContinue'
$busy = $false
try { $busy = [bool](New-Object -ComObject Microsoft.Update.Session).CreateUpdateInstaller().IsBusy } catch {}
[Console]::Out.Write((@{ busy = $busy } | ConvertTo-Json -Compress))
