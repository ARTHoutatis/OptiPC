# OptiPC - empty the current user's recycle bin. Outputs one JSON object (UTF-8).
# ASCII-only file (Windows PowerShell 5.1 reads BOM-less files as ANSI).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Measure-ShellFolderItems {
  param($Items)
  $bytes = [int64]0
  $count = 0
  foreach ($it in $Items) {
    $count++
    $sz = $null
    try { $sz = $it.ExtendedProperty('Size') } catch {}
    $isFolder = $false
    try { $isFolder = [bool]$it.IsFolder } catch {}
    $numeric = $false
    $sizeValue = [int64]0
    if ($null -ne $sz) {
      try { $sizeValue = [int64]$sz; $numeric = $true } catch { $numeric = $false }
    }
    if ($numeric) { $bytes += $sizeValue }
    if ($isFolder -and ((-not $numeric) -or $sizeValue -le 0)) {
      try {
        $sub = $it.GetFolder()
        if ($sub) {
          $r = Measure-ShellFolderItems -Items $sub.Items()
          $bytes += [int64]$r.bytes
          $count += ([int]$r.count - 1)
        }
      } catch {}
    }
  }
  return @{ bytes = $bytes; count = $count }
}

function Get-RecycleInfo {
  $bytes = [int64]0; $count = 0; $ok = $true
  try {
    $shell = New-Object -ComObject Shell.Application
    $bin = $shell.Namespace(10)
    if ($bin) {
      $mb = Measure-ShellFolderItems -Items $bin.Items()
      $bytes = [int64]$mb.bytes
      $count = [int]$mb.count
    }
  } catch { $ok = $false }
  return @{ bytes = $bytes; count = $count; ok = $ok }
}

$result = [ordered]@{
  ok = $false
  freedBytes = [int64]0
  beforeBytes = [int64]0
  afterBytes = [int64]0
  itemsBefore = 0
  itemsAfter = 0
  error = $null
}

try {
  $before = Get-RecycleInfo
  $result.beforeBytes = $before.bytes
  $result.itemsBefore = $before.count
  $clearError = $null
  if ($before.count -gt 0) {
    try {
      Clear-RecycleBin -Force -Confirm:$false -ErrorAction Stop
    } catch {
      $clearError = [string]$_.Exception.Message
    }
    Start-Sleep -Milliseconds 500
  }
  $after = Get-RecycleInfo
  $result.afterBytes = $after.bytes
  $result.itemsAfter = $after.count
  $freed = $result.beforeBytes - $result.afterBytes
  if ($freed -lt 0) { $freed = [int64]0 }
  $result.freedBytes = $freed
  if ($before.count -eq 0) {
    $result.ok = $true
  } elseif ($null -eq $clearError) {
    $result.ok = $true
  } elseif ($after.count -lt $before.count -or $freed -gt 0) {
    $result.ok = $true
  } else {
    $result.ok = $false
    $result.error = $clearError
  }
} catch {
  $result.ok = $false
  $result.error = [string]$_.Exception.Message
}

$json = $result | ConvertTo-Json -Depth 4 -Compress
$bytes = $utf8.GetBytes($json)
$stream = [Console]::OpenStandardOutput()
$stream.Write($bytes, 0, $bytes.Length)
$stream.Flush()
