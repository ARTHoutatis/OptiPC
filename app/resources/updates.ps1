# OptiPC - read-only check of Windows updates, drivers and firmware (BIOS).
# Outputs one JSON object on stdout (UTF-8). ASCII-only file.
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object System.Text.UTF8Encoding($false)

$lastId = ''
$lastDate = ''
try {
  $hf = Get-HotFix | Sort-Object { $_.InstalledOn } -Descending | Select-Object -First 1
  if ($hf) {
    $lastId = [string]$hf.HotFixID
    if ($hf.InstalledOn) { $lastDate = ([datetime]$hf.InstalledOn).ToString('yyyy-MM-dd') }
  }
} catch {}

$pending = New-Object System.Collections.ArrayList
$ok = $false
$err = $null
try {
  $session = New-Object -ComObject Microsoft.Update.Session
  $searcher = $session.CreateUpdateSearcher()
  $res = $searcher.Search('IsInstalled=0 and IsHidden=0')
  foreach ($u in $res.Updates) {
    $cats = @()
    try { foreach ($c in $u.Categories) { $cats += ([string]$c.Name).ToLower() } } catch {}
    $title = [string]$u.Title
    $lowTitle = $title.ToLower()
    $isDriver = ($u.Type -eq 2) -or ($cats -contains 'drivers')
    if ($lowTitle -match 'pilote|driver') { $isDriver = $true }
    $isFirmware = ($lowTitle -match 'bios|firmware|uefi|microprogramme') -or ($cats -contains 'firmware')
    # Microsoft Defender definitions (KB2267602) install by themselves, several times a day.
    $catIds = @()
    try { foreach ($c in $u.Categories) { $catIds += ([string]$c.CategoryID).ToLower() } } catch {}
    $isAuto = ($title -match 'KB2267602') -or ($catIds -contains 'e0789628-ce08-4437-be74-2495b842f43b')
    $isOptional = $false
    try { $isOptional = [bool]$u.BrowseOnly } catch {}
    [void]$pending.Add([ordered]@{ title = $title; driver = [bool]$isDriver; firmware = [bool]$isFirmware; optional = $isOptional; automatic = [bool]$isAuto })
  }
  $ok = $true
} catch {
  $err = [string]$_.Exception.Message
  if (-not $err) { $err = 'La recherche de mises a jour a echoue.' }
}

$rebootRequired = $false
try { $rebootRequired = [bool](New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired } catch {}

$drivers = 0
$firmware = 0
foreach ($p in $pending) {
  if ($p.firmware) { $firmware++ }
  elseif ($p.driver) { $drivers++ }
}

$out = [ordered]@{
  ok = [bool]$ok
  error = $err
  rebootRequired = $rebootRequired
  lastUpdate = $(if ($lastId) { [ordered]@{ id = $lastId; date = $lastDate } } else { $null })
  pending = @($pending)
  pendingDrivers = $drivers
  pendingFirmware = $firmware
}
$json = $out | ConvertTo-Json -Depth 5 -Compress
$bytes = $utf8.GetBytes($json)
$stream = [Console]::OpenStandardOutput()
$stream.Write($bytes, 0, $bytes.Length)
$stream.Flush()
