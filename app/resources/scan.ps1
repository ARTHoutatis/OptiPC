# OptiPC - read-only system probe. Outputs one JSON object on stdout (UTF-8).
# This file is ASCII-only on purpose: Windows PowerShell 5.1 needs a BOM for non-ASCII literals.
# -Quick skips what does not change from one day to the next (PC model, memory, graphics card...).
param([switch]$Quick, [switch]$Laptop)
$clock = [Diagnostics.Stopwatch]::StartNew()
$marks = [ordered]@{}
function Mark([string]$name) { $marks[$name] = [int]$clock.ElapsedMilliseconds }
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object System.Text.UTF8Encoding($false)
$warnings = New-Object System.Collections.ArrayList

function Add-Warning([string]$msg) { [void]$warnings.Add($msg) }

function Get-ProcessOutput {
  param([string]$FilePath, [string]$Arguments, [switch]$OemDecode)
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $psi.FileName = $FilePath
  $psi.Arguments = $Arguments
  $psi.UseShellExecute = $false
  $psi.CreateNoWindow = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  if ($OemDecode) {
    try {
      $cp = [Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage
      $psi.StandardOutputEncoding = [Text.Encoding]::GetEncoding($cp)
      $psi.StandardErrorEncoding = [Text.Encoding]::GetEncoding($cp)
    } catch {}
  }
  try {
    $p = [Diagnostics.Process]::Start($psi)
    $out = $p.StandardOutput.ReadToEnd()
    $err = $p.StandardError.ReadToEnd()
    $p.WaitForExit()
    return @{ code = $p.ExitCode; out = $out; err = $err }
  } catch {
    return @{ code = -1; out = ''; err = [string]$_.Exception.Message }
  }
}

# --- Admin -------------------------------------------------------------------
$isAdmin = $false
try {
  $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
  $isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} catch { Add-Warning 'admin' }

# --- OS / device -------------------------------------------------------------
$osCaption = ''; $osBuild = ''; $osDisplay = ''
$manufacturer = ''; $model = ''; $cpuName = ''; $cpuCores = 0; $cpuThreads = 0
$ramTotal = [int64]0

if (-not $Quick) {
  try {
    $os = Get-CimInstance Win32_OperatingSystem -Property Caption, TotalVisibleMemorySize -ErrorAction Stop
    $osCaption = ([string]$os.Caption).Trim()
    $ramTotal = [int64]$os.TotalVisibleMemorySize * 1024
  } catch { Add-Warning 'os' }
}

try {
  $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' -ErrorAction Stop
  $disp = [string]$cv.DisplayVersion
  if (-not $disp) { $disp = [string]$cv.ReleaseId }
  $osDisplay = $disp
  $osBuild = [string]$cv.CurrentBuildNumber
  $ubr = ''
  try { $ubr = [string]$cv.UBR } catch {}
  if ($osBuild -and $ubr) { $osBuild = "$osBuild.$ubr" }
} catch { Add-Warning 'osver' }

if (-not $Quick) {
try {
  $cs = Get-CimInstance Win32_ComputerSystem -Property Manufacturer, Model, TotalPhysicalMemory -ErrorAction Stop
  $manufacturer = ([string]$cs.Manufacturer).Trim()
  $model = ([string]$cs.Model).Trim()
  if ($ramTotal -le 0) { $ramTotal = [int64]$cs.TotalPhysicalMemory }
} catch { Add-Warning 'device' }

try {
  $cpu = Get-CimInstance Win32_Processor -Property Name, NumberOfCores, NumberOfLogicalProcessors -ErrorAction Stop | Select-Object -First 1
  if ($cpu) {
    $cpuName = ([string]$cpu.Name).Trim()
    $cpuCores = [int]$cpu.NumberOfCores
    $cpuThreads = [int]$cpu.NumberOfLogicalProcessors
  }
} catch { Add-Warning 'cpu' }
}
Mark 'pc'

# --- Disk (system drive) -----------------------------------------------------
$sysDrive = [string]$env:SystemDrive
if (-not $sysDrive) { $sysDrive = 'C:' }
$diskTotal = [int64]0; $diskFree = [int64]0; $diskUsed = [int64]0; $diskFs = ''
try {
  $disk = New-Object IO.DriveInfo($sysDrive)
  $diskTotal = [int64]$disk.TotalSize
  $diskFree = [int64]$disk.TotalFreeSpace
  $diskUsed = $diskTotal - $diskFree
  $diskFs = [string]$disk.DriveFormat
} catch { Add-Warning 'disk' }

# --- Compact OS (exit codes: 100 compact, 101 not compact, 102 not needed) ----
$compactState = 'unknown'
$compactCode = $null
if (-not $Quick) {
try {
  $compactExe = Join-Path $env:SystemRoot 'System32\compact.exe'
  $r = Get-ProcessOutput -FilePath $compactExe -Arguments '/compactos:query'
  $compactCode = [int]$r.code
  if ($compactCode -eq 100) { $compactState = 'compact' }
  elseif ($compactCode -eq 101) { $compactState = 'not_compact' }
  elseif ($compactCode -eq 102) { $compactState = 'not_needed' }
} catch { Add-Warning 'compact' }
}

# --- Storage Sense (HKCU StoragePolicy value 01) -------------------------------
$storageSenseEnabled = $false
try {
  $sp = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\StorageSense\Parameters\StoragePolicy' -ErrorAction Stop
  $v = $sp.'01'
  if ($null -ne $v) { $storageSenseEnabled = ([int]$v -eq 1) }
} catch {}

# --- TRIM (fsutil DisableDeleteNotify: 0 = TRIM enabled) -----------------------
$trimEnabled = $null; $trimNtfs = $null; $trimRefs = $null
if (-not $Quick) {
try {
  $fsutil = Join-Path $env:SystemRoot 'System32\fsutil.exe'
  $r = Get-ProcessOutput -FilePath $fsutil -Arguments 'behavior query DisableDeleteNotify' -OemDecode
  $out = [string]$r.out
  $m1 = [regex]::Match($out, '(?im)^\s*NTFS\s+DisableDeleteNotify\s*=\s*(\d+)')
  $m2 = [regex]::Match($out, '(?im)^\s*ReFS\s+DisableDeleteNotify\s*=\s*(\d+)')
  $m3 = [regex]::Match($out, '(?im)DisableDeleteNotify\s*=\s*(\d+)')
  if ($m1.Success) { $trimNtfs = [int]$m1.Groups[1].Value }
  if ($m2.Success) { $trimRefs = [int]$m2.Groups[1].Value }
  if ($null -eq $trimNtfs -and $m3.Success) { $trimNtfs = [int]$m3.Groups[1].Value }
  if ($null -ne $trimNtfs) { $trimEnabled = ($trimNtfs -eq 0) }
} catch { Add-Warning 'trim' }
}
Mark 'disk'

# --- Tweaks (same settings as OptiWindows) ------------------------------------
function Get-RegVal {
  param([string]$Path, [string]$Name)
  try {
    $item = Get-ItemProperty -LiteralPath $Path -Name $Name -ErrorAction Stop
    # La virgule garde les valeurs binaires (byte[]) intactes : sans elle, PowerShell
    # transforme le tableau d'octets en liste d'objets et UserPreferencesMask est perdu.
    return ,$item.$Name
  } catch { return $null }
}

function Reg-IsInt {
  param($Value, [int]$Expected)
  if ($null -eq $Value) { return $false }
  try { return ([int64]$Value -eq [int64]$Expected) } catch { return $false }
}

function Reg-IsStr {
  param($Value, [string]$Expected)
  if ($null -eq $Value) { return $false }
  return ([string]$Value -eq $Expected)
}

function Combine-Pair {
  param([bool]$A, [bool]$B)
  if ($A -and $B) { return 'on' }
  if ((-not $A) -and (-not $B)) { return 'off' }
  return 'partial'
}

$kAppPrivacy = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy'
$kBgAccess = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications'
$kSearch = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search'
$kCopilot = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot'
$kAdv = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced'
$kAI = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI'
$kDesk = 'HKCU:\Control Panel\Desktop'
$kPers = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'

$tw = [ordered]@{}

# Applis en arriere-plan
try {
  $tw['background'] = Combine-Pair (Reg-IsInt (Get-RegVal $kAppPrivacy 'LetAppsRunInBackground') 2) (Reg-IsInt (Get-RegVal $kBgAccess 'GlobalUserDisabled') 1)
} catch { $tw['background'] = 'off' }

# Recherche web (Bing)
try {
  $searchVals = @(
    @('DisableWebSearch', 1), @('ConnectedSearchUseWeb', 0), @('AllowCortana', 0),
    @('EnableDynamicContentInWSB', 0), @('AllowSearchHighlights', 0)
  )
  $matchCount = 0
  foreach ($sv in $searchVals) {
    if (Reg-IsInt (Get-RegVal $kSearch $sv[0]) $sv[1]) { $matchCount++ }
  }
  if ($matchCount -eq $searchVals.Count) { $tw['searchweb'] = 'on' }
  elseif ($matchCount -eq 0) { $tw['searchweb'] = 'off' }
  else { $tw['searchweb'] = 'partial' }
} catch { $tw['searchweb'] = 'off' }

# Copilot
try {
  $tw['copilot'] = Combine-Pair (Reg-IsInt (Get-RegVal $kCopilot 'TurnOffWindowsCopilot') 1) (Reg-IsInt (Get-RegVal $kAdv 'ShowCopilotButton') 0)
} catch { $tw['copilot'] = 'off' }

# Analyse IA et Recall
try {
  $tw['ai'] = Combine-Pair (Reg-IsInt (Get-RegVal $kAI 'DisableAIDataAnalysis') 1) (Reg-IsInt (Get-RegVal $kAI 'AllowRecallEnablement') 0)
} catch { $tw['ai'] = 'off' }

# Delai des menus
try {
  if (Reg-IsStr (Get-RegVal $kDesk 'MenuShowDelay') '200') { $tw['menudelay'] = 'on' } else { $tw['menudelay'] = 'off' }
} catch { $tw['menudelay'] = 'off' }

# Transparence des fenetres
try {
  if (Reg-IsInt (Get-RegVal $kPers 'EnableTransparency') 0) { $tw['transparency'] = 'on' } else { $tw['transparency'] = 'off' }
} catch { $tw['transparency'] = 'off' }

# Identifiant publicitaire et suggestions d'interface
$kAds = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo'
$kCdm = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager'
$kWinMet = 'HKCU:\Control Panel\Desktop\WindowMetrics'
try {
  $adsVals = @(
    @($kAds, 'Enabled'),
    @($kCdm, 'SubscribedContent-338388Enabled'), @($kCdm, 'SubscribedContent-338389Enabled'),
    @($kCdm, 'SubscribedContent-338393Enabled'), @($kCdm, 'SubscribedContent-353694Enabled'),
    @($kCdm, 'SubscribedContent-353696Enabled'), @($kCdm, 'SoftLandingEnabled'),
    @($kCdm, 'SystemPaneSuggestionsEnabled')
  )
  $adsMatch = 0
  foreach ($av in $adsVals) {
    if (Reg-IsInt (Get-RegVal $av[0] $av[1]) 0) { $adsMatch++ }
  }
  if ($adsMatch -eq $adsVals.Count) { $tw['ads'] = 'on' }
  elseif ($adsMatch -eq 0) { $tw['ads'] = 'off' }
  else { $tw['ads'] = 'partial' }
} catch { $tw['ads'] = 'off' }

# Effets visuels : reglage "meilleures performances" de Windows (animations, ombres et effets
# coupes) en gardant les miniatures d'images et le lissage des polices.
# Bits de UserPreferencesMask : menus (1), listes deroulantes (2), defilement (3),
# fondu du menu (10), info-bulles (11), ombre du pointeur (13), ombres des fenetres (18),
# animation des controles (33).
try {
  $checks = New-Object System.Collections.ArrayList
  [void]$checks.Add((Reg-IsInt (Get-RegVal 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects' 'VisualFXSetting') 3))
  $upm = Get-RegVal $kDesk 'UserPreferencesMask'
  if (-not ($upm -is [byte[]]) -or $upm.Length -lt 5) { $upm = [byte[]](0x9E, 0x3E, 0x07, 0x80, 0x12, 0x00, 0x00, 0x00) }
  $mask = [uint64]0
  for ($i = 0; $i -lt [Math]::Min(8, $upm.Length); $i++) { $mask = $mask -bor ([uint64]$upm[$i] -shl (8 * $i)) }
  $maskOk = (($mask -band [uint64]0x0000000200042C0E) -eq 0)
  [void]$checks.Add($maskOk)
  [void]$checks.Add((Reg-IsStr (Get-RegVal $kDesk 'DragFullWindows') '0'))
  [void]$checks.Add((Reg-IsStr (Get-RegVal $kWinMet 'MinAnimate') '0'))
  [void]$checks.Add((Reg-IsInt (Get-RegVal $kAdv 'TaskbarAnimations') 0))
  [void]$checks.Add((Reg-IsInt (Get-RegVal $kAdv 'ListviewAlphaSelect') 0))
  [void]$checks.Add((Reg-IsInt (Get-RegVal 'HKCU:\Software\Microsoft\Windows\DWM' 'EnableAeroPeek') 0))
  [void]$checks.Add((Reg-IsInt (Get-RegVal 'HKCU:\Software\Microsoft\Windows\DWM' 'AlwaysHibernateThumbnails') 0))
  $okCount = 0
  foreach ($c in $checks) { if ($c) { $okCount++ } }
  if ($okCount -eq $checks.Count) { $tw['visualfx'] = 'on' }
  elseif ($okCount -eq 0) { $tw['visualfx'] = 'off' }
  else { $tw['visualfx'] = 'partial' }
} catch { $tw['visualfx'] = 'off' }

# --- Memoire : widgets et Edge en arriere-plan ---
# Windows 11 protege ces deux valeurs : OptiPC les lit, seule la page de Windows les change.
$widgetsPolicy = $false
try {
  $widgetsPolicy = (Reg-IsInt (Get-RegVal 'HKLM:\SOFTWARE\Policies\Microsoft\Dsh' 'AllowNewsAndInterests') 0)
  if ([int]([string]$osBuild).Split('.')[0] -lt 22000) { $tw['widgets'] = 'na' }
  elseif ($widgetsPolicy -or (Reg-IsInt (Get-RegVal $kAdv 'TaskbarDa') 0)) { $tw['widgets'] = 'on' }
  else { $tw['widgets'] = 'off' }
} catch { $tw['widgets'] = 'na' }
try {
  $kEdge = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'
  $edgeExe = @(@(${env:ProgramFiles(x86)}, $env:ProgramFiles) | Where-Object { $_ -and [IO.File]::Exists((Join-Path $_ 'Microsoft\Edge\Application\msedge.exe')) })
  if ($edgeExe.Count -eq 0) { $tw['edgebg'] = 'na' }
  else { $tw['edgebg'] = Combine-Pair (Reg-IsInt (Get-RegVal $kEdge 'StartupBoostEnabled') 0) (Reg-IsInt (Get-RegVal $kEdge 'BackgroundModeEnabled') 0) }
} catch { $tw['edgebg'] = 'na' }

# --- Indexation : service Windows Search, et case "Autoriser l'indexation" du lecteur ---
try {
  $kIndex = 'HKLM:\SYSTEM\CurrentControlSet\Services\WSearch'
  $indexStart = Get-RegVal $kIndex 'Start'
  $noIndex = [IO.FileAttributes]::NotContentIndexed
  $rootCut = (([IO.File]::GetAttributes($sysDrive + '\') -band $noIndex) -ne 0)
  $homeCut = (([IO.File]::GetAttributes($env:USERPROFILE) -band $noIndex) -ne 0)
  if ($null -eq $indexStart) { $tw['indexing'] = 'na' }
  elseif ([int]$indexStart -eq 4 -or ($rootCut -and $homeCut)) { $tw['indexing'] = 'on' }
  elseif ($rootCut -or $homeCut) { $tw['indexing'] = 'partial' }
  else { $tw['indexing'] = 'off' }
} catch { $tw['indexing'] = 'na' }

Mark 'tweaks'
# --- Applications au demarrage ---------------------------------------------------
function Get-StartupApprovedState {
  param([string]$ApprovedPath, [string]$Name)
  try {
    $ap = (Get-ItemProperty -LiteralPath $ApprovedPath -Name $Name -ErrorAction Stop).$Name
    if ($ap -is [byte[]] -and $ap.Length -ge 1) {
      # Octet d'etat : impair = desactive (1, 3, 5, 7), pair = active (0, 2, 4, 6).
      if (([int]$ap[0] % 2) -eq 1) { return 'disabled' }
      return 'enabled'
    }
  } catch {}
  return $null
}

function Get-StartupList {
  $list = New-Object System.Collections.ArrayList
  $runDefs = @(
    @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Run', 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run', 'Utilisateur', 'user'),
    @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run', 'Machine', 'machine'),
    @('HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32', 'Machine (32 bits)', 'machine32')
  )
  foreach ($rd in $runDefs) {
    $props = $null
    try { $props = Get-ItemProperty -LiteralPath $rd[0] -ErrorAction Stop } catch {}
    if (-not $props) { continue }
    foreach ($p in $props.PSObject.Properties) {
      if ($p.Name -like 'PS*') { continue }
      $nm = [string]$p.Name
      $cm = [string]$p.Value
      $st = Get-StartupApprovedState -ApprovedPath $rd[1] -Name $nm
      $en = ($st -ne 'disabled')
      [void]$list.Add(@{ name = $nm; cmd = $cm; source = $rd[2]; scope = $rd[3]; enabled = $en })
    }
  }
  $folders = @(
    @((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'), 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder', 'Dossier demarrage', 'folder'),
    @((Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs\Startup'), 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder', 'Dossier demarrage', 'commonfolder')
  )
  foreach ($fd in $folders) {
    try {
      if (-not [IO.Directory]::Exists($fd[0])) { continue }
      foreach ($f in [IO.Directory]::GetFiles($fd[0])) {
        $nm = [IO.Path]::GetFileName($f)
        if ($nm -ieq 'desktop.ini') { continue }
        $st = Get-StartupApprovedState -ApprovedPath $fd[1] -Name $nm
        $en = ($st -ne 'disabled')
        [void]$list.Add(@{ name = $nm; cmd = $f; source = $fd[2]; scope = $fd[3]; enabled = $en })
      }
    } catch {}
  }
  return $list
}

function Test-StartupCandidate {
  param([string]$Name, [string]$Cmd)
  $txt = ($Name + ' ' + $Cmd).ToLowerInvariant()
  # Jamais les securites, la synchronisation, les jeux et la messagerie.
  if ($txt -match 'defender|security|antivirus|antimalware|norton|mcafee|kaspersky|avast|avg |bitdefender|eset|malwarebytes|onedrive|teams|steam|discord|spotify|securityhealth|rtkaud|realtek|synaptics|touchpad|graphics|radeon|nvidia') { return $false }
  if ($txt -match 'updater|auto[- ]?update|software update|update checker|updatechecker|update schedul|update task|updatesched|update\.exe|jusched|sunjavaupdatesched|adobearm|acrobat assistant|quicktime task|ituneshelper|ccleaner monitoring') { return $true }
  return $false
}

$startupTotal = 0; $startupEnabled = 0; $startupCandEnabled = 0
$startupCandidates = New-Object System.Collections.ArrayList
$startupApps = New-Object System.Collections.ArrayList
$protectedPattern = 'defender|securityhealth|antivirus|antimalware|norton|mcafee|kaspersky|avast|avg |bitdefender|eset|malwarebytes'
try {
  foreach ($e in @(Get-StartupList)) {
    $startupTotal++
    if ($e.enabled) { $startupEnabled++ }
    $isProtected = (([string]$e.name + ' ' + [string]$e.cmd).ToLowerInvariant() -match $protectedPattern)
    [void]$startupApps.Add([ordered]@{ scope = [string]$e.scope; name = [string]$e.name; enabled = [bool]$e.enabled; protected = [bool]$isProtected })
    if (Test-StartupCandidate -Name $e.name -Cmd $e.cmd) {
      [void]$startupCandidates.Add([ordered]@{ name = [string]$e.name; source = [string]$e.source })
      if ($e.enabled) { $startupCandEnabled++ }
    }
  }
} catch {}
try {
  if ($startupCandidates.Count -eq 0) { $tw['startup'] = 'na' }
  elseif ($startupCandEnabled -eq 0) { $tw['startup'] = 'on' }
  elseif ($startupCandEnabled -eq $startupCandidates.Count) { $tw['startup'] = 'off' }
  else { $tw['startup'] = 'partial' }
} catch { $tw['startup'] = 'na' }

Mark 'startup'
# --- Reglages en option ---------------------------------------------------------
# Performance sur secteur : preference d'energie du processeur (0 = performance).
# Les deux dernieres valeurs hexadecimales de powercfg /qh sont secteur puis batterie.
try {
  $r = Get-ProcessOutput -FilePath (Join-Path $env:SystemRoot 'System32\powercfg.exe') -Arguments '/qh SCHEME_CURRENT 54533251-82be-4824-96c1-47b60b740d00 36687f9e-e3a5-4dbf-b1dc-15eb381c6863'
  $hex = [regex]::Matches([string]$r.out, '0x[0-9a-fA-F]{8}')
  if ($r.code -ne 0 -or $hex.Count -lt 2) { $tw['acperf'] = 'na' }
  elseif ([Convert]::ToInt64($hex[$hex.Count - 2].Value, 16) -eq 0) { $tw['acperf'] = 'on' }
  else { $tw['acperf'] = 'off' }
} catch { $tw['acperf'] = 'na' }

# Enregistrement de jeu en arriere-plan : absent = deja coupe par defaut.
try {
  $rec = Get-RegVal 'HKCU:\Software\Microsoft\Windows\CurrentVersion\GameDVR' 'HistoricalCaptureEnabled'
  if ($null -eq $rec) { $tw['gamerec'] = 'na' }
  elseif ([int]$rec -eq 0) { $tw['gamerec'] = 'on' }
  else { $tw['gamerec'] = 'off' }
} catch { $tw['gamerec'] = 'na' }

# Notifications de Windows : absent = affichees.
try {
  if (Reg-IsInt (Get-RegVal 'HKCU:\Software\Microsoft\Windows\CurrentVersion\PushNotifications' 'ToastEnabled') 0) { $tw['notifications'] = 'on' } else { $tw['notifications'] = 'off' }
} catch { $tw['notifications'] = 'off' }

Mark 'options'
# --- Pratiques deconseillees (lecture seule) ------------------------------------
# Chaque valeur passe a $true seulement si le probleme est certain.
$risks = [ordered]@{ hibernateOff = $false; updatesOff = $false; antivirusOff = $false; firewallOff = $false; uacOff = $false; pagefileOff = $false }
$hasBattery = [bool]$Laptop
try {
  if (-not $Quick) { $hasBattery = (@(Get-CimInstance Win32_Battery -Property DeviceID -ErrorAction Stop).Count -gt 0) }
  if ($hasBattery -and (Reg-IsInt (Get-RegVal 'HKLM:\SYSTEM\CurrentControlSet\Control\Power' 'HibernateEnabled') 0)) { $risks.hibernateOff = $true }
} catch {}
try {
  if (Reg-IsInt (Get-RegVal 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate\AU' 'NoAutoUpdate') 1) { $risks.updatesOff = $true }
  if (Reg-IsInt (Get-RegVal 'HKLM:\SYSTEM\CurrentControlSet\Services\wuauserv' 'Start') 4) { $risks.updatesOff = $true }
} catch {}
try {
  $av = @(Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName AntiVirusProduct -ErrorAction Stop)
  $avOn = @($av | Where-Object { ([int64]$_.productState -band 0x1000) -ne 0 })
  if ($av.Count -gt 0 -and $avOn.Count -eq 0) { $risks.antivirusOff = $true }
} catch {}
try {
  $fwOther = @(Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName FirewallProduct -ErrorAction SilentlyContinue)
  $fwKey = 'HKLM:\SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy'
  if ($fwOther.Count -eq 0 -and ((Reg-IsInt (Get-RegVal "$fwKey\StandardProfile" 'EnableFirewall') 0) -or (Reg-IsInt (Get-RegVal "$fwKey\PublicProfile" 'EnableFirewall') 0))) { $risks.firewallOff = $true }
} catch {}
try {
  if (Reg-IsInt (Get-RegVal 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' 'EnableLUA') 0) { $risks.uacOff = $true }
} catch {}
try {
  # Liste vide = aucune memoire virtuelle. "?:\pagefile.sys" = geree par Windows.
  $paging = Get-RegVal 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management' 'PagingFiles'
  if ($null -ne $paging -and @($paging | Where-Object { ([string]$_).Trim() }).Count -eq 0) { $risks.pagefileOff = $true }
} catch {}

Mark 'risks'
# --- Mise a jour de Windows en cours d'installation ? --------------------------
$updateBusy = $false
try { $updateBusy = [bool](New-Object -ComObject Microsoft.Update.Session).CreateUpdateInstaller().IsBusy } catch {}

Mark 'updates'
# --- Alimentation et chaleur ----------------------------------------------------
$powerPlanHigh = $false; $powerOverlayHigh = $false; $tempC = $null; $throttled = $false
try {
  $kSchemes = 'HKLM:\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes'
  $active = ([string](Get-RegVal $kSchemes 'ActivePowerScheme')).ToLowerInvariant()
  # Performances elevees, Performances optimales.
  if ($active -eq '8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c' -or $active -eq 'e9a42b02-d5df-448d-aa00-03f14749eb61') { $powerPlanHigh = $true }
  $overlay = ([string](Get-RegVal $kSchemes 'ActiveOverlayAcPowerScheme')).ToLowerInvariant()
  if ($overlay -eq 'ded574b5-45a0-4f42-8737-46345c09c238') { $powerOverlayHigh = $true }
} catch {}
try {
  foreach ($z in @(Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation -ErrorAction Stop)) {
    $deg = [double]$z.HighPrecisionTemperature / 10 - 273.15
    if ($deg -gt 10 -and $deg -lt 125 -and ($null -eq $tempC -or $deg -gt $tempC)) { $tempC = [Math]::Round($deg) }
    $limit = [int]$z.PercentPassiveLimit
    if ($limit -gt 0 -and $limit -lt 100) { $throttled = $true }
  }
} catch {}

Mark 'heat'
# --- Carte graphique, BIOS, Visual C++ ----------------------------------------
$gpuName = ''; $gpuVendor = 'none'; $gpuDriverVersion = ''; $gpuDriverDate = ''
$biosMfr = ''; $biosVer = ''; $biosDate = ''
if (-not $Quick) {
try {
  $gpus = @(Get-CimInstance Win32_VideoController -Property Name, DriverVersion, DriverDate -ErrorAction Stop | Where-Object { $_.Name })
  $pick = $gpus | Where-Object { $_.Name -notmatch 'Basic Display|Remote|Virtual' } | Sort-Object {
    if ($_.Name -match 'NVIDIA') { 0 } elseif ($_.Name -match 'AMD|Radeon') { 1 } elseif ($_.Name -match 'Intel') { 2 } else { 3 }
  } | Select-Object -First 1
  if (-not $pick) { $pick = $gpus | Select-Object -First 1 }
  if ($pick) {
    $gpuName = ([string]$pick.Name).Trim()
    $lower = $gpuName.ToLower()
    if ($lower -match 'nvidia') { $gpuVendor = 'nvidia' }
    elseif ($lower -match 'amd|radeon') { $gpuVendor = 'amd' }
    elseif ($lower -match 'intel') { $gpuVendor = 'intel' }
    else { $gpuVendor = 'other' }
    $gpuDriverVersion = ([string]$pick.DriverVersion).Trim()
    try { $gpuDriverDate = ([datetime]$pick.DriverDate).ToString('yyyy-MM-dd') } catch {}
  }
} catch {}
try {
  $b = Get-CimInstance Win32_BIOS -Property Manufacturer, SMBIOSBIOSVersion, ReleaseDate -ErrorAction Stop
  $biosMfr = ([string]$b.Manufacturer).Trim()
  $biosVer = ([string]$b.SMBIOSBIOSVersion).Trim()
  try { $biosDate = ([datetime]$b.ReleaseDate).ToString('yyyy-MM-dd') } catch {}
} catch {}
}

$vcX64 = $null; $vcX86 = $null
try {
  $k = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
  if ($k -and ([int]$k.Installed -eq 1)) { $vcX64 = [string]$k.Version }
} catch {}
if (-not $vcX64) {
  try {
    $k = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
    if ($k -and ([int]$k.Installed -eq 1)) { $vcX64 = [string]$k.Version }
  } catch {}
}
try {
  $k = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x86' -ErrorAction SilentlyContinue
  if ($k -and ([int]$k.Installed -eq 1)) { $vcX86 = [string]$k.Version }
} catch {}
if (-not $vcX86) {
  try {
    $k = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x86' -ErrorAction SilentlyContinue
    if ($k -and ([int]$k.Installed -eq 1)) { $vcX86 = [string]$k.Version }
  } catch {}
}

# --- Memoire : installee, visible par Windows, reservee a la puce graphique ------
$ramPhysical = [int64]0; $gpuMemory = [int64]0
if (-not $Quick) {
try {
  foreach ($stick in @(Get-CimInstance Win32_PhysicalMemory -Property Capacity -ErrorAction Stop)) { $ramPhysical += [int64]$stick.Capacity }
} catch {}
try {
  # AdapterRAM est limite a 4 Go : la valeur du pilote est plus fiable.
  foreach ($gk in @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}' -ErrorAction SilentlyContinue)) {
    if ([string]$gk.GetValue('DriverDesc') -ne $gpuName) { continue }
    $qw = $gk.GetValue('HardwareInformation.qwMemorySize')
    if ($null -ne $qw) { $gpuMemory = [Math]::Max($gpuMemory, [int64]$qw) }
  }
  if ($gpuMemory -le 0) {
    $vc = Get-CimInstance Win32_VideoController -Property Name, AdapterRAM -ErrorAction Stop | Where-Object { ([string]$_.Name).Trim() -eq $gpuName } | Select-Object -First 1
    if ($vc -and $vc.AdapterRAM) { $gpuMemory = [int64]$vc.AdapterRAM }
  }
} catch {}
}
Mark 'parts'

$result = [ordered]@{
  isAdmin = [bool]$isAdmin
  os = [ordered]@{ caption = $osCaption; displayVersion = $osDisplay; build = $osBuild }
  device = [ordered]@{
    manufacturer = $manufacturer
    model = $model
    cpu = $cpuName
    cores = $cpuCores
    threads = $cpuThreads
    ramTotalBytes = $ramTotal
    ramPhysicalBytes = $ramPhysical
    gpuMemoryBytes = $gpuMemory
  }
  disk = [ordered]@{
    drive = $sysDrive
    totalBytes = $diskTotal
    freeBytes = $diskFree
    usedBytes = $diskUsed
    fileSystem = $diskFs
  }
  compact = [ordered]@{ state = $compactState; rawCode = $compactCode }
  storageSense = [ordered]@{ enabled = $storageSenseEnabled }
  trim = [ordered]@{ enabled = $trimEnabled; ntfs = $trimNtfs; refs = $trimRefs }
  gpu = [ordered]@{ name = $gpuName; vendor = $gpuVendor; driverVersion = $gpuDriverVersion; driverDate = $gpuDriverDate }
  bios = [ordered]@{ manufacturer = $biosMfr; version = $biosVer; date = $biosDate }
  vcredist = [ordered]@{ x64 = $vcX64; x86 = $vcX86 }
  tweaks = $tw
  startup = [ordered]@{
    total = $startupTotal
    enabled = $startupEnabled
    candidates = @($startupCandidates)
    apps = @($startupApps)
    candidatesEnabled = $startupCandEnabled
  }
  risks = $risks
  battery = [bool]$hasBattery
  updateBusy = $updateBusy
  widgetsPolicy = [bool]$widgetsPolicy
  power = [ordered]@{ planHigh = $powerPlanHigh; overlayHigh = $powerOverlayHigh; temperature = $tempC; throttled = $throttled }
  warnings = @($warnings)
  quick = [bool]$Quick
  marks = $marks
}

$json = $result | ConvertTo-Json -Depth 6 -Compress
$bytes = $utf8.GetBytes($json)
$stream = [Console]::OpenStandardOutput()
$stream.Write($bytes, 0, $bytes.Length)
$stream.Flush()
