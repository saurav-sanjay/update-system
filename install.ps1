<#
.SYNOPSIS
    Install update-system on Windows (local checkout or remote irm | iex).

.DESCRIPTION
    Detects Python 3.10+ (skipping Microsoft Store stub aliases), optionally
    installs Python 3.12 via winget if missing, installs update-system and a
    update-system.cmd shim pinned to the resolved Python interpreter, and adds
    the install directory to the User PATH.

.EXAMPLE
    irm https://raw.githubusercontent.com/saurav-sanjay/update-system/main/install.ps1 | iex

.EXAMPLE
    .\install.ps1 -Link

.EXAMPLE
    .\install.ps1 -Prefix C:\tools\update-system\bin -NoModifyPath
#>
[CmdletBinding()]
param(
    [switch]$Link,
    [string]$Prefix = "",
    [string]$Version = "",
    [string]$Repo = "",
    [switch]$NoModifyPath,
    [switch]$NoAutoPython
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$DefaultRepo = "saurav-sanjay/update-system"
$DefaultRef = "main"

$RepoSlug = if ($Repo) { $Repo } elseif ($env:UPDATE_SYSTEM_REPO) { $env:UPDATE_SYSTEM_REPO } else { $DefaultRepo }
$Ref = if ($Version) { $Version } elseif ($env:UPDATE_SYSTEM_REF) { $env:UPDATE_SYSTEM_REF } else { $DefaultRef }
$CustomUrl = if ($env:UPDATE_SYSTEM_URL) { $env:UPDATE_SYSTEM_URL } else { "" }

$TargetDir = if ($Prefix) {
    $Prefix
} else {
    Join-Path $env:LOCALAPPDATA "Programs\update-system\bin"
}

$ScriptPath = if (Test-Path Variable:PSCommandPath) { $PSCommandPath } else { "" }
$SrcBin = ""
if ($ScriptPath -and (Test-Path -LiteralPath $ScriptPath)) {
    $RepoDir = Split-Path -Parent $ScriptPath
    $LocalBin = Join-Path $RepoDir "bin\update-system"
    if (Test-Path -LiteralPath $LocalBin) {
        $SrcBin = (Resolve-Path -LiteralPath $LocalBin).Path
    }
}

function Test-IsStoreAlias {
    param([string]$ExePath)
    return ($ExePath -match "\\WindowsApps\\python[^\\]*\.exe$")
}

function Get-RealPythonIfSupported {
    param([string]$ExePath, [string[]]$ExtraArgs = @())
    if (-not $ExePath) { return $null }
    if (Test-IsStoreAlias -ExePath $ExePath) { return $null }
    try {
        $probe = & $ExePath @ExtraArgs -c "import os, sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        $realPath = (& $ExePath @ExtraArgs -c "import os, sys; print(os.path.realpath(sys.executable))" 2>$null | Select-Object -First 1)
        if ($LASTEXITCODE -eq 0 -and $realPath) {
            $trimmed = $realPath.Trim()
            if (-not (Test-IsStoreAlias -ExePath $trimmed) -and (Test-Path -LiteralPath $trimmed)) {
                return $trimmed
            }
        }
    } catch {
        return $null
    }
    return $null
}

function Find-Python310Plus {
    # 1. Windows py launcher
    $pyCmd = Get-Command py -ErrorAction SilentlyContinue
    if ($pyCmd) {
        $resolved = Get-RealPythonIfSupported -ExePath $pyCmd.Source -ExtraArgs @("-3")
        if ($resolved) { return $resolved }
    }

    # 2. Standard per-user and machine-wide Python installations (newest first)
    $roots = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Python"),
        $env:ProgramFiles,
        ${env:ProgramFiles(x86)}
    ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }

    foreach ($root in $roots) {
        $candidates = Get-ChildItem -LiteralPath $root -Directory -Filter "Python3*" -ErrorAction SilentlyContinue |
            Sort-Object Name -Descending
        foreach ($dir in $candidates) {
            $exe = Join-Path $dir.FullName "python.exe"
            if (Test-Path -LiteralPath $exe) {
                $resolved = Get-RealPythonIfSupported -ExePath $exe
                if ($resolved) { return $resolved }
            }
        }
    }

    # 3. python / python3 on PATH (excluding WindowsApps stub aliases)
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            $resolved = Get-RealPythonIfSupported -ExePath $cmd.Source
            if ($resolved) { return $resolved }
        }
    }

    return $null
}

function Install-PythonViaWinget {
    if ($NoAutoPython -or $env:UPDATE_SYSTEM_NO_AUTO_PYTHON -eq "1") {
        return $false
    }
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        return $false
    }
    Write-Host "Python 3.10+ not found; installing Python 3.12 via winget..."
    & $winget.Source install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
    return ($LASTEXITCODE -eq 0)
}

$PythonBin = Find-Python310Plus
if (-not $PythonBin) {
    if (Install-PythonViaWinget) {
        # Refresh PATH for current session so the newly installed interpreter is visible.
        $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
        $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
        $env:Path = (@($machinePath, $userPath) | Where-Object { $_ }) -join ";"
        $PythonBin = Find-Python310Plus
    }
}

if (-not $PythonBin) {
    Write-Error "Python 3.10 or newer is required and could not be installed automatically. Install it from https://www.python.org/downloads/windows/ or via 'winget install Python.Python.3.12' and re-run."
    exit 1
}

$TempDir = $null
try {
    if (-not $SrcBin) {
        if ($Link) {
            Write-Error "-Link requires a local repository checkout."
            exit 1
        }
        $FetchUrl = if ($CustomUrl) {
            $CustomUrl
        } else {
            if ($RepoSlug -notmatch "^[^/]+/[^/]+$") {
                Write-Error "Invalid GitHub repository slug: '$RepoSlug'. Pass -Repo OWNER/REPO."
                exit 1
            }
            "https://raw.githubusercontent.com/$RepoSlug/$Ref/bin/update-system"
        }

        $TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("update-system-install-" + [Guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Path $TempDir -Force | Out-Null
        $SrcBin = Join-Path $TempDir "update-system"
        Write-Host "Downloading update-system from $FetchUrl..."
        Invoke-WebRequest -Uri $FetchUrl -OutFile $SrcBin -UseBasicParsing -Headers @{ "User-Agent" = "update-system-installer" }
        & $PythonBin -m py_compile $SrcBin
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Downloaded script failed Python syntax verification."
            exit 1
        }
    }

    New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null
    $DestScript = Join-Path $TargetDir "update-system"
    $DestShim = Join-Path $TargetDir "update-system.cmd"

    if ($Link) {
        $ScriptTarget = $SrcBin
        Write-Host "Linking shim $DestShim -> $ScriptTarget"
    } else {
        Copy-Item -LiteralPath $SrcBin -Destination $DestScript -Force
        $ScriptTarget = "%~dp0update-system"
    }

    $ShimContent = "@echo off`r`n`"$PythonBin`" `"$ScriptTarget`" %*`r`n"
    [System.IO.File]::WriteAllText($DestShim, $ShimContent, [System.Text.Encoding]::ASCII)

    Write-Host "Installed $DestShim (Python: $PythonBin)"

    $verOut = & $DestShim --version
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Verification failed when running $DestShim --version"
        exit 1
    }
    Write-Host $verOut

    if (-not $NoModifyPath) {
        $NormalizedTarget = $TargetDir.TrimEnd("\")
        $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
        $Entries = @()
        if ($UserPath) {
            $Entries = $UserPath -split ";" | Where-Object { $_ }
        }
        $AlreadyPresent = $false
        foreach ($entry in $Entries) {
            if ($entry.TrimEnd("\") -ieq $NormalizedTarget) {
                $AlreadyPresent = $true
                break
            }
        }
        if (-not $AlreadyPresent) {
            $NewUserPath = (@($Entries) + $NormalizedTarget) -join ";"
            [Environment]::SetEnvironmentVariable("Path", $NewUserPath, "User")
            Write-Host "Added $NormalizedTarget to your User PATH."
            Write-Host "Open a new terminal (or restart PowerShell) to run: update-system"
        } else {
            Write-Host "Ready! Run: update-system"
        }

        $SessionEntries = ($env:Path -split ";") | Where-Object { $_ }
        $InSession = $false
        foreach ($entry in $SessionEntries) {
            if ($entry.TrimEnd("\") -ieq $NormalizedTarget) {
                $InSession = $true
                break
            }
        }
        if (-not $InSession) {
            $env:Path = "$NormalizedTarget;$env:Path"
        }
    }
} finally {
    if ($TempDir -and (Test-Path -LiteralPath $TempDir)) {
        Remove-Item -LiteralPath $TempDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
