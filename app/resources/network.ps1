# OptiPC - short connection test: router, Internet, names (DNS). Read-only, ASCII-only file.
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$out = @{ ok = $true; type = ''; linkMbps = 0; gateway = $null; internet = $null; dnsMs = -1; web = $false; portal = $false }

function Test-Ping([string]$target) {
  $ping = New-Object System.Net.NetworkInformation.Ping
  $times = @()
  $sent = 12
  for ($i = 0; $i -lt $sent; $i++) {
    try {
      $r = $ping.Send($target, 1000)
      if ([string]$r.Status -eq 'Success') { $times += [int]$r.RoundtripTime }
    } catch {}
    Start-Sleep -Milliseconds 120
  }
  $avg = 0
  $jitter = 0
  if ($times.Count -gt 0) {
    $avg = [Math]::Round(($times | Measure-Object -Average).Average)
    $sum = 0
    for ($i = 1; $i -lt $times.Count; $i++) { $sum += [Math]::Abs($times[$i] - $times[$i - 1]) }
    if ($times.Count -gt 1) { $jitter = [Math]::Round($sum / ($times.Count - 1)) }
  }
  return @{ ms = $avg; jitter = $jitter; loss = [Math]::Round(100 * ($sent - $times.Count) / $sent) }
}

$route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object { [int]$_.RouteMetric + [int]$_.InterfaceMetric } | Select-Object -First 1
if ($route) {
  $adapter = Get-NetAdapter -InterfaceIndex $route.InterfaceIndex
  $media = [string]$adapter.PhysicalMediaType
  $out.type = $(if ($media -match '802\.11') { 'wifi' } elseif ($media -match '802\.3') { 'ethernet' } else { 'other' })
  if ($adapter.ReceiveLinkSpeed) { $out.linkMbps = [Math]::Round([double]$adapter.ReceiveLinkSpeed / 1000000) }
  if ([string]$route.NextHop -ne '0.0.0.0') { $out.gateway = Test-Ping ([string]$route.NextHop) }
  $out.internet = Test-Ping '1.1.1.1'
  $clock = [Diagnostics.Stopwatch]::StartNew()
  try { if (@(Resolve-DnsName -Name 'www.msftconnecttest.com' -Type A -DnsOnly -NoHostsFile -ErrorAction Stop).Count -gt 0) { $out.dnsMs = [int]$clock.ElapsedMilliseconds } } catch {}
  try {
    $web = Invoke-WebRequest -Uri 'http://www.msftconnecttest.com/connecttest.txt' -UseBasicParsing -TimeoutSec 8 -ErrorAction Stop
    if ([string]$web.Content -match 'Microsoft Connect Test') { $out.web = $true } else { $out.portal = $true }
  } catch {}
}
$bytesOut = (New-Object System.Text.UTF8Encoding($false)).GetBytes(($out | ConvertTo-Json -Depth 4 -Compress))
$stream = [Console]::OpenStandardOutput()
$stream.Write($bytesOut, 0, $bytesOut.Length)
$stream.Flush()
