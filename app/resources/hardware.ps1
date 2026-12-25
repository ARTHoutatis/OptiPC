# OptiPC - read-only description of the PC: parts, battery, stability over the last 30 days. ASCII-only file.
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$out = @{ ok = $true }
function Clean([object]$v) { return ([string]$v -replace '\s+', ' ').Trim() }

$board = Get-CimInstance Win32_BaseBoard -Property Manufacturer, Product | Select-Object -First 1
$out.board = Clean ((Clean $board.Manufacturer) + ' ' + (Clean $board.Product))
$cpu = Get-CimInstance Win32_Processor -Property Name, NumberOfCores, NumberOfLogicalProcessors, MaxClockSpeed | Select-Object -First 1
$out.cpu = @{ name = Clean $cpu.Name; cores = [int]$cpu.NumberOfCores; threads = [int]$cpu.NumberOfLogicalProcessors; mhz = [int]$cpu.MaxClockSpeed }

# Video memory: the WMI value stops at 4 GB, the driver's registry value does not.
$vram = @{}
foreach ($k in @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}')) {
  $p = Get-ItemProperty -LiteralPath $k.PSPath
  $q = $p.'HardwareInformation.qwMemorySize'
  if ($p.DriverDesc -and $q -is [long]) { $vram[[string]$p.DriverDesc] = [long]$q }
}
$gpus = @()
$screen = ''
foreach ($g in @(Get-CimInstance Win32_VideoController -Property Name, PNPDeviceID, DriverDate, CurrentHorizontalResolution, CurrentVerticalResolution)) {
  if (-not $screen -and $g.CurrentHorizontalResolution) { $screen = [string]$g.CurrentHorizontalResolution + ' x ' + [string]$g.CurrentVerticalResolution }
  if ([string]$g.PNPDeviceID -notlike 'PCI\*') { continue }
  $date = ''
  try { if ($g.DriverDate) { $date = $g.DriverDate.ToString('yyyy-MM-dd') } } catch {}
  $gpus += @{ name = Clean $g.Name; bytes = [long]$vram[[string]$g.Name]; driverDate = $date }
}
$out.gpus = @($gpus)
$out.screen = $screen

$sticks = @()
foreach ($m in @(Get-CimInstance Win32_PhysicalMemory -Property Capacity, ConfiguredClockSpeed, SMBIOSMemoryType, FormFactor)) {
  $sticks += @{ bytes = [long]$m.Capacity; speed = [int]$m.ConfiguredClockSpeed; type = [int]$m.SMBIOSMemoryType; form = [int]$m.FormFactor }
}
$slots = 0
foreach ($a in @(Get-CimInstance Win32_PhysicalMemoryArray -Property MemoryDevices)) { $slots += [int]$a.MemoryDevices }
$out.ram = @{ sticks = @($sticks); slots = $slots }

$systemDisk = $null
try { $systemDisk = [string](Get-Partition -DriveLetter ([string]$env:SystemDrive)[0] -ErrorAction Stop).DiskNumber } catch {}
$disks = @()
foreach ($d in @(Get-PhysicalDisk)) {
  if ([string]$d.BusType -in @('USB', 'SD', 'MMC', 'File Backed Virtual')) { if ([string]$d.DeviceId -ne $systemDisk) { continue } }
  $disks += @{ name = Clean $d.FriendlyName; media = [string]$d.MediaType; bus = [string]$d.BusType; bytes = [long]$d.Size; health = [string]$d.HealthStatus; system = ([string]$d.DeviceId -eq $systemDisk) }
}
$out.disks = @($disks)

$out.battery = $null
$bat = Get-CimInstance Win32_Battery -Property EstimatedChargeRemaining, BatteryStatus | Select-Object -First 1
if ($bat) {
  $info = @{ percent = [int]$bat.EstimatedChargeRemaining; plugged = ([int]$bat.BatteryStatus -ne 1); design = 0; full = 0; cycles = 0 }
  $xmlPath = Join-Path $env:TEMP ('optipc-battery-' + $PID + '.xml')
  try {
    & (Join-Path $env:SystemRoot 'System32\powercfg.exe') /batteryreport /xml /output $xmlPath | Out-Null
    $x = New-Object System.Xml.XmlDocument
    $x.Load($xmlPath)
    foreach ($b in @($x.GetElementsByTagName('Battery'))) {
      $design = [long]$b.DesignCapacity
      $full = [long]$b.FullChargeCapacity
      if ($design -gt 0 -and $full -gt 0) { $info.design += $design; $info.full += $full; $info.cycles = [int]$b.CycleCount }
    }
  } catch {}
  try { [IO.File]::Delete($xmlPath) } catch {}
  $out.battery = $info
}

$since = (Get-Date).AddDays(-30)
function Find-Events([hashtable]$filter) {
  $filter.StartTime = $since
  return @(Get-WinEvent -FilterHashtable $filter -MaxEvents 200 -ErrorAction SilentlyContinue)
}
function Count-Events([hashtable]$filter) { return @(Find-Events $filter).Count }

# Disk errors: only those of the Windows disk are worrying. A USB stick pulled out too early logs some too.
$diskErrors = 0
$otherErrors = 0
foreach ($e in @(Find-Events @{ LogName = 'System'; ProviderName = 'disk'; Id = 7, 11, 51 })) {
  if ($null -ne $systemDisk -and ([string]$e.Properties[0].Value) -match ('Harddisk' + $systemDisk + '(\D|$)')) { $diskErrors++ } else { $otherErrors++ }
}
foreach ($src in @('Ntfs', 'Microsoft-Windows-Ntfs')) {
  foreach ($e in @(Find-Events @{ LogName = 'System'; ProviderName = $src; Id = 55 })) {
    if (@($e.Properties | Where-Object { ([string]$_.Value) -eq $env:SystemDrive }).Count -gt 0) { $diskErrors++ } else { $otherErrors++ }
  }
}
$logOk = $true
try { [void](Get-WinEvent -LogName System -MaxEvents 1 -ErrorAction Stop) } catch { $logOk = $false }
$apps = @{}
$parts = @{}
foreach ($e in @(Get-WinEvent -FilterHashtable @{ LogName = 'Application'; ProviderName = 'Application Error'; Id = 1000; StartTime = $since } -MaxEvents 300)) {
  $n = Clean $e.Properties[0].Value
  if (-not $n) { continue }
  $apps[$n] = 1 + [int]$apps[$n]
  if ($e.Properties.Count -gt 10 -and ([string]$e.Properties[10].Value).StartsWith($env:SystemRoot, [StringComparison]::OrdinalIgnoreCase)) { $parts[$n] = $true }
}
$crashes = @($apps.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 3 | ForEach-Object { @{ name = [string]$_.Key; count = [int]$_.Value; windows = [bool]$parts[[string]$_.Key] } })
$out.stability = @{
  readable = $logOk
  powerLoss = Count-Events @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-Kernel-Power'; Id = 41 }
  blueScreens = Count-Events @{ LogName = 'System'; ProviderName = 'Microsoft-Windows-WER-SystemErrorReporting'; Id = 1001 }
  diskErrors = $diskErrors
  otherDiskErrors = $otherErrors
  apps = $crashes
}

$bytesOut = (New-Object System.Text.UTF8Encoding($false)).GetBytes(($out | ConvertTo-Json -Depth 6 -Compress))
$stream = [Console]::OpenStandardOutput()
$stream.Write($bytesOut, 0, $bytesOut.Length)
$stream.Flush()
