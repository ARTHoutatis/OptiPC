# OptiPC - elevated maintenance helper. Runs with administrator rights.
# Reads a plan JSON file, executes whitelisted tasks, writes JSONL log + final result JSON.
# ASCII-only file (Windows PowerShell 5.1 reads BOM-less files as ANSI).
param([Parameter(Mandatory = $true)][string]$PlanPath)

# Administrator rights: only the modules that come with Windows, never those of the user or of PowerShell 7.
$env:PSModulePath = Join-Path $PSHOME 'Modules'

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object System.Text.UTF8Encoding($false)

$plan = $null
try {
  $planText = [IO.File]::ReadAllText($PlanPath, $utf8)
  $plan = $planText | ConvertFrom-Json
} catch { exit 2 }

$workDir = Split-Path -Parent $PlanPath
$safeToken = [string]$plan.token
if ($safeToken -notmatch '^[a-f0-9]{8,32}$') { exit 3 }
# Log and result files are always written next to the plan file: never trust paths from the plan.
$logPath = Join-Path $workDir ("log-" + $safeToken + ".jsonl")
$resultPath = Join-Path $workDir ("result-" + $safeToken + ".json")
$results = New-Object System.Collections.ArrayList
$sysDrive = [string]$env:SystemDrive
if (-not $sysDrive) { $sysDrive = 'C:' }
$winDir = [string]$env:SystemRoot
$progData = [string]$env:ProgramData

function Write-Log {
  param($Entry)
  try {
    $line = ($Entry | ConvertTo-Json -Compress -Depth 4)
    [IO.File]::AppendAllText($logPath, $line + "`n", $utf8)
  } catch {}
}

# First log line: tells OptiPC the helper started correctly with a valid plan.
Write-Log @{ status = 'boot' }

function New-Counter { return @{ freed = [int64]0; files = 0; failed = 0 } }

function Get-FreeBytes {
  try {
    $di = New-Object IO.DriveInfo($sysDrive)
    return [int64]$di.AvailableFreeSpace
  } catch { return [int64]0 }
}

# --- Safe deletion (never follows reparse points) ------------------------------
function Remove-Link {
  param([string]$Path, $Counter)
  try {
    $attr = [IO.File]::GetAttributes($Path)
    if (($attr -band [IO.FileAttributes]::Directory) -ne 0) {
      [IO.Directory]::Delete($Path, $false)
    } else {
      [IO.File]::Delete($Path)
    }
  } catch { $Counter.failed++ }
}

function Remove-SingleFile {
  param([string]$Path, $Counter)
  try {
    if (-not [IO.File]::Exists($Path)) { return }
    $attr = [IO.File]::GetAttributes($Path)
    if (($attr -band [IO.FileAttributes]::ReparsePoint) -ne 0) { Remove-Link -Path $Path -Counter $Counter; return }
    $fi = New-Object IO.FileInfo($Path)
    $len = [int64]$fi.Length
    [IO.File]::Delete($Path)
    $Counter.freed += $len
    $Counter.files++
  } catch { $Counter.failed++ }
}

function Remove-Tree {
  param([string]$Path, $Counter)
  $attr = $null
  try { $attr = [IO.File]::GetAttributes($Path) } catch { return }
  if (($attr -band [IO.FileAttributes]::ReparsePoint) -ne 0) { Remove-Link -Path $Path -Counter $Counter; return }
  if (($attr -band [IO.FileAttributes]::Directory) -ne 0) {
    $children = @()
    try { $children = @([IO.Directory]::GetFileSystemEntries($Path)) } catch { $Counter.failed++; return }
    foreach ($child in $children) { Remove-Tree -Path $child -Counter $Counter }
    try { [IO.Directory]::Delete($Path, $false) } catch { $Counter.failed++ }
  } else {
    Remove-SingleFile -Path $Path -Counter $Counter
  }
}

function Clear-FolderContents {
  param([string]$Dir, $Counter)
  try {
    if (-not [IO.Directory]::Exists($Dir)) { return }
    $children = @([IO.Directory]::GetFileSystemEntries($Dir))
    foreach ($child in $children) { Remove-Tree -Path $child -Counter $Counter }
  } catch { $Counter.failed++ }
}

# --- Processes -----------------------------------------------------------------
function Invoke-Native {
  param([string]$FilePath, [string]$Arguments, [string]$Task, [int]$EstimatedSeconds = 0)
  $outFile = Join-Path $workDir ("task-" + $Task + "-out.txt")
  $errFile = Join-Path $workDir ("task-" + $Task + "-err.txt")
  $code = -1
  try {
    if ($outFile -and (Test-Path -LiteralPath $outFile)) { Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue }
    if ($errFile -and (Test-Path -LiteralPath $errFile)) { Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue }
    $p = Start-Process -FilePath $FilePath -ArgumentList $Arguments -PassThru -WindowStyle Hidden -RedirectStandardOutput $outFile -RedirectStandardError $errFile -ErrorAction Stop
    # Cache the process handle now: without it, ExitCode can be empty after exit when output is redirected.
    try { $null = $p.Handle } catch {}
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $lastEmit = -10
    while (-not $p.HasExited) {
      $elapsed = [int]$sw.Elapsed.TotalSeconds
      if (($elapsed - $lastEmit) -ge 2) {
        $lastEmit = $elapsed
        $pct = -1
        if ($EstimatedSeconds -gt 0) {
          $pct = [int](100 * $sw.Elapsed.TotalSeconds / $EstimatedSeconds)
          if ($pct -gt 95) { $pct = 95 }
        }
        Write-Log @{ task = $Task; status = 'progress'; elapsed = $elapsed; percent = $pct }
      }
      Start-Sleep -Milliseconds 300
      try { $p.Refresh() } catch {}
      if ($sw.Elapsed.TotalSeconds -gt 2400) {
        try { if (-not $p.HasExited) { $p.Kill() } } catch {}
        break
      }
    }
    try { $p.WaitForExit(5000) | Out-Null } catch {}
    try { $code = [int]$p.ExitCode } catch { $code = -1 }
  } catch {
    $code = -1
  }
  try { if (Test-Path -LiteralPath $outFile) { Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue } } catch {}
  try { if (Test-Path -LiteralPath $errFile) { Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue } } catch {}
  return $code
}

# --- Services (Windows Update / BITS / Delivery Optimization) -------------------
$svcNames = @('wuauserv', 'bits', 'dosvc')
$svcWasRunning = @{}

function Stop-UpdateServices {
  foreach ($name in $svcNames) {
    try {
      $svc = Get-Service -Name $name -ErrorAction SilentlyContinue
      if ($svc -and $svc.Status -eq 'Running') {
        $svcWasRunning[$name] = $true
        try { Stop-Service -Name $name -Force -ErrorAction SilentlyContinue } catch {}
      }
    } catch {}
  }
  Start-Sleep -Milliseconds 400
}

function Restore-UpdateServices {
  foreach ($name in $svcWasRunning.Keys) {
    try { Start-Service -Name $name -ErrorAction SilentlyContinue } catch {}
  }
}

# --- Tasks ---------------------------------------------------------------------
function Invoke-CleanTask {
  param([string]$TaskId, [string[]]$Dirs, [string[]]$Patterns, [string[]]$Files)
  Write-Log @{ task = $TaskId; status = 'start' }
  $counter = New-Counter
  foreach ($dir in $Dirs) {
    if ($dir) {
      if ($dir -like '*\SoftwareDistribution\*' -or $dir -like '*\Network\Downloader' -or $dir -like '*\DeliveryOptimization*') { Stop-UpdateServices }
      Clear-FolderContents -Dir $dir -Counter $counter
    }
  }
  foreach ($pf in $Patterns) {
    $dir = Split-Path -Parent $pf
    $pattern = Split-Path -Leaf $pf
    try {
      if ([IO.Directory]::Exists($dir)) {
        $found = @([IO.Directory]::GetFiles($dir, $pattern))
        foreach ($f in $found) { Remove-SingleFile -Path $f -Counter $counter }
      }
    } catch { $counter.failed++ }
  }
  foreach ($f in $Files) {
    if ($f) { Remove-SingleFile -Path $f -Counter $counter }
  }
  $freed = [int64]$counter.freed
  Write-Log @{ task = $TaskId; status = 'done'; freedBytes = $freed; files = [int]$counter.files; failed = [int]$counter.failed }
  return @{ task = $TaskId; ok = $true; freedBytes = $freed; files = [int]$counter.files; failed = [int]$counter.failed; message = $null; code = 0 }
}

function Invoke-CompactOs {
  param([string]$TaskId, [string]$Mode, [int]$EstimatedSeconds)
  Write-Log @{ task = $TaskId; status = 'start' }
  $before = Get-FreeBytes
  $compact = Join-Path $winDir 'System32\compact.exe'
  $code = Invoke-Native -FilePath $compact -Arguments ("/compactos:" + $Mode) -Task $TaskId -EstimatedSeconds $EstimatedSeconds
  $after = Get-FreeBytes
  $delta = $after - $before
  if ($Mode -eq 'never') { $delta = [int64]0 }
  if ($delta -lt 0) { $delta = [int64]0 }
  $ok = ($code -eq 0 -or $code -eq 3010)
  Write-Log @{ task = $TaskId; status = $(if ($ok) { 'done' } else { 'error' }); freedBytes = $delta; code = $code }
  return @{ task = $TaskId; ok = $ok; freedBytes = $delta; files = $null; failed = $null; code = $code; message = $(if ($ok) { $null } else { "compact.exe a renvoye le code $code." }) }
}

# Removes NTFS compression from the whole system drive.
function Invoke-UncompressDrive {
  $taskId = 'uncompress-drive'
  $limitSeconds = 9900
  $minFree = [int64]4GB
  Write-Log @{ task = $taskId; status = 'start' }
  $res = @{ task = $taskId; ok = $false; freedBytes = [int64]0; files = $null; failed = $null; code = -1; message = $null }
  try {
    $di = New-Object IO.DriveInfo($sysDrive)
    $used = [int64]$di.TotalSize - [int64]$di.AvailableFreeSpace
    if ([int64]$di.AvailableFreeSpace -lt ([int64]($used * 0.3) + $minFree)) { $res.message = 'space'; return $res }
  } catch { $res.message = 'space'; return $res }
  # Keep the PC awake while files are rewritten.
  try {
    Add-Type -Namespace OptiPcNative -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);'
    [void][OptiPcNative.Power]::SetThreadExecutionState([uint32]2147483649)
  } catch {}
  $stopped = $null
  try {
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = Join-Path $winDir 'System32\compact.exe'
    $psi.Arguments = '/u /s:' + $sysDrive + '\ /a /i /q'
    $psi.UseShellExecute = $true
    $psi.WindowStyle = 'Hidden'
    $p = [Diagnostics.Process]::Start($psi)
    try { $p.PriorityClass = 'BelowNormal' } catch {}
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while (-not $p.WaitForExit(2000)) {
      Write-Log @{ task = $taskId; status = 'progress'; elapsed = [int]$sw.Elapsed.TotalSeconds; percent = -1 }
      if ((Get-FreeBytes) -lt $minFree) { $stopped = 'space' }
      elseif ($sw.Elapsed.TotalSeconds -gt $limitSeconds) { $stopped = 'time' }
      if ($stopped) { try { $p.Kill() } catch {}; break }
    }
    if (-not $stopped) { $res.code = [int]$p.ExitCode }
  } catch { $res.message = [string]$_.Exception.Message }
  try { [void][OptiPcNative.Power]::SetThreadExecutionState([uint32]2147483648) } catch {}
  # Files in use can be skipped, so the drive attribute decides, not the exit code.
  $still = $true
  try { $still = (([IO.File]::GetAttributes($sysDrive + '\') -band [IO.FileAttributes]::Compressed) -ne 0) } catch {}
  if ($stopped) { $res.message = $stopped }
  $res.ok = ((-not $stopped) -and (-not $still))
  Write-Log @{ task = $taskId; status = $(if ($res.ok) { 'done' } else { 'error' }); code = $res.code }
  return $res
}

function Test-MicrosoftSignature {
  param([string]$Path)
  try {
    $sig = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
    return ([string]$sig.Status -eq 'Valid' -and [string]$sig.SignerCertificate.Subject -match '(^|, )O=Microsoft Corporation(,|$)')
  } catch { return $false }
}

function Invoke-VcRedist {
  $taskId = 'install-vcredist'
  Write-Log @{ task = $taskId; status = 'start' }
  $curl = Join-Path $winDir 'System32\curl.exe'
  if (-not (Test-Path -LiteralPath $curl)) { $curl = 'curl.exe' }
  $items = @(
    @('https://aka.ms/vc14/vc_redist.x64.exe', 'vc_redist.x64.exe'),
    @('https://aka.ms/vc14/vc_redist.x86.exe', 'vc_redist.x86.exe')
  )
  $okCount = 0
  $lastCode = 0
  $needReboot = $false
  foreach ($it in $items) {
    $dest = Join-Path $workDir $it[1]
    try { if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue } } catch {}
    Write-Log @{ task = $taskId; status = 'progress'; elapsed = 0; percent = 10 }
    $code = Invoke-Native -FilePath $curl -Arguments ("-L -s -S --fail --retry 2 --max-time 300 -o `"" + $dest + "`"" + " " + $it[0]) -Task $taskId -EstimatedSeconds 60
    if ($code -ne 0 -or -not (Test-Path -LiteralPath $dest)) {
      $lastCode = $code
      if ($lastCode -eq 0) { $lastCode = -1 }
      continue
    }
    # Runs with administrator rights: only a file really signed by Microsoft is accepted.
    if (-not (Test-MicrosoftSignature $dest)) {
      try { Remove-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue } catch {}
      $lastCode = -2
      continue
    }
    Write-Log @{ task = $taskId; status = 'progress'; elapsed = 1; percent = 55 }
    $code = Invoke-Native -FilePath $dest -Arguments '/install /quiet /norestart' -Task $taskId -EstimatedSeconds 60
    try { Remove-Item -LiteralPath $dest -Force -ErrorAction SilentlyContinue } catch {}
    if ($code -eq 0 -or $code -eq 1638) { $okCount++ }
    elseif ($code -eq 3010) { $okCount++; $needReboot = $true }
    else { $lastCode = $code }
  }
  $ok = ($okCount -gt 0)
  if (-not $ok -and $lastCode -eq 0) { $lastCode = -1 }
  $msg = if ($ok) { $null } else { "Le telechargement ou l'installation a echoue (code $lastCode)." }
  $res = @{ task = $taskId; ok = $ok; freedBytes = [int64]0; files = $null; failed = $null; code = $lastCode; message = $msg }
  if ($ok -and $needReboot) { $res.reboot = $true }
  Write-Log @{ task = $taskId; status = $(if ($ok) { 'done' } else { 'error' }); code = $lastCode }
  return $res
}

function Invoke-Trim {
  $taskId = 'trim-enable'
  Write-Log @{ task = $taskId; status = 'start' }
  $fsutil = Join-Path $winDir 'System32\fsutil.exe'
  $code = Invoke-Native -FilePath $fsutil -Arguments 'behavior set DisableDeleteNotify 0' -Task $taskId
  $ok = ($code -eq 0)
  Write-Log @{ task = $taskId; status = $(if ($ok) { 'done' } else { 'error' }); freedBytes = 0; code = $code }
  return @{ task = $taskId; ok = $ok; freedBytes = [int64]0; files = $null; failed = $null; code = $code; message = $(if ($ok) { $null } else { "fsutil.exe a renvoye le code $code." }) }
}

# --- Native process with captured output (OEM decoding) --------------------------
function Invoke-NativeOut {
  param([string]$FilePath, [string]$Arguments, [string]$Task, [int]$EstimatedSeconds = 0)
  $outFile = Join-Path $workDir ("task-" + $Task + "-out.txt")
  $errFile = Join-Path $workDir ("task-" + $Task + "-err.txt")
  $code = -1
  try {
    if (Test-Path -LiteralPath $outFile) { Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath $errFile) { Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue }
    $p = Start-Process -FilePath $FilePath -ArgumentList $Arguments -PassThru -WindowStyle Hidden -RedirectStandardOutput $outFile -RedirectStandardError $errFile -ErrorAction Stop
    try { $null = $p.Handle } catch {}
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $lastEmit = -10
    while (-not $p.HasExited) {
      $elapsed = [int]$sw.Elapsed.TotalSeconds
      if ($elapsed -ge 2 -and ($elapsed - $lastEmit) -ge 2) {
        $lastEmit = $elapsed
        $pct = -1
        if ($EstimatedSeconds -gt 0) {
          $pct = [int](100 * $sw.Elapsed.TotalSeconds / $EstimatedSeconds)
          if ($pct -gt 95) { $pct = 95 }
        }
        Write-Log @{ task = $Task; status = 'progress'; elapsed = $elapsed; percent = $pct }
      }
      Start-Sleep -Milliseconds 300
      try { $p.Refresh() } catch {}
      if ($sw.Elapsed.TotalSeconds -gt 2400) {
        try { if (-not $p.HasExited) { $p.Kill() } } catch {}
        break
      }
    }
    try { $p.WaitForExit(5000) | Out-Null } catch {}
    try { $code = [int]$p.ExitCode } catch { $code = -1 }
  } catch {
    $code = -1
  }
  $text = ''
  try {
    $enc = [Text.Encoding]::Default
    try {
      $cp = [Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage
      $enc = [Text.Encoding]::GetEncoding($cp)
    } catch {}
    if (Test-Path -LiteralPath $outFile) { $text += [IO.File]::ReadAllText($outFile, $enc) }
    if (Test-Path -LiteralPath $errFile) { $text += "`n" + [IO.File]::ReadAllText($errFile, $enc) }
  } catch {}
  try { if (Test-Path -LiteralPath $outFile) { Remove-Item -LiteralPath $outFile -Force -ErrorAction SilentlyContinue } } catch {}
  try { if (Test-Path -LiteralPath $errFile) { Remove-Item -LiteralPath $errFile -Force -ErrorAction SilentlyContinue } } catch {}
  return @{ code = $code; out = $text }
}

# --- Maintenance tasks ---------------------------------------------------------
function Invoke-CheckDisk {
  $taskId = 'check-disk'
  Write-Log @{ task = $taskId; status = 'start' }
  $smartOk = $null
  $media = ''
  $wear = $null
  $temp = $null
  try {
    $all = @(Get-PhysicalDisk -ErrorAction SilentlyContinue)
    $pick = $all | Where-Object { $_.BusType -ne 'USB' -and [string]$_.MediaType -ne 'Unspecified' } | Sort-Object DeviceId | Select-Object -First 1
    if (-not $pick) { $pick = $all | Where-Object { $_.BusType -ne 'USB' } | Select-Object -First 1 }
    if (-not $pick) { $pick = $all | Select-Object -First 1 }
    if ($pick) {
      $smartOk = ([string]$pick.HealthStatus -eq 'Healthy')
      $media = [string]$pick.MediaType
      try {
        $rc = $pick | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue
        if ($rc) {
          if ($null -ne $rc.Wear -and [int]$rc.Wear -ge 0) { $wear = [int]$rc.Wear }
          if ($null -ne $rc.Temperature -and [int]$rc.Temperature -gt 0) { $temp = [int]$rc.Temperature }
        }
      } catch {}
    }
  } catch {}
  $chk = Join-Path $winDir 'System32\chkdsk.exe'
  $res = Invoke-NativeOut -FilePath $chk -Arguments ($sysDrive + ' /scan /perf') -Task $taskId -EstimatedSeconds 240
  $code = [int]$res.code
  $chkOk = ($code -eq 0 -or $code -eq 1)
  $ok = ($smartOk -ne $false) -and $chkOk
  $msg = $null
  if (-not $ok) { $msg = "chkdsk a renvoye le code $code." }
  $out = @{ task = $taskId; ok = $ok; freedBytes = [int64]0; files = $null; failed = $null; code = $code; message = $msg; chkdskCode = $code }
  if ($null -ne $smartOk) { $out.smartOk = $smartOk }
  if ($media) { $out.mediaType = $media }
  if ($null -ne $wear) { $out.wear = $wear }
  if ($null -ne $temp) { $out.temperature = $temp }
  Write-Log @{ task = $taskId; status = $(if ($ok) { 'done' } else { 'error' }); code = $code; smartOk = $smartOk }
  return $out
}

# --- Tweaks (same settings as OptiWindows) -------------------------------------
$regAppPrivacy = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\AppPrivacy'
$regSearch = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\Windows Search'
$regCopilot = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsCopilot'
$regAI = 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\WindowsAI'

function Test-RegValue {
  param([string]$KeyPath, [string]$Name)
  try {
    $item = Get-ItemProperty -LiteralPath $KeyPath -Name $Name -ErrorAction Stop
    if ($null -ne $item.$Name) { return $true }
  } catch {}
  return $false
}

function Set-RegDword {
  param([string]$KeyPath, [string]$Name, [int]$Value)
  try {
    if (-not (Test-Path -LiteralPath $KeyPath)) { New-Item -Path $KeyPath -Force -ErrorAction Stop | Out-Null }
    New-ItemProperty -LiteralPath $KeyPath -Name $Name -Value $Value -PropertyType DWord -Force -ErrorAction Stop | Out-Null
    return $true
  } catch { return $false }
}

function Remove-RegValue {
  param([string]$KeyPath, [string]$Name)
  try {
    if (-not (Test-RegValue -KeyPath $KeyPath -Name $Name)) { return $true }
    Remove-ItemProperty -LiteralPath $KeyPath -Name $Name -Force -ErrorAction Stop
    if (-not (Test-RegValue -KeyPath $KeyPath -Name $Name)) { return $true }
    return $false
  } catch { return $false }
}

# --- Startup apps helpers ------------------------------------------------------
function Get-StartupApprovedState {
  param([string]$ApprovedPath, [string]$Name)
  try {
    $ap = (Get-ItemProperty -LiteralPath $ApprovedPath -Name $Name -ErrorAction Stop).$Name
    if ($ap -is [byte[]] -and $ap.Length -ge 1) {
      if (([int]$ap[0] % 2) -eq 1) { return 'disabled' }
      return 'enabled'
    }
  } catch {}
  return $null
}

function Set-StartupApproved {
  param([string]$KeyPath, [string]$Name, [bool]$Disable)
  try {
    if (-not (Test-Path -LiteralPath $KeyPath)) { New-Item -Path $KeyPath -Force -ErrorAction Stop | Out-Null }
    [byte[]]$bytes = @(2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    if ($Disable) { [byte[]]$bytes = @(3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) }
    New-ItemProperty -LiteralPath $KeyPath -Name $Name -Value $bytes -PropertyType Binary -Force -ErrorAction Stop | Out-Null
    return $true
  } catch { return $false }
}

function Get-StartupEntries {
  $list = New-Object System.Collections.ArrayList
  $runDefs = @(
    @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Run', 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'),
    @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'),
    @('HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Run', 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32')
  )
  foreach ($rd in $runDefs) {
    $props = $null
    try { $props = Get-ItemProperty -LiteralPath $rd[0] -ErrorAction Stop } catch {}
    if (-not $props) { continue }
    foreach ($p in $props.PSObject.Properties) {
      if ($p.Name -like 'PS*') { continue }
      [void]$list.Add(@{ name = [string]$p.Name; cmd = [string]$p.Value; approved = $rd[1] })
    }
  }
  $folders = @(
    @((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'), 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder'),
    @((Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs\Startup'), 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder')
  )
  foreach ($fd in $folders) {
    try {
      if (-not [IO.Directory]::Exists($fd[0])) { continue }
      foreach ($f in [IO.Directory]::GetFiles($fd[0])) {
        $nm = [IO.Path]::GetFileName($f)
        if ($nm -ieq 'desktop.ini') { continue }
        [void]$list.Add(@{ name = $nm; cmd = $f; approved = $fd[1] })
      }
    } catch {}
  }
  return $list
}

function Test-StartupCandidate {
  param([string]$Name, [string]$Cmd)
  $txt = ($Name + ' ' + $Cmd).ToLowerInvariant()
  if ($txt -match 'defender|security|antivirus|antimalware|norton|mcafee|kaspersky|avast|avg |bitdefender|eset|malwarebytes|onedrive|teams|steam|discord|spotify|securityhealth|rtkaud|realtek|synaptics|touchpad|graphics|radeon|nvidia') { return $false }
  if ($txt -match 'updater|auto[- ]?update|software update|update checker|updatechecker|update schedul|update task|updatesched|update\.exe|jusched|sunjavaupdatesched|adobearm|acrobat assistant|quicktime task|ituneshelper|ccleaner monitoring') { return $true }
  return $false
}

$startupMarkerDir = Join-Path $progData 'OptiPC'
$startupMarkerFile = Join-Path $startupMarkerDir 'startup-disabled.txt'

# Liste des entrees desactivees par OptiPC (pour ne reactiver qu'elles a l'annulation).
function Get-OptiPcDisabledStartup {
  $list = @()
  try {
    if ([IO.File]::Exists($startupMarkerFile)) {
      $list = @([IO.File]::ReadAllLines($startupMarkerFile) | Where-Object { $_ -and ($_.IndexOf('|') -gt 0) })
    }
  } catch {}
  return $list
}

function Save-OptiPcDisabledStartup {
  param($Entries)
  try {
    if (-not [IO.Directory]::Exists($startupMarkerDir)) { [void][IO.Directory]::CreateDirectory($startupMarkerDir) }
    [IO.File]::WriteAllLines($startupMarkerFile, [string[]]@($Entries))
    return $true
  } catch { return $false }
}

function Invoke-Tweak {
  param([string]$Id, [bool]$On)
  $failed = $false
  $code = 0
  $msg = $null
  $needReboot = $false
  switch ($Id) {
    'background' {
      if ($On) { if (-not (Set-RegDword -KeyPath $regAppPrivacy -Name 'LetAppsRunInBackground' -Value 2)) { $failed = $true } }
      else { if (-not (Remove-RegValue -KeyPath $regAppPrivacy -Name 'LetAppsRunInBackground')) { $failed = $true } }
    }
    'searchweb' {
      $vals = @(
        @('DisableWebSearch', 1), @('ConnectedSearchUseWeb', 0), @('AllowCortana', 0),
        @('EnableDynamicContentInWSB', 0), @('AllowSearchHighlights', 0)
      )
      foreach ($v in $vals) {
        if ($On) { if (-not (Set-RegDword -KeyPath $regSearch -Name $v[0] -Value $v[1])) { $failed = $true } }
        else { if (-not (Remove-RegValue -KeyPath $regSearch -Name $v[0])) { $failed = $true } }
      }
    }
    'widgets' {
      $kDsh = 'HKLM:\SOFTWARE\Policies\Microsoft\Dsh'
      if ($On) {
        if (-not (Set-RegDword -KeyPath $kDsh -Name 'AllowNewsAndInterests' -Value 0)) { $failed = $true }
        else { Get-Process -Name 'Widgets', 'WidgetService' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue }
      } elseif (-not (Remove-RegValue -KeyPath $kDsh -Name 'AllowNewsAndInterests')) { $failed = $true }
    }
    'edgebg' {
      $kEdge = 'HKLM:\SOFTWARE\Policies\Microsoft\Edge'
      foreach ($n in @('StartupBoostEnabled', 'BackgroundModeEnabled')) {
        if ($On) { if (-not (Set-RegDword -KeyPath $kEdge -Name $n -Value 0)) { $failed = $true } }
        elseif (-not (Remove-RegValue -KeyPath $kEdge -Name $n)) { $failed = $true }
      }
    }
    'indexing' {
      $scExe = Join-Path $winDir 'System32\sc.exe'
      if ($On) {
        if ((Invoke-Native -FilePath $scExe -Arguments 'config WSearch start= disabled' -Task $Id) -ne 0) { $failed = $true }
        else { try { Stop-Service -Name 'WSearch' -Force -ErrorAction Stop } catch {} }
      } else {
        # Also undo the "allow indexing" box of the drive when it was cleared by hand.
        $noIndex = [IO.FileAttributes]::NotContentIndexed
        try {
          $rootDir = New-Object IO.DirectoryInfo($sysDrive + '\')
          if (($rootDir.Attributes -band $noIndex) -ne 0) { $rootDir.Attributes = ($rootDir.Attributes -band (-bnot $noIndex)) }
        } catch {}
        try {
          $attribExe = Join-Path $winDir 'System32\attrib.exe'
          foreach ($d in (New-Object IO.DirectoryInfo($sysDrive + '\Users')).GetDirectories()) {
            if (($d.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or ($d.Attributes -band $noIndex) -eq 0) { continue }
            $d.Attributes = ($d.Attributes -band (-bnot $noIndex))
            [void](Invoke-Native -FilePath $attribExe -Arguments ('-I "' + $d.FullName + '\*" /S /D') -Task $Id)
          }
        } catch {}
        if ((Invoke-Native -FilePath $scExe -Arguments 'config WSearch start= delayed-auto' -Task $Id) -ne 0) { $failed = $true }
        else { try { Start-Service -Name 'WSearch' -ErrorAction Stop } catch {} }
      }
    }
    'copilot' {
      if ($On) { if (-not (Set-RegDword -KeyPath $regCopilot -Name 'TurnOffWindowsCopilot' -Value 1)) { $failed = $true } }
      else { if (-not (Remove-RegValue -KeyPath $regCopilot -Name 'TurnOffWindowsCopilot')) { $failed = $true } }
    }
    'ai' {
      if ($On) {
        if (-not (Set-RegDword -KeyPath $regAI -Name 'DisableAIDataAnalysis' -Value 1)) { $failed = $true }
        if (-not (Set-RegDword -KeyPath $regAI -Name 'AllowRecallEnablement' -Value 0)) { $failed = $true }
      } else {
        if (-not (Remove-RegValue -KeyPath $regAI -Name 'DisableAIDataAnalysis')) { $failed = $true }
        if (-not (Remove-RegValue -KeyPath $regAI -Name 'AllowRecallEnablement')) { $failed = $true }
      }
    }
    'refresh' {
      # On: highest refresh rate for the current resolution. Off: back to 60 Hz (or lowest available).
      try {
        if (-not ('OptiPcDisplay' -as [type])) {
          Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class OptiPcDisplay {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Ansi)]
  public struct DEVMODE {
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmDeviceName;
    public short dmSpecVersion; public short dmDriverVersion; public short dmSize; public short dmDriverExtra; public int dmFields;
    public int dmPositionX; public int dmPositionY; public int dmDisplayOrientation; public int dmDisplayFixedOutput;
    public short dmColor; public short dmDuplex; public short dmYResolution; public short dmTTOption; public short dmCollate;
    [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmFormName;
    public short dmLogPixels; public int dmBitsPerPel; public int dmPelsWidth; public int dmPelsHeight;
    public int dmDisplayFlags; public int dmDisplayFrequency;
    public int dmICMMethod; public int dmICMIntent; public int dmMediaType; public int dmDitherType; public int dmReserved1; public int dmReserved2; public int dmPanningWidth; public int dmPanningHeight;
  }
  [DllImport("user32.dll", CharSet = CharSet.Ansi)]
  public static extern bool EnumDisplaySettingsA(string deviceName, int modeNum, ref DEVMODE devMode);
  [DllImport("user32.dll", CharSet = CharSet.Ansi)]
  public static extern int ChangeDisplaySettingsExA(string deviceName, ref DEVMODE devMode, IntPtr hwnd, int flags, IntPtr lParam);
  public static int Pick(bool highest) {
    int r = PickWith(highest, highest ? 50 : 60);
    if (r == -99) r = PickWith(highest, 50);
    if (r == -99) r = 0;
    return r;
  }
  private static int PickWith(bool highest, int minHz) {
    DEVMODE dm = new DEVMODE();
    dm.dmSize = (short)Marshal.SizeOf(typeof(DEVMODE));
    if (!EnumDisplaySettingsA(null, -1, ref dm)) return -98;
    DEVMODE best = dm; bool found = false;
    for (int i = 0; i < 400; i++) {
      DEVMODE m = new DEVMODE();
      m.dmSize = (short)Marshal.SizeOf(typeof(DEVMODE));
      if (!EnumDisplaySettingsA(null, i, ref m)) break;
      if (m.dmPelsWidth == dm.dmPelsWidth && m.dmPelsHeight == dm.dmPelsHeight && m.dmBitsPerPel == dm.dmBitsPerPel && m.dmDisplayFrequency >= minHz) {
        if (!found) { best = m; found = true; }
        else if (highest && m.dmDisplayFrequency > best.dmDisplayFrequency) best = m;
        else if (!highest && m.dmDisplayFrequency < best.dmDisplayFrequency) best = m;
      }
    }
    if (!found) return -99;
    if (best.dmDisplayFrequency == dm.dmDisplayFrequency) return 0;
    int r = ChangeDisplaySettingsExA(null, ref best, IntPtr.Zero, 1, IntPtr.Zero);
    if (r == 0) return 0;
    int r2 = ChangeDisplaySettingsExA(null, ref best, IntPtr.Zero, 0, IntPtr.Zero);
    if (r2 == 0) return 0;
    return r;
  }
}
'@
        }
        $r = [OptiPcDisplay]::Pick($On)
        if ($r -eq 1) { $needReboot = $true }
        elseif ($r -ne 0) { $failed = $true; $code = $r }
      } catch {
        $failed = $true
        $code = -1
        $msg = 'La modification de la frequence d ecran a echoue.'
      }
    }
    'startup' {
      try {
        if ($On) {
          $marker = New-Object System.Collections.ArrayList
          foreach ($line in @(Get-OptiPcDisabledStartup)) { [void]$marker.Add([string]$line) }
          foreach ($e in @(Get-StartupEntries)) {
            if (-not (Test-StartupCandidate -Name $e.name -Cmd $e.cmd)) { continue }
            $cur = Get-StartupApprovedState -ApprovedPath $e.approved -Name $e.name
            if ($cur -eq 'disabled') { continue }
            if (Set-StartupApproved -KeyPath $e.approved -Name $e.name -Disable $true) {
              $entry = $e.approved + '|' + $e.name
              if ($marker -notcontains $entry) { [void]$marker.Add($entry) }
            } else { $failed = $true }
          }
          if (-not (Save-OptiPcDisabledStartup -Entries $marker)) { $failed = $true }
        } else {
          $kept = New-Object System.Collections.ArrayList
          foreach ($line in @(Get-OptiPcDisabledStartup)) {
            $idx = ([string]$line).IndexOf('|')
            if ($idx -lt 1) { continue }
            $keyPath = ([string]$line).Substring(0, $idx)
            $name = ([string]$line).Substring($idx + 1)
            $cur = Get-StartupApprovedState -ApprovedPath $keyPath -Name $name
            if ($cur -ne 'disabled') { continue }
            if (-not (Set-StartupApproved -KeyPath $keyPath -Name $name -Disable $false)) {
              $failed = $true
              [void]$kept.Add([string]$line)
            }
          }
          if (-not (Save-OptiPcDisabledStartup -Entries $kept)) { $failed = $true }
        }
      } catch {
        $failed = $true
        $msg = 'La modification des applications au demarrage a echoue.'
      }
    }
    'acperf' {
      $powercfg = Join-Path $winDir 'System32\powercfg.exe'
      $setting = 'SCHEME_CURRENT 54533251-82be-4824-96c1-47b60b740d00 36687f9e-e3a5-4dbf-b1dc-15eb381c6863'
      $eppFile = Join-Path $startupMarkerDir 'power-ac-epp.txt'
      $value = 0
      if ($On) {
        # Remember the current plugged-in value so that undo restores it.
        $q = Invoke-NativeOut -FilePath $powercfg -Arguments ('/qh ' + $setting) -Task $Id
        $hex = [regex]::Matches([string]$q.out, '0x[0-9a-fA-F]{8}')
        if ($q.code -ne 0 -or $hex.Count -lt 2) { $failed = $true; $msg = 'Reglage non disponible sur ce PC.' }
        else {
          $previous = [Convert]::ToInt64($hex[$hex.Count - 2].Value, 16)
          if ($previous -gt 0) {
            if (-not [IO.Directory]::Exists($startupMarkerDir)) { [void][IO.Directory]::CreateDirectory($startupMarkerDir) }
            [IO.File]::WriteAllText($eppFile, [string]$previous)
          }
        }
      } else {
        $value = 33
        $saved = 0
        if ([IO.File]::Exists($eppFile) -and [int]::TryParse([IO.File]::ReadAllText($eppFile).Trim(), [ref]$saved) -and $saved -gt 0 -and $saved -le 100) { $value = $saved }
      }
      if (-not $failed) {
        $code = Invoke-Native -FilePath $powercfg -Arguments ('/setacvalueindex ' + $setting + ' ' + $value) -Task $Id
        if ($code -eq 0) { $code = Invoke-Native -FilePath $powercfg -Arguments '/setactive SCHEME_CURRENT' -Task $Id }
        if ($code -ne 0) { $failed = $true }
      }
    }
    default { $failed = $true; $msg = 'Reglage inconnu.' }
  }
  $ok = (-not $failed)
  if (-not $ok -and -not $msg) { $msg = 'Windows a refuse la modification.' }
  if ($ok) { $code = 0 }
  $res = @{ task = $Id; ok = $ok; freedBytes = [int64]0; files = $null; failed = $null; code = $code; message = $msg }
  if ($ok -and $needReboot) { $res.reboot = $true }
  return $res
}

# --- Run plan ------------------------------------------------------------------
try {
  foreach ($t in @($plan.tasks)) {
    $taskId = [string]$t
    try {
      switch ($taskId) {
        'clean-windows-temp' {
          $r = Invoke-CleanTask -TaskId $taskId -Dirs @((Join-Path $winDir 'Temp'))
        }
        'compact-os-never' { $r = Invoke-CompactOs -TaskId $taskId -Mode 'never' -EstimatedSeconds 90 }
        'power-balanced' {
          Write-Log @{ task = $taskId; status = 'start' }
          # Windows built-in Balanced plan.
          $code = Invoke-Native -FilePath (Join-Path $winDir 'System32\powercfg.exe') -Arguments '/setactive 381b4222-f694-41f0-9685-ff5b260df02e' -Task $taskId
          Write-Log @{ task = $taskId; status = $(if ($code -eq 0) { 'done' } else { 'error' }) }
          $r = @{ task = $taskId; ok = ($code -eq 0); freedBytes = [int64]0; files = $null; failed = $null; code = $code; message = $null }
        }
        'uncompress-drive' { $r = Invoke-UncompressDrive }
        'hibernate-on' {
          Write-Log @{ task = $taskId; status = 'start' }
          $code = Invoke-Native -FilePath (Join-Path $winDir 'System32\powercfg.exe') -Arguments '/hibernate on' -Task $taskId
          $r = @{ task = $taskId; ok = ($code -eq 0); freedBytes = [int64]0; files = $null; failed = $null; code = $code; message = $null }
        }
        'trim-enable' { $r = Invoke-Trim }
        'install-vcredist' { $r = Invoke-VcRedist }
        'check-disk' { $r = Invoke-CheckDisk }
        default {
          Write-Log @{ task = $taskId; status = 'error'; message = 'Tache inconnue.' }
          $r = @{ task = $taskId; ok = $false; freedBytes = [int64]0; files = $null; failed = $null; code = -1; message = 'Tache inconnue.' }
        }
      }
    } catch {
      $msg = [string]$_.Exception.Message
      Write-Log @{ task = $taskId; status = 'error'; message = 'Erreur pendant la tache.' }
      $r = @{ task = $taskId; ok = $false; freedBytes = [int64]0; files = $null; failed = $null; code = -1; message = $msg }
    }
    [void]$results.Add($r)
  }
  foreach ($tw in @($plan.tweaks)) {
    if ($null -eq $tw) { continue }
    $taskId = [string]$tw.id
    if (-not $taskId) { continue }
    $on = [bool]$tw.on
    Write-Log @{ task = $taskId; status = 'start' }
    try {
      $r = Invoke-Tweak -Id $taskId -On $on
    } catch {
      $r = @{ task = $taskId; ok = $false; freedBytes = [int64]0; files = $null; failed = $null; code = -1; message = [string]$_.Exception.Message }
    }
    Write-Log @{ task = $taskId; status = $(if ($r.ok) { 'done' } else { 'error' }) }
    [void]$results.Add($r)
  }
  # XP style: RetroBar at sign-in first, and shortcut arrows.
  if ($plan.style) {
    $st = $plan.style
    if ($null -ne $st.autostart) {
      $ok = $false
      $replaced = New-Object System.Collections.ArrayList
      try {
        $exe = [string]$st.exe
        $user = [string]$st.user
        # Every other launcher of RetroBar: by name, by command, or through a script that starts it.
        $others = @(Get-ScheduledTask | Where-Object {
          $hit = $false
          if ($_.TaskName -ne 'OptiPC RetroBar' -and [string]$_.TaskPath -notlike '\Microsoft\*') {
            if ([string]$_.TaskName -match 'RetroBar') { $hit = $true }
            foreach ($a in @($_.Actions)) {
              $line = [Environment]::ExpandEnvironmentVariables([string]$a.Execute + ' ' + [string]$a.Arguments)
              if ($line -match 'RetroBar') { $hit = $true }
              foreach ($m in [regex]::Matches($line, '[A-Za-z]:\\[^"<>|*?]+?\.(vbs|ps1|bat|cmd|js)')) {
                try { if ([IO.File]::ReadAllText($m.Value) -match 'RetroBar\.exe|RetroBar\.(ps1|vbs|bat|cmd)') { $hit = $true } } catch {}
              }
            }
          }
          $hit
        })
        $valid = [IO.Path]::GetFileName($exe) -eq 'RetroBar.exe' -and [IO.File]::Exists($exe) -and $user -match '^[^"<>|]+\\[^"<>|]+$'
        if ([bool]$st.autostart -and $valid) {
          $command = $exe
          $extra = ''
          # Small launcher: hides the Windows taskbar while RetroBar loads, and brings it back if RetroBar fails.
          if ($st.guard -and [IO.File]::Exists([string]$st.guard)) {
            if (-not [IO.Directory]::Exists($startupMarkerDir)) { [void][IO.Directory]::CreateDirectory($startupMarkerDir) }
            $guard = Join-Path $startupMarkerDir 'barre-xp.exe'
            try { [IO.File]::Copy([string]$st.guard, $guard, $true) } catch {}
            if ([IO.File]::Exists($guard)) {
              $command = $guard
              $extra = '<Arguments>' + [Security.SecurityElement]::Escape('"' + $exe + '"') + '</Arguments>'
            }
          }
          $e1 = [Security.SecurityElement]::Escape($command)
          $e2 = [Security.SecurityElement]::Escape($user)
          # Direct start, no script in between. Priority 1 = high priority class, no sign-in delay, also on battery.
          $xml = '<?xml version="1.0" encoding="UTF-16"?><Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task"><Triggers><LogonTrigger><Enabled>true</Enabled><UserId>' + $e2 + '</UserId></LogonTrigger></Triggers><Principals><Principal id="Author"><UserId>' + $e2 + '</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals><Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><ExecutionTimeLimit>PT0S</ExecutionTimeLimit><Priority>1</Priority></Settings><Actions Context="Author"><Exec><Command>' + $e1 + '</Command>' + $extra + '</Exec></Actions></Task>'
          [void](Register-ScheduledTask -TaskName 'OptiPC RetroBar' -Xml $xml -Force -ErrorAction Stop)
          $ok = $true
        } elseif (-not [bool]$st.autostart) {
          if (@(Get-ScheduledTask | Where-Object { $_.TaskName -eq 'OptiPC RetroBar' }).Count -gt 0) { [void](Unregister-ScheduledTask -TaskName 'OptiPC RetroBar' -Confirm:$false -ErrorAction Stop) }
          $ok = $true
        }
        # One launcher only: two at once slow each other down. The others are disabled, never deleted.
        if ($ok) {
          foreach ($t in $others) {
            if ([string]$t.State -eq 'Disabled') { continue }
            try { [void](Disable-ScheduledTask -InputObject $t -ErrorAction Stop); [void]$replaced.Add([string]$t.TaskName) } catch {}
          }
        }
      } catch {}
      [void]$results.Add(@{ task = 'style-autostart'; ok = $ok; replaced = @($replaced) })
    }
    if ($null -ne $st.arrows) {
      $ok = $false
      try {
        $kIcons = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Icons'
        if ([bool]$st.arrows) {
          if (-not [IO.Directory]::Exists($startupMarkerDir)) { [void][IO.Directory]::CreateDirectory($startupMarkerDir) }
          $blank = Join-Path $startupMarkerDir 'sans-fleche-4.ico'
          [IO.File]::Copy([string]$st.blank, $blank, $true)
          if (-not (Test-Path -LiteralPath $kIcons)) { [void](New-Item -Path $kIcons -Force -ErrorAction Stop) }
          [void](New-ItemProperty -LiteralPath $kIcons -Name '29' -Value ($blank + ',0') -PropertyType String -Force -ErrorAction Stop)
        } elseif (Test-Path -LiteralPath $kIcons) {
          Remove-ItemProperty -LiteralPath $kIcons -Name '29' -Force -ErrorAction SilentlyContinue
        }
        $ok = $true
      } catch {}
      # Windows keeps the old drawing (black square) in its icon cache: delete it at the next restart, before the desktop loads.
      $purged = 0
      try {
        $cacheDir = [string]$st.iconCache
        if ($cacheDir -match '^[A-Za-z]:\\Users\\[^\\]+\\AppData\\Local\\Microsoft\\Windows\\Explorer$') {
          Add-Type -Namespace OptiPcNative -Name Files -MemberDefinition '[DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] public static extern bool MoveFileEx(string from, IntPtr to, int flags);'
          foreach ($f in [IO.Directory]::GetFiles($cacheDir, 'iconcache_*.db')) { if ([OptiPcNative.Files]::MoveFileEx($f, [IntPtr]::Zero, 4)) { $purged++ } }
        }
      } catch {}
      [void]$results.Add(@{ task = 'style-arrows'; ok = $ok; purged = $purged })
    }
  }
  # Startup apps: machine-wide entries only, and only names that really exist.
  $scopeKeys = @{
    machine = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run'
    machine32 = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run32'
    commonfolder = 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\StartupFolder'
  }
  foreach ($app in @($plan.startupApps)) {
    if ($null -eq $app) { continue }
    $key = $scopeKeys[[string]$app.scope]
    $appName = [string]$app.name
    $ok = $false
    if ($key -and (@(Get-StartupEntries | Where-Object { $_.approved -eq $key -and $_.name -eq $appName }).Count -gt 0)) {
      $ok = [bool](Set-StartupApproved -KeyPath $key -Name $appName -Disable (-not [bool]$app.enabled))
    }
    [void]$results.Add(@{ task = [string]$app.id; ok = $ok })
  }
} finally {
  try { Restore-UpdateServices } catch {}
  $payload = [ordered]@{ token = $safeToken; results = @($results) }
  try {
    $json = $payload | ConvertTo-Json -Depth 6 -Compress
    [IO.File]::WriteAllText($resultPath, $json, $utf8)
  } catch {}
}
exit 0
