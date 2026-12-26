<#
.SYNOPSIS
  Closes the usual escapes from the StudySync lock on a student's Windows account.

.DESCRIPTION
  Run ONCE by a parent, in an administrator PowerShell, while the student's account
  exists. Applies per-user policies to that account only:
    - Task Manager disabled (so StudySync cannot be ended from Ctrl+Alt+Del)
    - "Sign out" and "Switch user" removed from Ctrl+Alt+Del and Start
    - Registry Editor disabled (so the policies cannot be undone by the student)
  Ctrl+Alt+Del itself cannot be blocked by any program; this is the supported way to
  close what it offers. Shutdown and restart are left alone on purpose.

  Run again with -Undo to remove every policy this script set.

.EXAMPLE
  .\strict-mode.ps1 -StudentUser "Aarav"
  .\strict-mode.ps1 -StudentUser "Aarav" -Undo
#>
param(
  [Parameter(Mandatory = $true)][string]$StudentUser,
  [switch]$Undo
)

$ErrorActionPreference = "Stop"

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
  throw "Run this from an administrator PowerShell (right-click > Run as administrator)."
}

$sid = (New-Object Security.Principal.NTAccount($StudentUser)).Translate([Security.Principal.SecurityIdentifier]).Value
$hiveLoaded = $false
if (-not (Test-Path "Registry::HKEY_USERS\$sid")) {
  # The student is signed out: load their registry hive to edit it.
  $profilePath = (Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList\$sid").ProfileImagePath
  & reg.exe load "HKU\$sid" "$profilePath\NTUSER.DAT" | Out-Null
  $hiveLoaded = $true
}

$root = "Registry::HKEY_USERS\$sid\Software\Microsoft\Windows\CurrentVersion\Policies"
$settings = @(
  @{ Path = "$root\System";   Name = "DisableTaskMgr";        Value = 1 },
  @{ Path = "$root\System";   Name = "DisableRegistryTools";  Value = 1 },
  @{ Path = "$root\System";   Name = "HideFastUserSwitching"; Value = 1 },
  @{ Path = "$root\Explorer"; Name = "NoLogoff";              Value = 1 },
  @{ Path = "$root\Explorer"; Name = "StartMenuLogOff";       Value = 1 }
)

try {
  foreach ($s in $settings) {
    if ($Undo) {
      if (Test-Path $s.Path) { Remove-ItemProperty -Path $s.Path -Name $s.Name -ErrorAction SilentlyContinue }
    } else {
      if (-not (Test-Path $s.Path)) { New-Item -Path $s.Path -Force | Out-Null }
      New-ItemProperty -Path $s.Path -Name $s.Name -Value $s.Value -PropertyType DWord -Force | Out-Null
    }
  }
} finally {
  if ($hiveLoaded) { [gc]::Collect(); & reg.exe unload "HKU\$sid" | Out-Null }
}

if ($Undo) {
  Write-Host "Strict mode removed for $StudentUser. Takes effect at their next sign-in."
} else {
  Write-Host "Strict mode applied for $StudentUser. Takes effect at their next sign-in."
  Write-Host "Keep a separate parent account with administrator rights - the student's account should not be an administrator."
}
