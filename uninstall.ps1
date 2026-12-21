<#
.SYNOPSIS
    Uninstall update-system on Windows.

.DESCRIPTION
    Removes update-system.cmd and update-system from the install directory,
    removes empty parent folders, and removes the install directory from User PATH.
#>
[CmdletBinding()]
param(
    [string]$Prefix = "",
    [switch]$KeepPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$TargetDir = if ($Prefix) {
    $Prefix
} else {
    Join-Path $env:LOCALAPPDATA "Programs\update-system\bin"
}

$Files = @(
    (Join-Path $TargetDir "update-system.cmd"),
    (Join-Path $TargetDir "update-system")
)

$RemovedAny = $false
foreach ($file in $Files) {
    if (Test-Path -LiteralPath $file) {
        Remove-Item -LiteralPath $file -Force
        Write-Host "Removed $file"
        $RemovedAny = $true
    }
}

if (-not $RemovedAny) {
    Write-Host "Not found in $TargetDir"
}

if (Test-Path -LiteralPath $TargetDir) {
    $Remaining = @(Get-ChildItem -LiteralPath $TargetDir -Force -ErrorAction SilentlyContinue)
    if ($Remaining.Count -eq 0) {
        Remove-Item -LiteralPath $TargetDir -Force
        $Parent = Split-Path -Parent $TargetDir
        if ($Parent -and (Split-Path -Leaf $Parent) -eq "update-system" -and (Test-Path -LiteralPath $Parent)) {
            $ParentRemaining = @(Get-ChildItem -LiteralPath $Parent -Force -ErrorAction SilentlyContinue)
            if ($ParentRemaining.Count -eq 0) {
                Remove-Item -LiteralPath $Parent -Force
            }
        }
    }
}

if (-not $KeepPath) {
    $NormalizedTarget = $TargetDir.TrimEnd("\")
    $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($UserPath) {
        $Entries = @($UserPath -split ";" | Where-Object { $_ })
        $Filtered = @($Entries | Where-Object { $_.TrimEnd("\") -ine $NormalizedTarget })
        if ($Filtered.Count -ne $Entries.Count) {
            [Environment]::SetEnvironmentVariable("Path", ($Filtered -join ";"), "User")
            Write-Host "Removed $NormalizedTarget from your User PATH."
        }
    }
}
