<#
.SYNOPSIS
  Installs the OKLCH Color Picker plugin into Krita (Windows), or removes it.
.DESCRIPTION
  Copies pykrita\ into %APPDATA%\krita\pykrita and enables the plugin in kritarc
  ([python] enable_oklch_picker=true). Close Krita first: it rewrites kritarc on exit.
  Then show the docker: Settings > Dockers > OKLCH Color.
.PARAMETER Uninstall
  Removes the plugin files and the kritarc entry.
#>
param(
    [switch]$Uninstall,
    [string]$KritarcPath = (Join-Path $env:LOCALAPPDATA 'kritarc'),
    [string]$ResourceDir = (Join-Path $env:APPDATA 'krita')
)
$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not $PSBoundParameters.ContainsKey('KritarcPath') -and (Get-Process krita -ErrorAction SilentlyContinue)) {
    throw 'Krita is running. Close it first (it rewrites kritarc on exit).'
}

$pykrita = Join-Path $ResourceDir 'pykrita'
$targets = @((Join-Path $pykrita 'oklch_picker.desktop'), (Join-Path $pykrita 'oklch_picker'))

# --- kritarc: [python] enable_oklch_picker -------------------------------------
$lines = @()
$eol = "`r`n"
if (Test-Path $KritarcPath) {
    $raw = [IO.File]::ReadAllText($KritarcPath)
    if ($raw -notmatch "`r`n") { $eol = "`n" }
    $lines = [Collections.Generic.List[string]]($raw -split "\r?\n")
    Copy-Item $KritarcPath "$KritarcPath.bak-oklch-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
} else {
    $lines = [Collections.Generic.List[string]]::new()
}
$key = 'enable_oklch_picker'
$sec = $lines.IndexOf('[python]')
$existing = -1
if ($sec -ge 0) {
    for ($i = $sec + 1; $i -lt $lines.Count -and -not $lines[$i].StartsWith('['); $i++) {
        if ($lines[$i] -like "$key=*") { $existing = $i }
    }
}

if ($Uninstall) {
    foreach ($t in $targets) { if (Test-Path $t) { Remove-Item $t -Recurse -Force; Write-Host "Removed $t" } }
    if ($existing -ge 0) { $lines.RemoveAt($existing) }
} else {
    New-Item -ItemType Directory -Force -Path $pykrita | Out-Null
    if (Test-Path $targets[1]) { Remove-Item $targets[1] -Recurse -Force }
    Copy-Item (Join-Path $Here 'pykrita\oklch_picker.desktop') $targets[0] -Force
    Copy-Item (Join-Path $Here 'pykrita\oklch_picker') $targets[1] -Recurse -Force
    Get-ChildItem $targets[1] -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
    $targets | ForEach-Object { Write-Host "Installed $_" }
    if ($existing -ge 0) {
        $lines[$existing] = "$key=true"
    } elseif ($sec -ge 0) {
        $at = $sec + 1
        while ($at -lt $lines.Count -and -not $lines[$at].StartsWith('[') -and $lines[$at] -ne '') { $at++ }
        $lines.Insert($at, "$key=true")
    } else {
        if ($lines.Count -gt 0 -and $lines[$lines.Count - 1] -ne '') { $lines.Add('') }
        $lines.Add('[python]'); $lines.Add("$key=true"); $lines.Add('')
    }
}

[IO.File]::WriteAllText($KritarcPath, ($lines -join $eol), (New-Object Text.UTF8Encoding $false))
Write-Host "Updated $KritarcPath"
if (-not $Uninstall) { Write-Host 'Done. Start Krita, then Settings > Dockers > OKLCH Color.' }
